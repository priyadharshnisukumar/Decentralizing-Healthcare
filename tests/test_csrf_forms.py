"""With CSRF protection ON, real browser-style flows must work: every POST form needs a token."""
import io
import re

import pytest
from cryptography.fernet import Fernet

from app import create_app
from app.config import Config
from app.extensions import db
from app.models import User
from tests.conftest import PASSWORD, PDF_BYTES


@pytest.fixture
def csrf_app(tmp_path):
    class C(Config):
        TESTING = True
        SECRET_KEY = "k"
        FILE_ENCRYPTION_KEY = Fernet.generate_key().decode()
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'c.db'}"
        UPLOAD_FOLDER = str(tmp_path / "u")
        WTF_CSRF_ENABLED = True
    app = create_app(C)
    with app.app_context():
        for role, name, email in [("patient", "Priya Demo", "p@example.com"),
                                  ("doctor", "Dr Demo", "d@example.com"),
                                  ("pharmacy", "Demo Pharmacy", "ph@example.com")]:
            u = User(role=role, full_name=name, email=email, phone="+91 90000 00000", is_verified=True,
                     organization=None if role == "patient" else "Org", license_number=None if role == "patient" else "L1")
            u.set_password(PASSWORD)
            db.session.add(u)
        db.session.commit()
    return app


def token(client, url="/login"):
    html = client.get(url).data.decode()
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def browser_login(app, email, role):
    c = app.test_client()
    res = c.post("/login", data={"email": email, "password": PASSWORD, "role": role, "csrf_token": token(c)})
    assert res.status_code == 302
    return c


def test_every_post_form_on_every_dashboard_carries_a_token(csrf_app):
    app = csrf_app
    patient = browser_login(app, "p@example.com", "patient")
    doctor = browser_login(app, "d@example.com", "doctor")
    pharmacy = browser_login(app, "ph@example.com", "pharmacy")
    # create data so request/approve/revoke/upload/dispense forms are all rendered
    t = token(doctor, "/doctor")
    doctor.post("/doctor/requests", data={"patient_id": 1, "reason": "Needed now", "csrf_token": t})
    t = token(patient, "/patient")
    patient.post("/patient/requests/1/approve", data={"csrf_token": t})
    t = token(doctor, "/doctor")
    up = doctor.post("/doctor/patients/1/upload", content_type="multipart/form-data",
                     data={"record_type": "prescription", "title": "Rx", "csrf_token": t,
                           "file": (io.BytesIO(PDF_BYTES), "rx.pdf")})
    assert up.status_code == 302
    t = token(pharmacy, "/pharmacy")
    pharmacy.post("/pharmacy/requests", data={"patient_id": 1, "reason": "Dispense Rx", "csrf_token": t})
    patient.post("/patient/requests/2/approve", data={"csrf_token": token(patient, "/patient")})

    pages = [(patient, "/patient"), (doctor, "/doctor?patient=1"), (pharmacy, "/pharmacy?patient=1"),
             (doctor, "/doctor"), (pharmacy, "/pharmacy")]
    forms_seen = 0
    for client, url in pages:
        html = client.get(url).data.decode()
        for form in re.findall(r"<form\b[^>]*method=\"POST\".*?</form>", html, flags=re.S | re.I):
            forms_seen += 1
            assert 'name="csrf_token"' in form, (url, form[:120])
    assert forms_seen >= 12
    for client, url in [(doctor, "/doctor"), (pharmacy, "/pharmacy")]:
        html = client.get(url).data.decode()
        assert "data-search-input" in html and "awaiting verification" not in html
    # and the dispense + revoke flows work with real tokens
    t = token(pharmacy, "/pharmacy?patient=1")
    assert pharmacy.post("/pharmacy/prescriptions/1/dispense",
                         data={"medicine_name": "Med", "quantity": "2", "csrf_token": t}).status_code == 302
    assert patient.post("/patient/permissions/2/revoke", data={"csrf_token": token(patient, "/patient")}).status_code == 302
    assert pharmacy.get("/records/1/file").status_code == 403


def test_post_without_token_is_rejected_for_authenticated_users(csrf_app):
    patient = browser_login(csrf_app, "p@example.com", "patient")
    assert patient.post("/logout").status_code == 400
    assert patient.get("/patient").status_code == 200   # still logged in
