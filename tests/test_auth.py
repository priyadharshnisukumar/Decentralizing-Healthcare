import pytest

from app.extensions import db
from app.models import AuditLog, User
from tests.conftest import PASSWORD


def register(client, role="patient", email="new@example.com", **over):
    data = {"role": role, "full_name": "Test Person", "email": email, "phone": "+91 98765 43210",
            "password": PASSWORD, "confirm_password": PASSWORD}
    if role != "patient":
        data.update(organization="Demo Org", license_number="LIC-9")
    data.update(over)
    return client.post("/register", data=data)


@pytest.mark.parametrize("role", ["patient", "doctor", "pharmacy"])
def test_registration_for_each_role(app, role):
    res = register(app.test_client(), role=role, email=f"{role}@example.com")
    assert res.status_code == 302
    with app.app_context():
        user = User.query.filter_by(email=f"{role}@example.com").one()
        assert user.role == role
        assert user.password_hash != PASSWORD and user.password_hash
        # patients are auto-verified; professionals are NOT
        assert user.is_verified is (role == "patient")


def test_duplicate_email_rejected_case_insensitively(app):
    c = app.test_client()
    register(c, email="dup@example.com")
    res = register(c, email="DUP@example.com")
    assert res.status_code == 400 and b"already exists" in res.data


@pytest.mark.parametrize("override", [
    {"email": "not-an-email"}, {"phone": "abc"}, {"password": "short", "confirm_password": "short"},
    {"password": "onlyletters", "confirm_password": "onlyletters"}, {"confirm_password": "Different123"},
    {"full_name": ""}, {"role": "admin"},
])
def test_registration_validation(app, override):
    assert register(app.test_client(), **override).status_code == 400


def test_professional_requires_organization_and_license(app):
    res = register(app.test_client(), role="doctor", organization="", license_number="")
    assert res.status_code == 400


@pytest.mark.parametrize("role,url", [("patient", "/patient"), ("doctor", "/doctor"), ("pharmacy", "/pharmacy")])
def test_login_redirects_to_own_dashboard_and_logout_ends_session(app, make_user, login, role, url):
    uid = make_user(role, "Some One")
    c = login(uid)
    res = c.get("/login")  # already logged in -> bounced to dashboard
    assert res.status_code == 302 and res.headers["Location"].endswith(url)
    assert c.get(url).status_code == 200
    assert c.post("/logout").status_code == 302
    assert c.get(url).status_code == 302  # session gone -> login redirect


def test_login_with_wrong_role_or_password_fails_generically(app, make_user):
    make_user("patient", "A Patient", "p@example.com")
    c = app.test_client()
    bad_pw = c.post("/login", data={"email": "p@example.com", "password": "wrong", "role": "patient"})
    wrong_role = c.post("/login", data={"email": "p@example.com", "password": PASSWORD, "role": "doctor"})
    unknown = c.post("/login", data={"email": "ghost@example.com", "password": PASSWORD, "role": "patient"})
    assert bad_pw.status_code == wrong_role.status_code == unknown.status_code == 401
    assert b"Invalid email, password or role." in bad_pw.data
    with app.app_context():
        assert AuditLog.query.filter_by(action="login_failed").count() == 3


def test_account_locks_after_repeated_failures(app, make_user):
    make_user("patient", "A Patient", "lock@example.com")
    c = app.test_client()
    for _ in range(5):
        c.post("/login", data={"email": "lock@example.com", "password": "bad", "role": "patient"})
    res = c.post("/login", data={"email": "lock@example.com", "password": PASSWORD, "role": "patient"})
    assert res.status_code == 401 and b"Too many failed attempts" in res.data


@pytest.mark.parametrize("who,forbidden", [
    ("patient", ["/doctor", "/pharmacy"]),
    ("doctor", ["/patient", "/pharmacy"]),
    ("pharmacy", ["/patient", "/doctor"]),
])
def test_role_based_dashboard_access(app, make_user, login, who, forbidden):
    c = login(make_user(who, "Role Tester"))
    for url in forbidden:
        assert c.get(url).status_code == 403


def test_anonymous_users_are_sent_to_login(app):
    c = app.test_client()
    for url in ["/patient", "/doctor", "/pharmacy"]:
        assert c.get(url).status_code == 302
    assert c.get("/api/search/patients?q=ab").status_code == 401
    assert c.get("/records/1/file").status_code == 302


def test_role_specific_post_routes_are_protected(world):
    w = world
    assert w.c.patient.post("/doctor/requests", data={"patient_id": 1, "reason": "hello there"}).status_code == 403
    assert w.c.pharmacy.post("/doctor/requests", data={"patient_id": 1, "reason": "hello there"}).status_code == 403
    assert w.c.doctor.post("/pharmacy/requests", data={"patient_id": 1, "reason": "hello there"}).status_code == 403
    assert w.c.doctor.post("/patient/requests/1/approve").status_code == 403
    assert w.c.pharmacy.post("/patient/permissions/1/revoke").status_code == 403


def test_csrf_blocks_forms_without_token(tmp_path):
    from cryptography.fernet import Fernet
    from app import create_app
    from app.config import Config

    class CsrfConfig(Config):
        TESTING = True
        SECRET_KEY = "k"
        FILE_ENCRYPTION_KEY = Fernet.generate_key().decode()
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'c.db'}"
        UPLOAD_FOLDER = str(tmp_path / "u")
        WTF_CSRF_ENABLED = True

    c = create_app(CsrfConfig).test_client()
    res = c.post("/login", data={"email": "a@b.com", "password": "x", "role": "patient"})
    assert res.status_code == 400
    # the login page itself carries a token
    assert b'name="csrf_token"' in c.get("/login").data


def test_unverified_professional_cannot_search_or_request(app, make_user, login):
    patient = make_user("patient", "Priya Demo")
    doctor = login(make_user("doctor", "Dr Pending", verified=False))
    assert doctor.get("/doctor").status_code == 200  # can log in and see the notice
    assert doctor.get("/api/search/patients?q=priya").status_code == 403
    doctor.post("/doctor/requests", data={"patient_id": patient, "reason": "needed now"})
    with app.app_context():
        from app.models import AccessRequest
        assert AccessRequest.query.count() == 0


def test_unverified_professionals_see_notice_and_verified_see_search_box(app, make_user, login):
    pending = login(make_user("doctor", "Dr Pending", verified=False))
    ok = login(make_user("pharmacy", "Verified Pharmacy"))
    assert b"awaiting verification" in pending.get("/doctor").data
    assert b"data-search-input" not in pending.get("/doctor").data
    page = ok.get("/pharmacy").data
    assert b"data-search-input" in page and b"awaiting verification" not in page
