from datetime import timedelta

from app.extensions import db
from app.models import AccessRequest, MedicalRecord, Permission, User
from app.utils.clock import utcnow
from tests.conftest import (approve, grant, latest_request_id, permission_id_for, record_ids,
                            send_request, upload)


def test_doctor_request_appears_for_patient_with_details(world):
    w = world
    send_request(w.c.doctor, "doctor", w.ids.patient, reason="Follow-up on blood pressure")
    html = w.c.patient.get("/patient").data.decode()
    assert "Dr. Asha Demo" in html and "Demo Org" in html
    assert "Follow-up on blood pressure" in html and "Doctor" in html


def test_approval_creates_exactly_one_permission(world):
    w = world
    send_request(w.c.doctor, "doctor", w.ids.patient)
    rid = latest_request_id(w.app)
    approve(w.app, w.c.patient, rid)
    with w.app.app_context():
        req = db.session.get(AccessRequest, rid)
        perm = Permission.query.filter_by(request_id=rid).one()
        assert req.status == "approved" and req.responded_at
        assert (perm.patient_id, perm.grantee_id, perm.scope) == (w.ids.patient, w.ids.doctor, "all_records")
        assert perm.revoked_at is None and perm.expires_at is not None
    approve(w.app, w.c.patient, rid)  # second approval is refused
    with w.app.app_context():
        assert Permission.query.count() == 1


def test_rejection_creates_no_permission_and_blocks_access(world):
    w = world
    send_request(w.c.doctor, "doctor", w.ids.patient)
    rid = latest_request_id(w.app)
    w.c.patient.post(f"/patient/requests/{rid}/reject")
    with w.app.app_context():
        assert db.session.get(AccessRequest, rid).status == "rejected"
        assert Permission.query.count() == 0
    assert upload(w.c.doctor, w.ids.patient).status_code == 403
    # the doctor may ask again after a rejection (patient is never forced)
    send_request(w.c.doctor, "doctor", w.ids.patient)
    with w.app.app_context():
        assert AccessRequest.query.count() == 2


def test_duplicate_pending_request_is_blocked(world):
    w = world
    send_request(w.c.doctor, "doctor", w.ids.patient)
    send_request(w.c.doctor, "doctor", w.ids.patient)
    with w.app.app_context():
        assert AccessRequest.query.count() == 1


def test_cannot_request_when_access_already_active(world):
    w = world
    grant(w, "doctor")
    send_request(w.c.doctor, "doctor", w.ids.patient)
    with w.app.app_context():
        assert AccessRequest.query.count() == 1


def test_only_the_addressed_patient_can_approve_reject_or_revoke(world):
    w = world
    send_request(w.c.doctor, "doctor", w.ids.patient)
    rid = latest_request_id(w.app)
    w.c.other_patient.post(f"/patient/requests/{rid}/approve")
    w.c.other_patient.post(f"/patient/requests/{rid}/reject")
    with w.app.app_context():
        assert db.session.get(AccessRequest, rid).status == "pending"
        assert Permission.query.count() == 0
    approve(w.app, w.c.patient, rid)
    pid = permission_id_for(w.app, rid)
    w.c.other_patient.post(f"/patient/permissions/{pid}/revoke")
    with w.app.app_context():
        assert db.session.get(Permission, pid).revoked_at is None
    w.c.patient.post(f"/patient/permissions/{pid}/revoke")
    with w.app.app_context():
        assert db.session.get(Permission, pid).revoked_at is not None


def test_revocation_takes_effect_immediately(world):
    w = world
    pid = grant(w, "doctor")
    upload(w.c.doctor, w.ids.patient, title="Before")
    rec = record_ids(w.app)[0]
    assert w.c.doctor.get(f"/records/{rec}/file").status_code == 200
    w.c.patient.post(f"/patient/permissions/{pid}/revoke")
    assert w.c.doctor.get(f"/records/{rec}/file").status_code == 403
    assert upload(w.c.doctor, w.ids.patient, title="After").status_code == 403
    assert len(record_ids(w.app)) == 1
    html = w.c.doctor.get(f"/doctor?patient={w.ids.patient}").data.decode()
    assert "Before" not in html  # no longer in the approved list or workspace


