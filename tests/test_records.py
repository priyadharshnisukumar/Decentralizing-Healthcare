import hashlib
import io
from pathlib import Path

import pytest

from app.extensions import db
from app.models import AuditLog, MedicalRecord
from app.services import file_storage, integrity
from tests.conftest import PDF_BYTES, PNG_BYTES, grant, record_ids, upload


@pytest.fixture
def ready(world):
    grant(world, "doctor")
    return world


def upload_dir(app):
    return Path(app.config["UPLOAD_FOLDER"])


def test_doctor_uploads_prescription_and_report_and_patient_views_and_downloads(ready):
    w = ready
    assert upload(w.c.doctor, w.ids.patient, PDF_BYTES, "rx.pdf", "prescription", "Antibiotics").status_code == 302
    assert upload(w.c.doctor, w.ids.patient, PNG_BYTES, "xray.png", "report", "Chest X-ray").status_code == 302
    rx, report = record_ids(w.app)
    for rid, expected, mime in [(rx, PDF_BYTES, "application/pdf"), (report, PNG_BYTES, "image/png")]:
        view = w.c.patient.get(f"/records/{rid}/file")
        assert view.status_code == 200 and view.data == expected and view.mimetype == mime
        assert "attachment" not in view.headers.get("Content-Disposition", "")
        dl = w.c.patient.get(f"/records/{rid}/file?download=1")
        assert dl.status_code == 200 and dl.data == expected
        assert "attachment" in dl.headers["Content-Disposition"]
    html = w.c.patient.get("/patient").data.decode()
    assert "Antibiotics" in html and "Chest X-ray" in html


def test_doctor_can_read_back_what_they_uploaded(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient)
    rid = record_ids(w.app)[0]
    assert w.c.doctor.get(f"/records/{rid}/file").data == PDF_BYTES


def test_patients_have_no_upload_capability(ready):
    w = ready
    res = upload(w.c.patient, w.ids.patient)
    assert res.status_code == 403
    assert w.c.patient.post("/patient/upload", data={}).status_code in (404, 405)
    assert w.c.patient.post("/upload", data={}).status_code in (404, 405)
    assert record_ids(w.app) == []
    html = w.c.patient.get("/patient").data.decode()
    assert 'type="file"' not in html and "Upload" not in html


def test_upload_requires_active_permission(world):
    w = world
    assert upload(w.c.doctor, w.ids.patient).status_code == 403
    assert record_ids(w.app) == [] and not list(upload_dir(w.app).glob("*"))


@pytest.mark.parametrize("data,name", [
    (b"just text", "notes.txt"),
    (PDF_BYTES, "script.exe"),
    (b"MZ\x90\x00 evil", "evil.pdf"),            # wrong content for .pdf
    (PDF_BYTES, "image.png"),                    # content does not match extension
    (b"", "empty.pdf"),
])
def test_invalid_uploads_are_rejected(ready, data, name):
    w = ready
    upload(w.c.doctor, w.ids.patient, data, name)
    assert record_ids(w.app) == [] and not list(upload_dir(w.app).glob("*"))


def test_oversize_upload_rejected(ready):
    w = ready
    big = b"%PDF-" + b"0" * (1024 * 1024 + 10)   # test limit is 1 MB
    upload(w.c.doctor, w.ids.patient, big, "big.pdf")
    assert record_ids(w.app) == []
    huge = b"%PDF-" + b"0" * (4 * 1024 * 1024)    # beyond MAX_CONTENT_LENGTH
    assert upload(w.c.doctor, w.ids.patient, huge, "huge.pdf").status_code == 413


def test_missing_title_or_bad_type_rejected(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient, title="")
    upload(w.c.doctor, w.ids.patient, record_type="secret")
    assert record_ids(w.app) == []


