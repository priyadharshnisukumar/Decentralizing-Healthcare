"""All authorization rules live here, so routes stay thin and the rules stay consistent.

A user can see a record only if:
  * patient  - the record belongs to them;
  * doctor   - an ACTIVE permission from that patient covers it
               (all_records, or specific_record for that record or the doctor's own uploads);
  * pharmacy - an ACTIVE prescriptions_only permission exists AND the record is a
               current (not superseded) prescription.
"ACTIVE" means: not revoked, not expired, and the holder is an active, verified professional.
"""
from datetime import timedelta

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import (
    PROFESSIONAL_ROLES,
    RECORD_PRESCRIPTION,
    ROLE_DOCTOR,
    ROLE_PATIENT,
    ROLE_PHARMACY,
    SCOPE_ALL_RECORDS,
    SCOPE_PRESCRIPTIONS_ONLY,
    SCOPE_SPECIFIC_RECORD,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
    AccessRequest,
    MedicalRecord,
    Permission,
    User,
)
from ..utils.clock import utcnow

ALLOWED_DURATION_DAYS = (1, 7, 30, 90, 0)  # 0 = no expiry
DEFAULT_DURATION_DAYS = 30


class PermissionServiceError(Exception):
    """A user-facing reason why an access action was refused."""


def in_good_standing(user):
    return bool(user and user.is_active and user.is_verified and user.role in PROFESSIONAL_ROLES)


def active_permissions_for(grantee_id, patient_id=None):
    now = utcnow()
    query = Permission.query.filter(
        Permission.grantee_id == grantee_id,
        Permission.revoked_at.is_(None),
        or_(Permission.expires_at.is_(None), Permission.expires_at > now),
    )
    if patient_id is not None:
        query = query.filter(Permission.patient_id == patient_id)
    return query


def _permission_covers(user, perms, record):
    for perm in perms:
        if user.role == ROLE_DOCTOR:
            if perm.scope == SCOPE_ALL_RECORDS:
                return perm
            if perm.scope == SCOPE_SPECIFIC_RECORD and (
                perm.record_id == record.id or record.uploaded_by_id == user.id
            ):
                return perm
        elif user.role == ROLE_PHARMACY:
            if (
                perm.scope == SCOPE_PRESCRIPTIONS_ONLY
                and record.record_type == RECORD_PRESCRIPTION
                and not record.is_superseded
            ):
                return perm
    return None


def can_view_record(user, record):
    if user is None or record is None:
        return False
    if user.role == ROLE_PATIENT:
        return record.patient_id == user.id
    if not in_good_standing(user):
        return False
    perms = active_permissions_for(user.id, record.patient_id).all()
    return _permission_covers(user, perms, record) is not None


def visible_records(user, patient_id):
    """Records of one patient that `user` may see, newest first."""
    records = (
        MedicalRecord.query.filter_by(patient_id=patient_id)
        .order_by(MedicalRecord.created_at.desc(), MedicalRecord.id.desc())
        .all()
    )
    if user.role == ROLE_PATIENT:
        return records if user.id == patient_id else []
    if not in_good_standing(user):
        return []
    perms = active_permissions_for(user.id, patient_id).all()
    return [r for r in records if _permission_covers(user, perms, r)]


def get_upload_permission(doctor, patient_id):
    """The active doctor permission that allows uploading for this patient, or None."""
    if doctor.role != ROLE_DOCTOR or not in_good_standing(doctor):
        return None
    return (
        active_permissions_for(doctor.id, patient_id)
        .filter(Permission.scope.in_([SCOPE_ALL_RECORDS, SCOPE_SPECIFIC_RECORD]))
        .first()
    )


def get_dispense_permission(pharmacy, record):
    """Permission under which this pharmacy may dispense this prescription, or None."""
    if pharmacy.role != ROLE_PHARMACY or not in_good_standing(pharmacy):
        return None
    if record.record_type != RECORD_PRESCRIPTION or record.is_superseded:
        return None
    return (
        active_permissions_for(pharmacy.id, record.patient_id)
        .filter(Permission.scope == SCOPE_PRESCRIPTIONS_ONLY)
        .first()
    )


