import pytest

from app.extensions import db
from app.models import AccessRequest, DispensingRecord, MedicalRecord, Permission
from tests.conftest import (PNG_BYTES, approve, grant, latest_request_id, record_ids, send_request,
                            upload)


@pytest.fixture
def setup(world):
    """Doctor has access and uploaded a prescription, a report and a consultation."""
    w = world
    grant(w, "doctor")
    upload(w.c.doctor, w.ids.patient, title="Amoxicillin Rx")
    upload(w.c.doctor, w.ids.patient, PNG_BYTES, "r.png", "report", "Secret Lab Report")
    upload(w.c.doctor, w.ids.patient, title="Consultation notes", record_type="consultation")
    w.rx, w.report, w.consult = record_ids(w.app)
    return w


def test_pharmacy_search_request_and_patient_approval(setup):
    w = setup
    found = w.c.pharmacy.get("/api/search/patients?q=priya").get_json()["results"]
    assert found and found[0]["id"] == w.ids.patient
    assert send_request(w.c.pharmacy, "pharmacy", w.ids.patient, "Dispense prescription").status_code == 302
    html = w.c.patient.get("/patient").data.decode()
    assert "Demo Pharmacy" in html and "Dispense prescription" in html and "Pharmacy" in html
    approve(w.app, w.c.patient, latest_request_id(w.app))
    with w.app.app_context():
        perm = Permission.query.filter_by(grantee_id=w.ids.pharmacy).one()
        assert perm.scope == "prescriptions_only" and perm.record_id is None


def test_no_access_before_approval(setup):
    w = setup
    assert w.c.pharmacy.get(f"/records/{w.rx}/file").status_code == 403
    send_request(w.c.pharmacy, "pharmacy", w.ids.patient)   # pending only
    assert w.c.pharmacy.get(f"/records/{w.rx}/file").status_code == 403


def test_pharmacy_can_view_prescriptions_but_not_reports(setup):
    w = setup
    grant(w, "pharmacy")
    assert w.c.pharmacy.get(f"/records/{w.rx}/file").status_code == 200
    assert w.c.pharmacy.get(f"/records/{w.rx}/file?download=1").status_code == 200
    assert w.c.pharmacy.get(f"/records/{w.report}/file").status_code == 403
    assert w.c.pharmacy.get(f"/records/{w.consult}/file").status_code == 403
    html = w.c.pharmacy.get(f"/pharmacy?patient={w.ids.patient}").data.decode()
    assert "Amoxicillin Rx" in html
    assert "Secret Lab Report" not in html and "Consultation notes" not in html


def test_pharmacy_cannot_upload_edit_replace_or_delete(setup):
    w = setup
    grant(w, "pharmacy")
    before = record_ids(w.app)
    assert upload(w.c.pharmacy, w.ids.patient, title="Fake Rx").status_code == 403
    assert upload(w.c.pharmacy, w.ids.patient, title="Replace", replaces_id=str(w.rx)).status_code == 403
    for url in (f"/records/{w.rx}/delete", f"/records/{w.rx}/edit", f"/pharmacy/prescriptions/{w.rx}/edit",
                f"/pharmacy/upload"):
        assert w.c.pharmacy.post(url, data={"title": "x"}).status_code in (403, 404, 405)
    assert w.c.pharmacy.delete(f"/records/{w.rx}/file").status_code == 405
    assert record_ids(w.app) == before
    assert 'type="file"' not in w.c.pharmacy.get(f"/pharmacy?patient={w.ids.patient}").data.decode()


def test_pharmacy_cannot_reach_other_patients(setup):
    w = setup
    grant(w, "pharmacy")
    upload_to_other = w.c.pharmacy.get(f"/pharmacy?patient={w.ids.other_patient}").data.decode()
    assert "Anish Kumar" not in upload_to_other
    assert w.c.pharmacy.get("/patient").status_code == 403
    assert w.c.pharmacy.get("/doctor").status_code == 403


def test_revoked_pharmacy_loses_access_immediately(setup):
    w = setup
    pid = grant(w, "pharmacy")
    assert w.c.pharmacy.get(f"/records/{w.rx}/file").status_code == 200
    w.c.patient.post(f"/patient/permissions/{pid}/revoke")
    assert w.c.pharmacy.get(f"/records/{w.rx}/file").status_code == 403
    res = w.c.pharmacy.post(f"/pharmacy/prescriptions/{w.rx}/dispense",
                            data={"medicine_name": "Amoxicillin", "quantity": "10"})
    assert res.status_code == 403
    with w.app.app_context():
        assert DispensingRecord.query.count() == 0


