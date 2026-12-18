from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..services import authentication as auth_service
from ..services.authentication import RegistrationError, dashboard_endpoint, get_current_user
from ..utils.validators import validate_registration

bp = Blueprint("auth", __name__)


@bp.route("/")
def index():
    return render_template("index.html")


@bp.route("/register", methods=["GET", "POST"])
def register():
    user = get_current_user()
    if user:
        return redirect(url_for(dashboard_endpoint(user)))
    errors, form = {}, {}
    if request.method == "POST":
        form = request.form
        data, errors = validate_registration(request.form)
        if not errors:
            try:
                new_user = auth_service.register_user(data)
            except RegistrationError as exc:
                errors["email"] = str(exc)
            else:
                if new_user.is_verified:
                    flash("Account created. You can now log in.", "success")
                else:
                    flash("Account created. An administrator must verify your professional "
                          "details before you can request patient access. You can log in now.",
                          "success")
                return redirect(url_for("auth.login"))
        flash("Please fix the highlighted problems.", "error")
    return render_template("register.html", errors=errors, form=form), (400 if errors else 200)


@bp.route("/login", methods=["GET", "POST"])
def login():
    user = get_current_user()
    if user:
        return redirect(url_for(dashboard_endpoint(user)))
    if request.method == "POST":
        found, error = auth_service.authenticate(
            request.form.get("email"), request.form.get("password"), request.form.get("role")
        )
        if found:
            auth_service.start_session(found)
            return redirect(url_for(dashboard_endpoint(found)))
        flash(error, "error")
        return render_template("login.html", form=request.form), 401
    return render_template("login.html", form={})


@bp.route("/logout", methods=["POST"])
def logout():
    auth_service.end_session()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))
