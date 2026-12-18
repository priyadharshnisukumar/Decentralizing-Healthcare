"""One test that walks the complete mandatory workflow end to end."""
import io

from app.models import AuditLog, DispensingRecord, MedicalRecord
from tests.conftest import PASSWORD, PDF_BYTES, PNG_BYTES


def test_complete_workflow(app):
    def register(role, name, email, **extra):
        c = app.test_client()
        data = {"role": role, "full_name": name, "email": email, "phone": "+91 98765 43210",
                "password": PASSWORD, "confirm_password": PASSWORD, **extra}
        assert c.post("/register", data=data).status_code == 302
        return c

    def login(c, email, role):
        assert c.post("/login", data={"email": email, "password": PASSWORD, "role": role}).status_code == 302

    patient = register("patient", "Anitha Raj", "anitha@example.com")
    doctor = register("doctor", "Dr. Ravi", "ravi@example.com", organization="City Clinic", license_number="MCI-1")
    pharmacy = register("pharmacy", "Care Pharmacy", "care@example.com", organization="Care Pharmacy", license_number="PH-1")
    for c, e, r in [(patient, "anitha@example.com", "patient"), (doctor, "ravi@example.com", "doctor"),
                    (pharmacy, "care@example.com", "pharmacy")]:
        login(c, e, r)

    # unverified professionals are blocked until an administrator verifies them (flask verify-user)
    assert doctor.get("/api/search/patients?q=anitha").status_code == 403
    runner = app.test_cli_runner()
    for email in ("ravi@example.com", "care@example.com"):
        assert "verified=True" in runner.invoke(args=["verify-user", email]).output

    # doctor: search -> select -> request
    hit = doctor.get("/api/search/patients?q=ani").get_json()["results"][0]
    assert hit["email"] == "anitha@example.com"
    doctor.post("/doctor/requests", data={"patient_id": hit["id"], "reason": "New consultation"})
    # patient approves
    assert b"New consultation" in patient.get("/patient").data
    patient.post("/patient/requests/1/approve", data={"duration_days": "30"})
    # doctor uploads prescription + report
    up = lambda data, name, kind, title: doctor.post(
        f"/doctor/patients/{hit['id']}/upload", content_type="multipart/form-data",
        data={"record_type": kind, "title": title, "file": (io.BytesIO(data), name)})
    assert up(PDF_BYTES, "rx.pdf", "prescription", "Flu medication").status_code == 302
    assert up(PNG_BYTES, "lab.png", "report", "Blood work").status_code == 302
    # patient views both
    assert patient.get("/records/1/file").data == PDF_BYTES
    assert patient.get("/records/2/file?download=1").data == PNG_BYTES
    # pharmacy: request -> patient approves -> sees prescription only -> dispenses
    pharmacy.post("/pharmacy/requests", data={"patient_id": hit["id"], "reason": "Dispense flu medication"})
    patient.post("/patient/requests/2/approve")
    assert pharmacy.get("/records/1/file").data == PDF_BYTES
    assert pharmacy.get("/records/2/file").status_code == 403
    assert pharmacy.post("/pharmacy/prescriptions/1/dispense",
                         data={"medicine_name": "Oseltamivir", "quantity": "10"}).status_code == 302
    # patient revokes pharmacy; access ends immediately
    patient.post("/patient/permissions/2/revoke")
    assert pharmacy.get("/records/1/file").status_code == 403
    # doctor still fine; patient revokes doctor as well
    assert doctor.get("/records/2/file").status_code == 200
    patient.post("/patient/permissions/1/revoke")
    assert doctor.get("/records/2/file").status_code == 403

    with app.app_context():
        assert MedicalRecord.query.count() == 2 and DispensingRecord.query.count() == 1
        actions = {a.action for a in AuditLog.query}
        assert {"register", "login_success", "access_request_created", "access_request_approved",
                "record_uploaded", "record_viewed", "record_downloaded", "medicine_dispensed",
                "permission_revoked", "record_access_denied", "patient_search"} <= actions
