import pytest


def names(res):
    return [r["full_name"] for r in res.get_json()["results"]]


@pytest.fixture
def people(make_user, login):
    for n, e in [("Anish Kumar", "anish@example.com"), ("Anitha Raj", "anitha@example.com"),
                 ("Anirudh Menon", "anirudh@example.com"), ("Priya Sharma", "priya.s@example.com"),
                 ("Meena Priyadarshini", "meena@example.com"), ("Rahul Ani", "rahul@example.com")]:
        make_user("patient", n, e)
    make_user("doctor", "Dr. Anand Prakash", "anand.doc@example.com")           # not a patient
    make_user("pharmacy", "Anand Pharmacy", "anand.pharm@example.com")          # not a patient
    return {"doctor": login(make_user("doctor", "Dr Searcher", "searcher@example.com")),
            "pharmacy": login(make_user("pharmacy", "Search Pharmacy", "sp@example.com"))}


def test_doctor_prefix_search_returns_matching_patients_only(people):
    res = people["doctor"].get("/api/search/patients?q=ani")
    assert res.status_code == 200
    got = names(res)
    assert {"Anish Kumar", "Anitha Raj", "Anirudh Menon"} <= set(got)
    assert not any("Anand" in n for n in got)  # doctors/pharmacies excluded


def test_pharmacy_can_search_too(people):
    assert "Priya Sharma" in names(people["pharmacy"].get("/api/search/patients?q=priya"))


def test_prefix_matches_come_before_partial_matches(people):
    got = names(people["doctor"].get("/api/search/patients?q=ani"))
    prefix = ["Anirudh Menon", "Anish Kumar", "Anitha Raj"]
    assert got[:3] == prefix              # name starts with "ani", alphabetical
    assert got.index("Rahul Ani") > 2     # word-start match ranked after prefix matches


def test_name_prefix_ranks_before_substring(people):
    got = names(people["doctor"].get("/api/search/patients?q=priya"))
    assert got[0] == "Priya Sharma" and "Meena Priyadarshini" in got[1:]


def test_full_email_identifies_patient_and_search_is_case_insensitive(people):
    got = names(people["doctor"].get("/api/search/patients?q=ANITHA@Example.com"))
    assert got == ["Anitha Raj"]


def test_results_expose_only_safe_fields(people):
    first = people["doctor"].get("/api/search/patients?q=anish").get_json()["results"][0]
    assert set(first) == {"id", "full_name", "email", "patient_code"}


def test_empty_short_and_invalid_queries_are_graceful(people):
    d = people["doctor"]
    assert d.get("/api/search/patients").get_json()["results"] == []
    assert d.get("/api/search/patients?q=a").get_json()["results"] == []
    assert d.get("/api/search/patients?q=%25%25").get_json()["results"] == []   # '%%' is not a wildcard
    assert d.get("/api/search/patients?q=_n").get_json()["results"] == []
    assert d.get("/api/search/patients?q=" + "a" * 101).status_code == 400


def test_results_are_limited(app, make_user, login):
    for i in range(15):
        make_user("patient", f"Sam Person {i:02d}", f"sam{i}@example.com")
    d = login(make_user("doctor", "Dr Limit"))
    assert d.get("/api/search/patients?q=sam").get_json()["count"] == 8


def test_inactive_patients_are_hidden(app, make_user, login):
    from app.extensions import db
    from app.models import User
    pid = make_user("patient", "Gone Patient", "gone@example.com")
    with app.app_context():
        db.session.get(User, pid).is_active = False
        db.session.commit()
    d = login(make_user("doctor", "Dr X"))
    assert d.get("/api/search/patients?q=gone").get_json()["results"] == []


def test_patient_cannot_use_search(world):
    assert world.c.patient.get("/api/search/patients?q=ani").status_code == 403


def test_doctor_cannot_request_access_to_themselves_or_non_patients(world):
    w = world
    w.c.doctor.post("/doctor/requests", data={"patient_id": w.ids.doctor, "reason": "myself please"})
    w.c.doctor.post("/doctor/requests", data={"patient_id": w.ids.pharmacy, "reason": "a pharmacy"})
    w.c.doctor.post("/doctor/requests", data={"patient_id": 99999, "reason": "does not exist"})
    from app.models import AccessRequest
    with w.app.app_context():
        assert AccessRequest.query.count() == 0


def test_searches_are_audited_without_the_query_text(people, app):
    people["doctor"].get("/api/search/patients?q=anitha@example.com")
    from app.models import AuditLog
    with app.app_context():
        entry = AuditLog.query.filter_by(action="patient_search").one()
        assert "anitha" not in (entry.details or "")
