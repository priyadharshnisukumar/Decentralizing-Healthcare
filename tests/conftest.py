"""Shared fixtures. Every test gets a fresh temporary database and upload folder.
All accounts and documents are fictional."""
import io
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from app import create_app
from app.config import Config
from app.extensions import db
from app.models import AccessRequest, MedicalRecord, Permission, User

PASSWORD = "DemoPass123"
PDF_BYTES = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\nfictional prescription"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"fictional-report-image" * 5


@pytest.fixture(autouse=True)
def fast_password_hashing(monkeypatch):
    """scrypt is deliberately slow; use a cheap PBKDF2 setting in tests only."""
    from werkzeug.security import generate_password_hash as real

    monkeypatch.setattr("app.models.user.generate_password_hash",
                        lambda pw: real(pw, method="pbkdf2:sha256:1000"))


@pytest.fixture
def app(tmp_path):
    class TestConfig(Config):
        TESTING = True
        SECRET_KEY = "test-secret"
        FILE_ENCRYPTION_KEY = Fernet.generate_key().decode()
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'test.db'}"
        UPLOAD_FOLDER = str(tmp_path / "uploads")
        WTF_CSRF_ENABLED = False
        MAX_UPLOAD_MB = 1
        MAX_CONTENT_LENGTH = 3 * 1024 * 1024

    application = create_app(TestConfig)
    yield application


@pytest.fixture
def make_user(app):
    counter = {"n": 0}

    def _make(role, name, email=None, verified=True, organization=None):
        counter["n"] += 1
        with app.app_context():
            user = User(
                role=role, full_name=name, phone="+91 90000 00000",
                email=email or f"user{counter['n']}@example.com",
                organization=organization or (None if role == "patient" else "Demo Org"),
                license_number=None if role == "patient" else "LIC-1",
                is_verified=verified,
            )
            user.set_password(PASSWORD)
            db.session.add(user)
            db.session.commit()
            return user.id

    return _make


@pytest.fixture
def login(app):
    def _login(user_id, client=None):
        client = client or app.test_client()
        with app.app_context():
            user = db.session.get(User, user_id)
            res = client.post("/login", data={"email": user.email, "password": PASSWORD, "role": user.role})
        assert res.status_code == 302, res.data
        return client

    return _login


@pytest.fixture
def world(app, make_user, login):
    """A patient, a verified doctor and a verified pharmacy, each logged in."""
    ids = SimpleNamespace(
        patient=make_user("patient", "Priya Demo", "priya.demo@example.com"),
        other_patient=make_user("patient", "Anish Kumar", "anish.demo@example.com"),
        doctor=make_user("doctor", "Dr. Asha Demo", "doctor.demo@example.com"),
        pharmacy=make_user("pharmacy", "Demo Pharmacy", "pharmacy.demo@example.com"),
    )
    clients = SimpleNamespace(
        patient=login(ids.patient), other_patient=login(ids.other_patient),
        doctor=login(ids.doctor), pharmacy=login(ids.pharmacy),
    )
    return SimpleNamespace(ids=ids, c=clients, app=app)


# ---- workflow helpers -------------------------------------------------------

def send_request(client, role, patient_id, reason="Needed for treatment"):
    return client.post(f"/{role}/requests", data={"patient_id": patient_id, "reason": reason})


def latest_request_id(app):
    with app.app_context():
        return AccessRequest.query.order_by(AccessRequest.id.desc()).first().id


def permission_id_for(app, request_id):
    with app.app_context():
        return Permission.query.filter_by(request_id=request_id).one().id


def approve(app, patient_client, request_id, **form):
    return patient_client.post(f"/patient/requests/{request_id}/approve", data=form)


def grant(world, role, **form):
    """requester -> request -> patient approves. Returns permission id."""
    requester = getattr(world.c, role)
    send_request(requester, role, world.ids.patient)
    rid = latest_request_id(world.app)
    approve(world.app, world.c.patient, rid, **form)
    return permission_id_for(world.app, rid)


def upload(client, patient_id, data=PDF_BYTES, name="rx.pdf", record_type="prescription",
           title="Rx", **extra):
    form = {"record_type": record_type, "title": title, "file": (io.BytesIO(data), name), **extra}
    return client.post(f"/doctor/patients/{patient_id}/upload", data=form,
                       content_type="multipart/form-data")


def record_ids(app, **filters):
    with app.app_context():
        return [r.id for r in MedicalRecord.query.filter_by(**filters).order_by(MedicalRecord.id)]