def test_dispensing_is_recorded_without_modifying_the_prescription(setup):
    w = setup
    grant(w, "pharmacy")

    def snapshot():
        with w.app.app_context():
            r = db.session.get(MedicalRecord, w.rx)
            return {c.name: getattr(r, c.name) for c in MedicalRecord.__table__.columns}

    before = snapshot()
    res = w.c.pharmacy.post(f"/pharmacy/prescriptions/{w.rx}/dispense",
                            data={"medicine_name": "Amoxicillin 500mg", "quantity": "10", "notes": "Counselled"})
    assert res.status_code == 302
    w.c.pharmacy.post(f"/pharmacy/prescriptions/{w.rx}/dispense",
                      data={"medicine_name": "Paracetamol", "quantity": "5"})   # multiple dispensings allowed
    assert snapshot() == before                                                # prescription row untouched
    assert w.c.pharmacy.get(f"/records/{w.rx}/file").status_code == 200        # file + hash still verify
    with w.app.app_context():
        rows = DispensingRecord.query.order_by(DispensingRecord.id).all()
        assert [(d.medicine_name, d.quantity) for d in rows] == [("Amoxicillin 500mg", 10), ("Paracetamol", 5)]
        assert all(d.pharmacy_id == w.ids.pharmacy and d.patient_id == w.ids.patient
                   and d.prescription_id == w.rx for d in rows)
        from app.models import AuditLog
        assert AuditLog.query.filter_by(action="medicine_dispensed").count() == 2
    page = w.c.pharmacy.get(f"/pharmacy?patient={w.ids.patient}").data.decode()
    history = w.c.pharmacy.get("/pharmacy#history").data.decode()
    assert "Dispensed 10 × Amoxicillin 500mg" in page and "Paracetamol" in history


@pytest.mark.parametrize("qty", ["0", "-3", "abc", "", "99999", "2.5"])
def test_invalid_dispense_quantities_rejected(setup, qty):
    w = setup
    grant(w, "pharmacy")
    w.c.pharmacy.post(f"/pharmacy/prescriptions/{w.rx}/dispense", data={"medicine_name": "X-med", "quantity": qty})
    with w.app.app_context():
        assert DispensingRecord.query.count() == 0


def test_cannot_dispense_reports_or_unknown_ids_or_without_role(setup):
    w = setup
    grant(w, "pharmacy")
    data = {"medicine_name": "Something", "quantity": "1"}
    assert w.c.pharmacy.post(f"/pharmacy/prescriptions/{w.report}/dispense", data=data).status_code == 403
    assert w.c.pharmacy.post("/pharmacy/prescriptions/9999/dispense", data=data).status_code == 403
    assert w.c.doctor.post(f"/pharmacy/prescriptions/{w.rx}/dispense", data=data).status_code == 403
    assert w.c.patient.post(f"/pharmacy/prescriptions/{w.rx}/dispense", data=data).status_code == 403
    with w.app.app_context():
        assert DispensingRecord.query.count() == 0


def test_superseded_prescription_is_hidden_from_and_not_dispensable_by_pharmacy(setup):
    w = setup
    grant(w, "pharmacy")
    upload(w.c.doctor, w.ids.patient, title="Corrected Rx", replaces_id=str(w.rx))
    new = record_ids(w.app)[-1]
    assert w.c.pharmacy.get(f"/records/{w.rx}/file").status_code == 403
    assert w.c.pharmacy.get(f"/records/{new}/file").status_code == 200
    data = {"medicine_name": "Old", "quantity": "1"}
    assert w.c.pharmacy.post(f"/pharmacy/prescriptions/{w.rx}/dispense", data=data).status_code == 403
    assert w.c.pharmacy.post(f"/pharmacy/prescriptions/{new}/dispense", data=data).status_code == 302
    html = w.c.pharmacy.get(f"/pharmacy?patient={w.ids.patient}").data.decode()
    assert "Corrected Rx" in html and "Amoxicillin Rx" not in html


def test_unverified_pharmacy_cannot_use_an_old_permission(setup):
    w = setup
    grant(w, "pharmacy")
    from app.models import User
    with w.app.app_context():
        db.session.get(User, w.ids.pharmacy).is_verified = False
        db.session.commit()
    assert w.c.pharmacy.get(f"/records/{w.rx}/file").status_code == 403
