from sqlalchemy import CheckConstraint

from ..extensions import db
from ..utils.clock import utcnow


class DispensingRecord(db.Model):
    """A pharmacy's note that medicine was handed over.

    Kept separate from the prescription: dispensing never changes MedicalRecord.
    """

    __tablename__ = "dispensing_records"
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_dispense_quantity"),)

    id = db.Column(db.Integer, primary_key=True)
    pharmacy_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    prescription_id = db.Column(
        db.Integer, db.ForeignKey("medical_records.id"), nullable=False, index=True
    )
    permission_id = db.Column(db.Integer, db.ForeignKey("permissions.id"), nullable=False)

    medicine_name = db.Column(db.String(120), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    notes = db.Column(db.String(300))
    dispensed_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    pharmacy = db.relationship("User", foreign_keys=[pharmacy_id])
    patient = db.relationship("User", foreign_keys=[patient_id])
    prescription = db.relationship("MedicalRecord", backref="dispensings")
    permission = db.relationship("Permission")
