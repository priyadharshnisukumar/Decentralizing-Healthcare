from sqlalchemy import CheckConstraint, Index

from ..extensions import db
from ..utils.clock import utcnow

RECORD_PRESCRIPTION = "prescription"
RECORD_REPORT = "report"
RECORD_CONSULTATION = "consultation"
RECORD_TYPES = (RECORD_PRESCRIPTION, RECORD_REPORT, RECORD_CONSULTATION)
RECORD_TYPE_LABELS = {
    RECORD_PRESCRIPTION: "Prescription",
    RECORD_REPORT: "Medical report",
    RECORD_CONSULTATION: "Consultation record",
}


class MedicalRecord(db.Model):
    """Metadata for one encrypted document. The file itself lives on disk.

    Records are never edited or deleted. A correction creates a new row with
    `replaces_id` pointing at the old one; the old row keeps its file and hash and
    is only flagged `is_superseded`.
    """

    __tablename__ = "medical_records"
    __table_args__ = (
        CheckConstraint(
            "record_type IN ('prescription','report','consultation')", name="ck_records_type"
        ),
        CheckConstraint("version >= 1", name="ck_records_version"),
        Index("ix_records_patient_type", "patient_id", "record_type"),
    )

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    record_type = db.Column(db.String(20), nullable=False)
    title = db.Column(db.String(150), nullable=False)
    notes = db.Column(db.String(500))

    original_filename = db.Column(db.String(150), nullable=False)  # display only
    stored_filename = db.Column(db.String(64), nullable=False, unique=True)  # uuid.enc
    mime_type = db.Column(db.String(50), nullable=False)
    file_size = db.Column(db.Integer, nullable=False)  # bytes, plaintext
    sha256_hash = db.Column(db.String(64), nullable=False)  # of the plaintext file

    version = db.Column(db.Integer, nullable=False, default=1)
    replaces_id = db.Column(db.Integer, db.ForeignKey("medical_records.id"))
    is_superseded = db.Column(db.Boolean, nullable=False, default=False)

    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    patient = db.relationship("User", foreign_keys=[patient_id], backref="records")
    uploaded_by = db.relationship("User", foreign_keys=[uploaded_by_id], backref="uploads")
    replaces = db.relationship(
        "MedicalRecord", remote_side=[id], foreign_keys=[replaces_id], backref="replaced_by"
    )

    @property
    def type_label(self):
        return RECORD_TYPE_LABELS[self.record_type]

    @property
    def is_prescription(self):
        return self.record_type == RECORD_PRESCRIPTION

    def __repr__(self):
        return f"<MedicalRecord {self.id} {self.record_type} v{self.version}>"
