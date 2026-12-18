from sqlalchemy import CheckConstraint, Index
from sqlalchemy.orm import validates
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..utils.clock import utcnow

ROLE_PATIENT = "patient"
ROLE_DOCTOR = "doctor"
ROLE_PHARMACY = "pharmacy"
ROLES = (ROLE_PATIENT, ROLE_DOCTOR, ROLE_PHARMACY)
PROFESSIONAL_ROLES = (ROLE_DOCTOR, ROLE_PHARMACY)


class User(db.Model):
    """One table for all three roles; role-specific fields are nullable."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('patient','doctor','pharmacy')", name="ck_users_role"),
        Index("ix_users_role_active_name", "role", "is_active", "name_lower"),
    )

    id = db.Column(db.Integer, primary_key=True)
    role = db.Column(db.String(16), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    name_lower = db.Column(db.String(120), nullable=False, index=True)  # for fast search
    email = db.Column(db.String(254), nullable=False, unique=True)  # stored lowercase
    phone = db.Column(db.String(20), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)

    organization = db.Column(db.String(150))  # hospital/clinic (doctor) or pharmacy name
    license_number = db.Column(db.String(60))  # professional registration number

    is_active = db.Column(db.Boolean, nullable=False, default=True)
    # Patients are verified automatically; doctors/pharmacies need an administrator.
    is_verified = db.Column(db.Boolean, nullable=False, default=False)

    failed_login_count = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    last_login_at = db.Column(db.DateTime)

    @validates("full_name")
    def _sync_name_lower(self, _key, value):
        self.name_lower = value.lower()
        return value

    @validates("email")
    def _normalise_email(self, _key, value):
        return value.strip().lower()

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_patient(self):
        return self.role == ROLE_PATIENT

    @property
    def is_doctor(self):
        return self.role == ROLE_DOCTOR

    @property
    def is_pharmacy(self):
        return self.role == ROLE_PHARMACY

    @property
    def patient_code(self):
        return f"PT-{self.id:06d}"

    @property
    def role_label(self):
        return {"patient": "Patient", "doctor": "Doctor", "pharmacy": "Pharmacy"}[self.role]

    def is_locked(self, now=None):
        return bool(self.locked_until and self.locked_until > (now or utcnow()))

    def __repr__(self):
        return f"<User {self.id} {self.role}>"
