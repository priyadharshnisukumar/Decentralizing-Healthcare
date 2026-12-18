from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from ..extensions import db
from ..models import ROLE_PHARMACY, AccessRequest, DispensingRecord, MedicalRecord
from ..services import audit, permissions
from ..services.authentication import get_current_user
from ..services.permissions import PermissionServiceError
from ..utils.decorators import role_required
from ..utils.validators import parse_int, validate_dispense_fields, validate_reason

bp = Blueprint("pharmacy", __name__, url_prefix="/pharmacy")


@bp.route("")
@role_required(ROLE_PHARMACY)
def dashboard():
    user = get_current_user()
    verified = permissions.in_good_standing(user)
    approved = permissions.approved_patients(user) if verified else []
    selected_id = parse_int(request.args.get("patient"))
    selected = next((p for p, _ in approved if p.id == selected_id), None)
    prescriptions = permissions.visible_records(user, selected.id) if selected else []
    dispensed = {}
    if selected:
        for d in (DispensingRecord.query.filter_by(pharmacy_id=user.id, patient_id=selected.id)
                  .order_by(DispensingRecord.dispensed_at.desc()).all()):
            dispensed.setdefault(d.prescription_id, []).append(d)
    requests_ = (AccessRequest.query.filter_by(requester_id=user.id)
                 .order_by(AccessRequest.created_at.desc()).limit(20).all())
    history = (DispensingRecord.query.filter_by(pharmacy_id=user.id)
               .order_by(DispensingRecord.dispensed_at.desc()).limit(50).all())
    tab = "prescriptions" if selected else request.args.get("tab", "find")
    return render_template(
        "pharmacy_dashboard.html", user=user, verified=verified, approved=approved,
        selected=selected, prescriptions=prescriptions, dispensed=dispensed,
        requests=requests_, history=history, tab=tab,
    )


@bp.route("/requests", methods=["POST"])
@role_required(ROLE_PHARMACY, verified=True)
def create_request():
    user = get_current_user()
    reason, error = validate_reason(request.form.get("reason"))
    if error:
        flash(error, "error")
        return redirect(url_for("pharmacy.dashboard"))
    try:
        req = permissions.create_access_request(user, parse_int(request.form.get("patient_id")), reason)
    except PermissionServiceError as exc:
        flash(str(exc), "error")
        return redirect(url_for("pharmacy.dashboard"))
    audit.log_event(audit.REQUEST_CREATED, user, "access_request", req.id, f"patient={req.patient_id}")
    flash("Prescription access request sent. Waiting for the patient's decision.", "success")
    return redirect(url_for("pharmacy.dashboard"))


@bp.route("/prescriptions/<int:record_id>/dispense", methods=["POST"])
@role_required(ROLE_PHARMACY, verified=True)
def dispense(record_id):
    user = get_current_user()
    record = db.session.get(MedicalRecord, record_id)
    perm = permissions.get_dispense_permission(user, record) if record else None
    if perm is None:
        audit.log_event(audit.RECORD_DENIED, user, "medical_record", record_id, "dispense denied")
        abort(403)
    back = redirect(url_for("pharmacy.dashboard", patient=record.patient_id))
    fields, errors = validate_dispense_fields(request.form)
    if errors:
        flash(next(iter(errors.values())), "error")
        return back
    # Only a new DispensingRecord is written; the prescription row is never touched.
    entry = DispensingRecord(
        pharmacy_id=user.id, patient_id=record.patient_id, prescription_id=record.id,
        permission_id=perm.id, **fields,
    )
    db.session.add(entry)
    db.session.commit()
    audit.log_event(audit.MEDICINE_DISPENSED, user, "dispensing_record", entry.id,
                    f"prescription={record.id} qty={entry.quantity}")
    flash("Dispensing recorded.", "success")
    return back