def test_user_filenames_never_become_storage_paths(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient, PDF_BYTES, "../../etc/passwd.pdf")
    upload(w.c.doctor, w.ids.patient, PDF_BYTES, "..\\..\\windows\\evil.pdf")
    files = list(upload_dir(w.app).glob("*"))
    assert len(files) == 2
    for f in files:
        assert file_storage.STORED_NAME_RE.fullmatch(f.name)
    with w.app.app_context():
        for r in MedicalRecord.query.all():
            assert "/" not in r.original_filename and "\\" not in r.original_filename
            assert ".." not in r.stored_filename


def test_storage_rejects_traversal_names(app):
    with app.app_context():
        for bad in ["../x.enc", "/etc/passwd", "a" * 32 + ".enc/../b", "..", ""]:
            with pytest.raises(ValueError):
                file_storage.read_decrypted(bad)


def test_upload_folder_is_outside_static_and_files_are_encrypted_at_rest(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient, PDF_BYTES)
    static_dir = Path(w.app.static_folder).resolve()
    assert static_dir not in Path(w.app.config["UPLOAD_FOLDER"]).resolve().parents
    (stored,) = list(upload_dir(w.app).glob("*.enc"))
    raw = stored.read_bytes()
    assert b"fictional prescription" not in raw and not raw.startswith(b"%PDF")
    with w.app.app_context():
        assert file_storage.read_decrypted(stored.name) == PDF_BYTES   # authorized decryption works


def test_files_cannot_be_fetched_as_static_or_by_guessing_paths(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient)
    (stored,) = list(upload_dir(w.app).glob("*.enc"))
    for url in [f"/static/{stored.name}", f"/uploads/{stored.name}", f"/static/../uploads/{stored.name}"]:
        assert w.c.patient.get(url).status_code == 404


def test_sha256_is_stored_and_matches_plaintext(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient, PDF_BYTES)
    with w.app.app_context():
        rec = MedicalRecord.query.one()
        assert rec.sha256_hash == hashlib.sha256(PDF_BYTES).hexdigest()
        assert rec.file_size == len(PDF_BYTES)
        assert integrity.load_verified_document(rec) == PDF_BYTES