def approved_patients(user):
    """[(patient, permission)] this professional can currently access, by name."""
    perms = active_permissions_for(user.id).all()
    if user.role == ROLE_DOCTOR:
        perms = [p for p in perms if p.scope in (SCOPE_ALL_RECORDS, SCOPE_SPECIFIC_RECORD)]
    else:
        perms = [p for p in perms if p.scope == SCOPE_PRESCRIPTIONS_ONLY]
    seen, result = set(), []
    for perm in perms:
        if perm.patient_id not in seen and perm.patient.is_active:
            seen.add(perm.patient_id)
            result.append((perm.patient, perm))
    return sorted(result, key=lambda pair: pair[0].name_lower)


# ---- request lifecycle ------------------------------------------------------


def create_access_request(requester, patient_id, reason):
    if not in_good_standing(requester):
        raise PermissionServiceError("Your account must be verified before you can request access.")
    patient = db.session.get(User, patient_id) if patient_id else None
    if patient is None or patient.role != ROLE_PATIENT or not patient.is_active:
        raise PermissionServiceError("Patient not found.")
    if patient.id == requester.id:
        raise PermissionServiceError("You cannot request access to your own account.")

    if AccessRequest.query.filter_by(
        requester_id=requester.id, patient_id=patient.id, status=STATUS_PENDING
    ).first():
        raise PermissionServiceError("You already have a pending request for this patient.")
    if get_upload_permission(requester, patient.id) or (
        requester.role == ROLE_PHARMACY
        and active_permissions_for(requester.id, patient.id)
        .filter(Permission.scope == SCOPE_PRESCRIPTIONS_ONLY)
        .first()
    ):
        raise PermissionServiceError("You already have active access to this patient.")

    scope = SCOPE_ALL_RECORDS if requester.role == ROLE_DOCTOR else SCOPE_PRESCRIPTIONS_ONLY
    req = AccessRequest(
        requester_id=requester.id, patient_id=patient.id, requested_scope=scope, reason=reason
    )
    db.session.add(req)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise PermissionServiceError("You already have a pending request for this patient.")
    return req


def _own_pending_request(patient, request_id):
    req = db.session.get(AccessRequest, request_id)
    if req is None or req.patient_id != patient.id:
        raise PermissionServiceError("Request not found.")  # same message: no information leak
    if req.status != STATUS_PENDING:
        raise PermissionServiceError("This request has already been answered.")
    return req


def approve_request(patient, request_id, scope=None, record_id=None,
                    duration_days=DEFAULT_DURATION_DAYS):
    req = _own_pending_request(patient, request_id)
    requester = req.requester
    if not in_good_standing(requester):
        raise PermissionServiceError("The requester's account is no longer eligible for access.")
    if duration_days not in ALLOWED_DURATION_DAYS:
        raise PermissionServiceError("Invalid access duration.")

    if requester.role == ROLE_PHARMACY:
        scope, record_id = SCOPE_PRESCRIPTIONS_ONLY, None
    else:
        scope = scope or SCOPE_ALL_RECORDS
        if scope not in (SCOPE_ALL_RECORDS, SCOPE_SPECIFIC_RECORD):
            raise PermissionServiceError("Invalid access scope.")
        if scope == SCOPE_SPECIFIC_RECORD:
            record = db.session.get(MedicalRecord, record_id) if record_id else None
            if record is None or record.patient_id != patient.id:
                raise PermissionServiceError("Please choose one of your own records.")
        else:
            record_id = None

    now = utcnow()
    req.status = STATUS_APPROVED
    req.responded_at = now
    perm = Permission(
        request_id=req.id,
        patient_id=patient.id,
        grantee_id=requester.id,
        scope=scope,
        record_id=record_id,
        granted_at=now,
        expires_at=now + timedelta(days=duration_days) if duration_days else None,
    )
    db.session.add(perm)
    db.session.commit()
    return perm


def reject_request(patient, request_id):
    req = _own_pending_request(patient, request_id)
    req.status = STATUS_REJECTED
    req.responded_at = utcnow()
    db.session.commit()
    return req


def revoke_permission(patient, permission_id):
    perm = db.session.get(Permission, permission_id)
    if perm is None or perm.patient_id != patient.id:  # only the granting patient may revoke
        raise PermissionServiceError("Permission not found.")
    if perm.revoked_at is not None:
        raise PermissionServiceError("This permission was already revoked.")
    perm.revoked_at = utcnow()
    db.session.commit()
    return perm
