from sqlalchemy import CheckConstraint, Index

from ..extensions import db
from ..utils.clock import utcnow


class Permission(db.Model):
    """Created when a patient approves a request. Revoking sets `revoked_at`."""

    __tablename__ = "permissions"
    __table_args__ = (
        CheckConstraint(
            "scope IN ('all_records','specific_record','prescriptions_only')", name="ck_perm_scope"
        ),
        # specific_record needs a record; other scopes must not carry one.
        CheckConstraint(
            "(scope = 'specific_record' AND record_id IS NOT NULL)"
            " OR (scope <> 'specific_record' AND record_id IS NULL)",
            name="ck_perm_record_matches_scope",
        ),
        Index("ix_perm_lookup", "grantee_id", "patient_id", "revoked_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(
        db.Integer, db.ForeignKey("access_requests.id"), nullable=False, unique=True
    )
    patient_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    grantee_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    scope = db.Column(db.String(24), nullable=False)
    record_id = db.Column(db.Integer, db.ForeignKey("medical_records.id"))

    granted_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime)  # NULL = no expiry
    revoked_at = db.Column(db.DateTime)

    request = db.relationship("AccessRequest", back_populates="permission")
    patient = db.relationship("User", foreign_keys=[patient_id])
    grantee = db.relationship("User", foreign_keys=[grantee_id], backref="permissions_received")
    record = db.relationship("MedicalRecord", foreign_keys=[record_id])

    def is_expired(self, now=None):
        return self.expires_at is not None and self.expires_at <= (now or utcnow())

    def is_active(self, now=None):
        return self.revoked_at is None and not self.is_expired(now)
