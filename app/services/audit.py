"""Audit logging. Entries never contain medical content, only IDs and short codes."""
from flask import has_request_context, request

from ..extensions import db
from ..models import AuditLog

# Action names (kept in one place so routes and tests agree on spelling)
REGISTER = "register"
LOGIN_SUCCESS = "login_success"
LOGIN_FAILED = "login_failed"
LOGOUT = "logout"
ACCESS_DENIED = "access_denied"
PATIENT_SEARCH = "patient_search"
REQUEST_CREATED = "access_request_created"
REQUEST_APPROVED = "access_request_approved"
REQUEST_REJECTED = "access_request_rejected"
PERMISSION_REVOKED = "permission_revoked"
RECORD_UPLOADED = "record_uploaded"
RECORD_REPLACED = "record_replaced"
RECORD_VIEWED = "record_viewed"
RECORD_DOWNLOADED = "record_downloaded"
RECORD_DENIED = "record_access_denied"
INTEGRITY_FAILURE = "integrity_failure"
FILE_MISSING = "file_missing"
MEDICINE_DISPENSED = "medicine_dispensed"
ACCOUNT_VERIFIED = "account_verified"


def log_event(action, user=None, target_type=None, target_id=None, details=None, commit=True):
    ip = request.remote_addr if has_request_context() else None
    entry = AuditLog(
        user_id=user.id if user is not None else None,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=(details or None) and details[:255],
        ip_address=ip,
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry
