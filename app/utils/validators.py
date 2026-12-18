"""Input validation helpers. Each returns (clean_value_or_data, errors)."""
import re

from ..models import PROFESSIONAL_ROLES, RECORD_TYPES, ROLES

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
_PHONE_RE = re.compile(r"^\+?[0-9 ()\-]{7,20}$")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean_text(value, max_len=None):
    text = _CONTROL.sub("", (value or "")).strip()
    text = re.sub(r"[ \t]+", " ", text)
    return text[:max_len] if max_len else text


def validate_registration(form):
    errors = {}
    data = {
        "role": clean_text(form.get("role")).lower(),
        "full_name": clean_text(form.get("full_name"), 120),
        "email": clean_text(form.get("email"), 254).lower(),
        "phone": clean_text(form.get("phone"), 20),
        "organization": clean_text(form.get("organization"), 150),
        "license_number": clean_text(form.get("license_number"), 60),
    }
    password = form.get("password") or ""

    if data["role"] not in ROLES:
        errors["role"] = "Please choose a role."
    if len(data["full_name"]) < 2 or not re.search(r"[^\W\d_]", data["full_name"]):
        errors["full_name"] = "Please enter your full name."
    if not _EMAIL_RE.match(data["email"]):
        errors["email"] = "Please enter a valid email address."
    digits = re.sub(r"\D", "", data["phone"])
    if not _PHONE_RE.match(data["phone"]) or not 7 <= len(digits) <= 15:
        errors["phone"] = "Please enter a valid phone number."

    if len(password) < 8 or len(password) > 128:
        errors["password"] = "Password must be 8 to 128 characters."
    elif not (re.search(r"[A-Za-z]", password) and re.search(r"\d", password)):
        errors["password"] = "Password must contain letters and numbers."
    elif password != (form.get("confirm_password") or ""):
        errors["confirm_password"] = "Passwords do not match."
    data["password"] = password

    if data["role"] in PROFESSIONAL_ROLES:
        label = "hospital or clinic" if data["role"] == "doctor" else "pharmacy"
        if len(data["organization"]) < 2:
            errors["organization"] = f"Please enter your {label} name."
        if len(data["license_number"]) < 3:
            errors["license_number"] = "Please enter your professional registration number."
    else:
        data["organization"] = None
        data["license_number"] = None
    return data, errors


def validate_reason(value):
    reason = clean_text(value, 500)
    if len(reason) < 5:
        return None, "Please give a reason (at least 5 characters)."
    return reason, None


def validate_upload_fields(form):
    errors = {}
    record_type = clean_text(form.get("record_type")).lower()
    title = clean_text(form.get("title"), 150)
    notes = clean_text(form.get("notes"), 500) or None
    if record_type not in RECORD_TYPES:
        errors["record_type"] = "Please choose a document type."
    if len(title) < 2:
        errors["title"] = "Please enter a title."
    return {"record_type": record_type, "title": title, "notes": notes}, errors


def validate_dispense_fields(form):
    errors = {}
    medicine = clean_text(form.get("medicine_name"), 120)
    notes = clean_text(form.get("notes"), 300) or None
    try:
        quantity = int((form.get("quantity") or "").strip())
    except ValueError:
        quantity = 0
    if len(medicine) < 2:
        errors["medicine_name"] = "Please enter the medicine name."
    if not 1 <= quantity <= 10000:
        errors["quantity"] = "Quantity must be a whole number from 1 to 10000."
    return {"medicine_name": medicine, "quantity": quantity, "notes": notes}, errors


def parse_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