def test_expired_permission_grants_nothing(world):
    w = world
    pid = grant(w, "doctor")
    upload(w.c.doctor, w.ids.patient)
    rec = record_ids(w.app)[0]
    with w.app.app_context():
        db.session.get(Permission, pid).expires_at = utcnow() - timedelta(minutes=1)
        db.session.commit()
    assert w.c.doctor.get(f"/records/{rec}/file").status_code == 403
    assert upload(w.c.doctor, w.ids.patient).status_code == 403
    # an expired permission no longer blocks a fresh request
    send_request(w.c.doctor, "doctor", w.ids.patient)
    with w.app.app_context():
        assert AccessRequest.query.count() == 2


def test_permission_is_limited_to_the_granting_patient(world):
    w = world
    grant(w, "doctor")
    assert upload(w.c.doctor, w.ids.other_patient).status_code == 403
    assert w.c.doctor.get(f"/doctor?patient={w.ids.other_patient}").status_code == 200  # page loads, shows nothing
    assert "Anish Kumar" not in w.c.doctor.get(f"/doctor?patient={w.ids.other_patient}").data.decode()


def test_specific_record_scope_limits_doctor_to_that_record(world):
    w = world
    # a first doctor (second account) uploads two records for the patient
    w.ids.doctor2 = None
    from tests.conftest import PASSWORD  # noqa: F401
    first = w.c.doctor
    grant(w, "doctor")
    upload(first, w.ids.patient, title="Record A")
    upload(first, w.ids.patient, title="Record B", record_type="report")
    a, b = record_ids(w.app)
    # new doctor requests; patient grants only record A
    from app.models import User
    with w.app.app_context():
        d2 = User(role="doctor", full_name="Dr Second", email="second@example.com", phone="+91 90000 00001",
                  organization="Other Clinic", license_number="L2", is_verified=True)
        d2.set_password(PASSWORD)
        db.session.add(d2); db.session.commit(); d2_id = d2.id
    c2 = w.app.test_client()
    c2.post("/login", data={"email": "second@example.com", "password": PASSWORD, "role": "doctor"})
    send_request(c2, "doctor", w.ids.patient)
    approve(w.app, w.c.patient, latest_request_id(w.app), scope="specific_record", record_id=str(a))
    assert c2.get(f"/records/{a}/file").status_code == 200
    assert c2.get(f"/records/{b}/file").status_code == 403
    # doctor with specific scope can still upload; sees only their own new upload plus record A
    assert upload(c2, w.ids.patient, title="Record C").status_code == 302
    c_id = record_ids(w.app)[-1]
    assert c2.get(f"/records/{c_id}/file").status_code == 200
    assert c2.get(f"/records/{b}/file").status_code == 403


def test_specific_record_must_belong_to_the_approving_patient(world):
    w = world
    grant(w, "doctor")
    upload(w.c.doctor, w.ids.patient)
    rec = record_ids(w.app)[0]
    # other patient tries to grant the first patient's record
    send_request(w.c.doctor, "doctor", w.ids.other_patient)
    rid = latest_request_id(w.app)
    approve(w.app, w.c.other_patient, rid, scope="specific_record", record_id=str(rec))
    with w.app.app_context():
        assert db.session.get(AccessRequest, rid).status == "pending"


def test_manipulated_scope_and_duration_are_rejected(world):
    w = world
    send_request(w.c.doctor, "doctor", w.ids.patient)
    rid = latest_request_id(w.app)
    approve(w.app, w.c.patient, rid, scope="prescriptions_only")
    approve(w.app, w.c.patient, rid, scope="root")
    approve(w.app, w.c.patient, rid, duration_days="99999")
    with w.app.app_context():
        assert db.session.get(AccessRequest, rid).status == "pending"


def test_pharmacy_cannot_get_a_broader_scope_by_tampering(world):
    w = world
    send_request(w.c.pharmacy, "pharmacy", w.ids.patient)
    approve(w.app, w.c.patient, latest_request_id(w.app), scope="all_records")
    with w.app.app_context():
        assert Permission.query.one().scope == "prescriptions_only"


def test_losing_verification_removes_access(world):
    w = world
    grant(w, "doctor")
    with w.app.app_context():
        db.session.get(User, w.ids.doctor).is_verified = False
        db.session.commit()
    assert upload(w.c.doctor, w.ids.patient).status_code == 302  # decorator bounces to dashboard
    assert record_ids(w.app) == []


def test_patient_never_sees_other_patients_records(world):
    w = world
    grant(w, "doctor")
    upload(w.c.doctor, w.ids.patient)
    rec = record_ids(w.app)[0]
    assert w.c.other_patient.get(f"/records/{rec}/file").status_code == 403
    assert w.c.patient.get(f"/records/{rec}/file").status_code == 200
