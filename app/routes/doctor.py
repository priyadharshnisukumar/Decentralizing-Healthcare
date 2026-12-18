from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from ..extensions import db
from ..models import ROLE_DOCTOR, AccessRequest, MedicalRecord, User
from ..services import audit, file_storage, permissions
from ..services.authentication import get_current_user
from ..services.integrity import sha256_hex
from ..services.permissions import PermissionServiceError
from ..utils.decorators import role_required
from ..utils.validators import parse_int, validate_reason, validate_upload_fields

bp = Blueprint("doctor", __name__, url_prefix="/doctor")


@bp.route("")
@role_required(ROLE_DOCTOR)
def dashboard():
    user = get_current_user()
    verified = permissions.in_good_standing(user)
    approved = permissions.approved_patients(user) if verified else []
    selected_id = parse_int(request.args.get("patient"))
    selected = next((p for p, _ in approved if p.id == selected_id), None)
    records = permissions.visible_records(user, selected.id) if selected else []
    requests_ = (AccessRequest.query.filter_by(requester_id=user.id)
                 .order_by(AccessRequest.created_at.desc()).limit(20).all())
    # Upload history only lists patients the doctor can currently access, so revoked
    # access also hides titles and patient names (the audit log keeps the full history).
    accessible_ids = [p.id for p, _ in approved]
    uploads = (MedicalRecord.query.filter(MedicalRecord.uploaded_by_id == user.id,
                                          MedicalRecord.patient_id.in_(accessible_ids))
               .order_by(MedicalRecord.created_at.desc(), MedicalRecord.id.desc()).limit(30).all()
               if accessible_ids else [])
    tab = "patients" if selected else request.args.get("tab", "find")
    return render_template(
        "doctor_dashboard.html", user=user, verified=verified, approved=approved,
        selected=selected, records=records, requests=requests_, uploads=uploads, tab=tab,
    )


@bp.route("/requests", methods=["POST"])
@role_required(ROLE_DOCTOR, verified=True)
def create_request():
    user = get_current_user()
    reason, error = validate_reason(request.form.get("reason"))
    if error:
        flash(error, "error")
        return redirect(url_for("doctor.dashboard"))
    try:
        req = permissions.create_access_request(user, parse_int(request.form.get("patient_id")), reason)
    except PermissionServiceError as exc:
        flash(str(exc), "error")
        return redirect(url_for("doctor.dashboard"))
    audit.log_event(audit.REQUEST_CREATED, user, "access_request", req.id, f"patient={req.patient_id}")
    flash("Access request sent. You will get access once the patient approves it.", "success")
    return redirect(url_for("doctor.dashboard"))


@bp.route("/patients/<int:patient_id>/upload", methods=["POST"])
@role_required(ROLE_DOCTOR, verified=True)
def upload(patient_id):
    user = get_current_user()
    if permissions.get_upload_permission(user, patient_id) is None:
        audit.log_event(audit.RECORD_DENIED, user, "patient", patient_id, "upload without permission")
        abort(403)
    back = redirect(url_for("doctor.dashboard", patient=patient_id))

    fields, errors = validate_upload_fields(request.form)
    if errors:
        flash(next(iter(errors.values())), "error")
        return back

    old = None
    replaces_id = parse_int(request.form.get("replaces_id"))
    if replaces_id:
        old = db.session.get(MedicalRecord, replaces_id)
        if (old is None or old.patient_id != patient_id or old.uploaded_by_id != user.id
                or old.is_superseded or old.record_type != fields["record_type"]):
            flash("You can only replace your own current document of the same type.", "error")
            return back

    try:
        data, mime, display_name = file_storage.validate_upload(request.files.get("file"))
    except file_storage.UploadError as exc:
        flash(str(exc), "error")
        return back

    stored = file_storage.store_encrypted(data)
    record = MedicalRecord(
        patient_id=patient_id, uploaded_by_id=user.id, record_type=fields["record_type"],
        title=fields["title"], notes=fields["notes"], original_filename=display_name,
        stored_filename=stored, mime_type=mime, file_size=len(data), sha256_hash=sha256_hex(data),
        version=old.version + 1 if old else 1, replaces_id=old.id if old else None,
    )
    try:
        db.session.add(record)
        if old:
            old.is_superseded = True  # old file and hash stay untouched
        db.session.commit()
    except Exception:
        db.session.rollback()
        file_storage.delete_stored(stored)
        flash("Could not save the document. Please try again.", "error")
        return back

    audit.log_event(audit.RECORD_REPLACED if old else audit.RECORD_UPLOADED, user,
                    "medical_record", record.id, f"type={record.record_type} v{record.version}")
    flash("Document uploaded securely.", "success")
    return back
