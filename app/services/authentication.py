"""Registration, login, logout and current-user lookup."""
from datetime import timedelta

from flask import current_app, g, session
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import PROFESSIONAL_ROLES, ROLE_PATIENT, User
from ..utils.clock import utcnow
from . import audit

# Used so that "unknown email" costs the same time as "wrong password".
_DUMMY_HASH = generate_password_hash("not-a-real-password")

GENERIC_LOGIN_ERROR = "Invalid email, password or role."


class RegistrationError(Exception):
    pass


def register_user(data):
    """Create a user from validated data. Professionals start unverified."""
    if User.query.filter_by(email=data["email"]).first():
        raise RegistrationError("An account with this email already exists.")
    user = User(
        role=data["role"],
        full_name=data["full_name"],
        email=data["email"],
        phone=data["phone"],
        organization=data.get("organization"),
        license_number=data.get("license_number"),
        is_verified=data["role"] == ROLE_PATIENT,
    )
    user.set_password(data["password"])
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise RegistrationError("An account with this email already exists.")
    audit.log_event(audit.REGISTER, user, "user", user.id, f"role={user.role}")
    return user


def authenticate(email, password, role):
    """Return (user, None) on success or (None, error_message)."""
    email = (email or "").strip().lower()
    user = User.query.filter_by(email=email).first()

    if user is None:
        check_password_hash(_DUMMY_HASH, password or "")  # equalise timing
        audit.log_event(audit.LOGIN_FAILED, None, "user", None, f"unknown email={email[:80]}")
        return None, GENERIC_LOGIN_ERROR

    if user.is_locked():
        audit.log_event(audit.LOGIN_FAILED, user, "user", user.id, "account locked")
        return None, "Too many failed attempts. Please try again later."

    if not user.is_active:
        audit.log_event(audit.LOGIN_FAILED, user, "user", user.id, "inactive account")
        return None, GENERIC_LOGIN_ERROR

    if not user.check_password(password or "") or user.role != role:
        user.failed_login_count += 1
        reason = "bad password" if user.role == role else "wrong role"
        if user.failed_login_count >= current_app.config["MAX_FAILED_LOGINS"]:
            minutes = current_app.config["LOCKOUT_MINUTES"]
            user.locked_until = utcnow() + timedelta(minutes=minutes)
            user.failed_login_count = 0
            reason += "; account locked"
        db.session.commit()
        audit.log_event(audit.LOGIN_FAILED, user, "user", user.id, reason)
        return None, GENERIC_LOGIN_ERROR

    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = utcnow()
    db.session.commit()
    return user, None


def start_session(user):
    session.clear()  # drop anything from a previous session (prevents fixation)
    session["user_id"] = user.id
    session["role"] = user.role
    session.permanent = True
    g.current_user = user
    audit.log_event(audit.LOGIN_SUCCESS, user, "user", user.id)


def end_session():
    user = get_current_user()
    if user is not None:
        audit.log_event(audit.LOGOUT, user, "user", user.id)
    session.clear()
    g.current_user = None


def get_current_user():
    """The logged-in User for this request, or None. Cached on `g`."""
    if "current_user" in g:
        return g.current_user
    user = None
    user_id = session.get("user_id")
    if user_id is not None:
        candidate = db.session.get(User, user_id)
        # The role stored in the session must still match the database.
        if candidate and candidate.is_active and candidate.role == session.get("role"):
            user = candidate
    g.current_user = user
    return user


def dashboard_endpoint(user):
    return {"patient": "patient.dashboard", "doctor": "doctor.dashboard",
            "pharmacy": "pharmacy.dashboard"}[user.role]


def is_professional(user):
    return user is not None and user.role in PROFESSIONAL_ROLES
