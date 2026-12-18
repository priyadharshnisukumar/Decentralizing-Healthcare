"""Patient lookup for the doctor/pharmacy autocomplete.

Two phases, so the common case uses indexes:
  1. Prefix matches (name or email starts with the text) - index range scans on
     users.name_lower and the unique users.email index.
  2. Only if there is room left: matches at the start of a later word in the name
     ("sharma" finds "Priya Sharma"), then matches anywhere in the name or email.
Results never include phone numbers, password hashes or medical data.
"""
import re

from flask import current_app
from sqlalchemy import and_, or_

from ..models import ROLE_PATIENT, User

_MAX_QUERY_CHARS = 100
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_HIGH = "\U0010ffff"


class SearchQueryError(ValueError):
    pass


def normalise_query(raw):
    if raw is None:
        return ""
    text = _CONTROL_CHARS.sub("", str(raw))
    text = " ".join(text.split()).lower()
    if len(text) > _MAX_QUERY_CHARS:
        raise SearchQueryError("Search text is too long.")
    return text


def _escape_like(text):
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _base_query(exclude_user_id):
    query = User.query.filter(User.role == ROLE_PATIENT, User.is_active.is_(True))
    if exclude_user_id is not None:
        query = query.filter(User.id != exclude_user_id)
    return query


def search_patients(raw_query, exclude_user_id=None, limit=None):
    """Return up to `limit` active patients, prefix matches first."""
    q = normalise_query(raw_query)
    if len(q) < current_app.config["SEARCH_MIN_CHARS"]:
        return []
    limit = limit or current_app.config["SEARCH_MAX_RESULTS"]

    prefix = or_(
        and_(User.name_lower >= q, User.name_lower < q + _HIGH),
        and_(User.email >= q, User.email < q + _HIGH),
    )
    found = (
        _base_query(exclude_user_id)
        .filter(prefix)
        .order_by(User.name_lower, User.email)
        .limit(limit)
        .all()
    )
    if len(found) >= limit:
        return found

    like = _escape_like(q)
    word_start = User.name_lower.like(f"% {like}%", escape="\\")
    anywhere = or_(
        User.name_lower.like(f"%{like}%", escape="\\"),
        User.email.like(f"%{like}%", escape="\\"),
    )
    seen = [u.id for u in found]
    rest = (
        _base_query(exclude_user_id)
        .filter(anywhere, ~User.id.in_(seen) if seen else True)
        .order_by(word_start.desc(), User.name_lower, User.email)
        .limit(limit - len(found))
        .all()
    )
    return found + rest


def serialise(user):
    """The only fields a doctor/pharmacy may see before approval."""
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "patient_code": user.patient_code,
    }
