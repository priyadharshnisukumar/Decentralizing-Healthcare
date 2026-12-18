from flask import Blueprint, jsonify, request

from ..models import ROLE_DOCTOR, ROLE_PHARMACY
from ..services import audit, patient_search
from ..services.authentication import get_current_user
from ..utils.decorators import role_required

bp = Blueprint("search", __name__, url_prefix="/api/search")


@bp.route("/patients")
@role_required(ROLE_DOCTOR, ROLE_PHARMACY, verified=True)
def patients():
    user = get_current_user()
    try:
        q = patient_search.normalise_query(request.args.get("q", ""))
    except patient_search.SearchQueryError as exc:
        return jsonify(error=str(exc), results=[]), 400
    results = patient_search.search_patients(q, exclude_user_id=user.id)
    if q:
        audit.log_event(audit.PATIENT_SEARCH, user, "search", None,
                        f"chars={len(q)} results={len(results)}")
    return jsonify(query=q, count=len(results),
                   results=[patient_search.serialise(p) for p in results])
