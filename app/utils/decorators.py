"""Route guards. Every protected route uses one of these; hiding buttons is never enough."""
from functools import wraps

from flask import abort, flash, jsonify, redirect, request, url_for

from ..services import audit
from ..services.authentication import dashboard_endpoint, get_current_user
from ..services.permissions import in_good_standing


def _wants_json():
    return request.path.startswith("/api/")


def role_required(*roles, verified=False):
    """Require a logged-in user with one of `roles`.

    verified=True additionally requires doctors/pharmacies to have been verified.
    Unauthenticated -> login page (401 for JSON). Wrong role -> 403.
    """

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if user is None:
                if _wants_json():
                    return jsonify(error="Please log in."), 401
                flash("Please log in to continue.", "error")
                return redirect(url_for("auth.login"))
            if roles and user.role not in roles:
                audit.log_event(audit.ACCESS_DENIED, user, "route", None, request.path[:200])
                if _wants_json():
                    return jsonify(error="You do not have access to this resource."), 403
                abort(403)
            if verified and not in_good_standing(user):
                if _wants_json():
                    return jsonify(error="Your account is awaiting verification."), 403
                flash("Your account is awaiting verification by an administrator.", "error")
                return redirect(url_for(dashboard_endpoint(user)))
            return view(*args, **kwargs)

        return wrapper

    return decorator


def login_required(view):
    return role_required()(view)
