from sqlalchemy import CheckConstraint, Index, text

from ..extensions import db
from ..utils.clock import utcnow

STATUS_PENDING = "pending"
STATUS_APPROVED = "approved"
STATUS_REJECTED = "rejected"

SCOPE_ALL_RECORDS = "all_records"
SCOPE_SPECIFIC_RECORD = "specific_record"
SCOPE_PRESCRIPTIONS_ONLY = "prescriptions_only"
SCOPES = (SCOPE_ALL_RECORDS, SCOPE_SPECIFIC_RECORD, SCOPE_PRESCRIPTIONS_ONLY)


class AccessRequest(db.Model):
    """A doctor's or pharmacy's request for access to one patient's data."""

    __tablename__ = "access_requests"
    __table_args__ = (
        CheckConstraint("status IN ('pending','approved','rejected')", name="ck_requests_status"),
        CheckConstraint(
            "requested_scope IN ('all_records','specific_record','prescriptions_only')",
            name="ck_requests_scope",
        ),
        CheckConstraint("requester_id <> patient_id", name="ck_requests_not_self"),
        # At most one *pending* request per requester/patient pair.
        Index(
            "uq_requests_one_pending",
            "requester_id",
            "patient_id",
            unique=True,
            sqlite_where=text("status = 'pending'"),
        ),
        Index("ix_requests_patient_status", "patient_id", "status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    requester_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    requested_scope = db.Column(db.String(24), nullable=False)
    reason = db.Column(db.String(500), nullable=False)
    status = db.Column(db.String(10), nullable=False, default=STATUS_PENDING)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    responded_at = db.Column(db.DateTime)

    requester = db.relationship("User", foreign_keys=[requester_id], backref="sent_requests")
    patient = db.relationship("User", foreign_keys=[patient_id], backref="received_requests")
    permission = db.relationship("Permission", back_populates="request", uselist=False)

    @property
    def access_state(self):
        """Human-friendly state: pending / rejected / active / expired / revoked."""
        if self.status != STATUS_APPROVED:
            return self.status
        perm = self.permission
        if perm is None:
            return STATUS_APPROVED
        if perm.revoked_at is not None:
            return "revoked"
        if perm.is_expired():
            return "expired"
        return "active"
