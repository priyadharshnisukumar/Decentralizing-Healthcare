from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..extensions import db
from ..models import (
    RECORD_CONSULTATION,
    RECORD_PRESCRIPTION,
    RECORD_REPORT,
    ROLE_PATIENT,
    SCOPE_SPECIFIC_RECORD,
    STATUS_PENDING,
    AccessRequest,
    MedicalRecord,
    Permission,
)
from ..services import audit, permissions
from ..services.authentication import get_current_user
from ..services.permissions import PermissionServiceError
from ..utils.clock import utcnow
from ..utils.decorators import role_required
from ..utils.validators import parse_int

bp = Blueprint("patient", __name__, url_prefix="/patient")


@bp.route("")
@role_required(ROLE_PATIENT)
def dashboard():
    user = get_current_user()
    now = utcnow()
    pending = (
        AccessRequest.query.filter_by(patient_id=user.id, status=STATUS_PENDING)
        .order_by(AccessRequest.created_at.desc()).all()
    )
    active = [
        p for p in Permission.query.filter_by(patient_id=user.id, revoked_at=None)
        .order_by(Permission.granted_at.desc()).all() if p.is_active(now)
    ]
    records = (
        MedicalRecord.query.filter_by(patient_id=user.id)
        .order_by(MedicalRecord.created_at.desc(), MedicalRecord.id.desc()).all()
    )
    by_type = {
        "prescriptions": [r for r in records if r.record_type == RECORD_PRESCRIPTION],
        "reports": [r for r in records if r.record_type == RECORD_REPORT],
        "consultations": [r for r in records if r.record_type == RECORD_CONSULTATION],
    }
    history = (
        AccessRequest.query.filter(AccessRequest.patient_id == user.id,
                                   AccessRequest.status != STATUS_PENDING)
        .order_by(AccessRequest.responded_at.desc()).limit(10).all()
    )
    return render_template(
        "patient_dashboard.html", user=user, pending=pending, active=active, records=records,
        by_type=by_type, history=history, current_records=[r for r in records if not r.is_superseded],
        durations=permissions.ALLOWED_DURATION_DAYS,
    )


def _back(tab):
    return redirect(url_for("patient.dashboard") + f"#{tab}")


@bp.route("/requests/<int:request_id>/approve", methods=["POST"])
@role_required(ROLE_PATIENT)
def approve(request_id):
    user = get_current_user()
    duration = parse_int(request.form.get("duration_days"))
    if duration is None:
        duration = permissions.DEFAULT_DURATION_DAYS
    try:
        perm = permissions.approve_request(
            user, request_id,
            scope=request.form.get("scope") or None,
            record_id=parse_int(request.form.get("record_id")),
            duration_days=duration,
        )
    except PermissionServiceError as exc:
        flash(str(exc), "error")
        return _back("requests")
    audit.log_event(audit.REQUEST_APPROVED, user, "access_request", request_id,
                    f"scope={perm.scope} permission={perm.id}")
    flash("Access approved.", "success")
    return _back("access")


@bp.route("/requests/<int:request_id>/reject", methods=["POST"])
@role_required(ROLE_PATIENT)
def reject(request_id):
    user = get_current_user()
    try:
        permissions.reject_request(user, request_id)
    except PermissionServiceError as exc:
        flash(str(exc), "error")
        return _back("requests")
    audit.log_event(audit.REQUEST_REJECTED, user, "access_request", request_id)
    flash("Request rejected.", "success")
    return _back("requests")


@bp.route("/permissions/<int:permission_id>/revoke", methods=["POST"])
@role_required(ROLE_PATIENT)
def revoke(permission_id):
    user = get_current_user()
    try:
        permissions.revoke_permission(user, permission_id)
    except PermissionServiceError as exc:
        flash(str(exc), "error")
        return _back("access")
    audit.log_event(audit.PERMISSION_REVOKED, user, "permission", permission_id)
    flash("Access revoked. It has taken effect immediately.", "success")
    return _back("access")