def test_tampered_encrypted_file_is_blocked_and_logged(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient)
    rid = record_ids(w.app)[0]
    (stored,) = list(upload_dir(w.app).glob("*.enc"))
    blob = bytearray(stored.read_bytes())
    blob[len(blob) // 2] ^= 0x01
    stored.write_bytes(bytes(blob))
    res = w.c.patient.get(f"/records/{rid}/file")
    assert res.status_code == 409 and b"Security Alert" in res.data and PDF_BYTES not in res.data
    with w.app.app_context():
        assert AuditLog.query.filter_by(action="integrity_failure", target_id=rid).count() == 1


def test_hash_mismatch_is_blocked_and_logged(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient)
    rid = record_ids(w.app)[0]
    with w.app.app_context():
        db.session.get(MedicalRecord, rid).sha256_hash = "0" * 64
        db.session.commit()
    res = w.c.doctor.get(f"/records/{rid}/file")
    assert res.status_code == 409
    with w.app.app_context():
        entry = AuditLog.query.filter_by(action="integrity_failure").one()
        assert "hash mismatch" in entry.details


def test_missing_file_returns_404_and_is_logged(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient)
    rid = record_ids(w.app)[0]
    next(upload_dir(w.app).glob("*.enc")).unlink()
    assert w.c.patient.get(f"/records/{rid}/file").status_code == 404
    with w.app.app_context():
        assert AuditLog.query.filter_by(action="file_missing").count() == 1


def test_correction_creates_new_version_and_keeps_old_record(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient, PDF_BYTES, "v1.pdf", title="Rx original")
    old = record_ids(w.app)[0]
    corrected = PDF_BYTES + b" corrected dose"
    res = upload(w.c.doctor, w.ids.patient, corrected, "v2.pdf", title="Rx corrected", replaces_id=str(old))
    assert res.status_code == 302
    with w.app.app_context():
        recs = MedicalRecord.query.order_by(MedicalRecord.id).all()
        assert len(recs) == 2
        o, n = recs
        assert o.is_superseded and not n.is_superseded
        assert n.replaces_id == o.id and n.version == 2 and o.version == 1
        assert o.sha256_hash == hashlib.sha256(PDF_BYTES).hexdigest()
        assert integrity.load_verified_document(o) == PDF_BYTES          # old file still intact
        assert integrity.load_verified_document(n) == corrected
        assert AuditLog.query.filter_by(action="record_replaced").count() == 1
    html = w.c.patient.get("/patient").data.decode()
    assert "Rx original" in html and "Rx corrected" in html and "replaced by a newer version" in html


def test_replacement_rules(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient, title="First")
    first = record_ids(w.app)[0]
    # different type -> refused
    upload(w.c.doctor, w.ids.patient, PNG_BYTES, "a.png", record_type="report", replaces_id=str(first))
    assert len(record_ids(w.app)) == 1
    # replaced twice -> second attempt on the old (superseded) row is refused
    upload(w.c.doctor, w.ids.patient, title="Second", replaces_id=str(first))
    upload(w.c.doctor, w.ids.patient, title="Third", replaces_id=str(first))
    assert len(record_ids(w.app)) == 2


def test_no_delete_or_edit_endpoints_exist(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient)
    rid = record_ids(w.app)[0]
    for client in (w.c.doctor, w.c.patient, w.c.pharmacy):
        for method in ("delete", "put", "patch", "post"):
            assert getattr(client, method)(f"/records/{rid}/file").status_code in (403, 404, 405)
        assert client.post(f"/records/{rid}/delete").status_code in (403, 404, 405)
        assert client.post(f"/records/{rid}/edit").status_code in (403, 404, 405)
    assert record_ids(w.app) == [rid]


def test_unauthorized_and_anonymous_access_is_denied(ready, app):
    w = ready
    upload(w.c.doctor, w.ids.patient)
    rid = record_ids(w.app)[0]
    assert w.c.other_patient.get(f"/records/{rid}/file").status_code == 403
    assert w.c.pharmacy.get(f"/records/{rid}/file").status_code == 403   # no permission at all
    assert app.test_client().get(f"/records/{rid}/file").status_code == 302
    assert w.c.patient.get("/records/99999/file").status_code == 403    # guessing ids reveals nothing


def test_audit_trail_for_uploads_views_and_downloads(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient)
    rid = record_ids(w.app)[0]
    w.c.patient.get(f"/records/{rid}/file")
    w.c.patient.get(f"/records/{rid}/file?download=1")
    w.c.pharmacy.get(f"/records/{rid}/file")
    with w.app.app_context():
        actions = [a.action for a in AuditLog.query.order_by(AuditLog.id)]
        for expected in ("access_request_created", "access_request_approved", "record_uploaded",
                         "record_viewed", "record_downloaded", "record_access_denied"):
            assert expected in actions, expected
        entry = AuditLog.query.filter_by(action="record_uploaded").one()
        assert entry.user_id == w.ids.doctor and entry.target_id == rid and entry.ip_address
        assert "fictional" not in (entry.details or "")


def test_revocation_is_audited(world):
    w = world
    pid = grant(w, "doctor")
    w.c.patient.post(f"/patient/permissions/{pid}/revoke")
    with w.app.app_context():
        assert AuditLog.query.filter_by(action="permission_revoked", target_id=pid).count() == 1


def test_documents_are_not_cacheable_and_sniffing_is_disabled(ready):
    w = ready
    upload(w.c.doctor, w.ids.patient)
    res = w.c.patient.get(f"/records/{record_ids(w.app)[0]}/file")
    assert res.headers["Cache-Control"] == "no-store"
    assert res.headers["X-Content-Type-Options"] == "nosniff"
