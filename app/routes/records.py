import io

from flask import Blueprint, abort, render_template, request, send_file

from ..extensions import db
from ..models import MedicalRecord
from ..services import audit, file_storage, integrity, permissions
from ..services.authentication import get_current_user
from ..utils.decorators import login_required

bp = Blueprint("records", __name__, url_prefix="/records")


@bp.route("/<int:record_id>/file")
@login_required
def file(record_id):
    """The ONLY way to get a document: authenticate, authorize, decrypt, verify, send."""
    user = get_current_user()
    record = db.session.get(MedicalRecord, record_id)
    if record is None or not permissions.can_view_record(user, record):
        audit.log_event(audit.RECORD_DENIED, user, "medical_record", record_id)
        abort(403)

    try:
        data = integrity.load_verified_document(record)
    except file_storage.DocumentMissing:
        audit.log_event(audit.FILE_MISSING, user, "medical_record", record.id)
        abort(404)
    except integrity.IntegrityFailure as exc:
        audit.log_event(audit.INTEGRITY_FAILURE, user, "medical_record", record.id, str(exc))
        return render_template("integrity_failure.html", record=record), 409

    download = request.args.get("download") == "1"
    audit.log_event(audit.RECORD_DOWNLOADED if download else audit.RECORD_VIEWED,
                    user, "medical_record", record.id)
    ext = record.mime_type.split("/")[-1].replace("jpeg", "jpg")
    response = send_file(
        io.BytesIO(data), mimetype=record.mime_type, as_attachment=download,
        download_name=f"{record.record_type}-{record.id}.{ext}",
    )
    response.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'"
    return response
