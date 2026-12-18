# DecentralizingHealthcare

A secure, patient-centric health record system. **Patients control who can see their records.**
Doctors upload prescriptions and reports and can read records only after a patient approves.
Pharmacies can read approved prescriptions only and record what they dispense.

Built with Flask, SQLAlchemy + SQLite, HTML/CSS/JavaScript (Tailwind via CDN, as in the original UI).
There is **no blockchain**: records live in a conventional database; files are encrypted on disk and
protected with SHA-256 integrity checks.

---

## Roles and workflow

| Role | Can do | Cannot do |
|---|---|---|
| **Patient** | Register, view own records/prescriptions/reports, download them, approve or reject requests, set an expiry, revoke access | Upload documents |
| **Doctor** | Search patients (live autocomplete), request access with a reason; after approval view authorized records and upload prescriptions / reports / consultations; upload a corrected version of their own document | See patients who haven't approved; delete or overwrite anything |
| **Pharmacy** | Search patients, request prescription access; after approval view/download **current prescriptions only** and record dispensing | Upload, edit, replace or delete anything; see reports or consultations |

1. Doctor/pharmacy searches a patient (email or name, prefix matches first) → selects → writes a reason → request is sent.
2. Patient sees requester name, organization, role, reason and date → **Approve** (choosing scope + duration) or **Reject**.
3. Approval creates a `Permission`. Every protected request re-checks it, so **revocation is immediate**.
4. Doctor uploads documents → patient sees them → pharmacy (separately approved) sees prescriptions → records dispensing in a separate table.

Professional accounts are **not trusted automatically**: doctors and pharmacies start *unverified* and cannot search or request access until an administrator runs `flask verify-user <email>`.

## Quick start

```bash
# 1. Create a virtual environment and install dependencies
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 2. Create your .env (never commit it)
cp .env.example .env              # Windows: copy .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# paste the first value into SECRET_KEY and the second into FILE_ENCRYPTION_KEY in .env

# 3. Create the database (also happens automatically on start-up)
flask --app run init-db           # creates instance/healthcare.db

# 4. (Optional) fictional demo accounts, password DemoPass123
flask --app run seed-demo

# 5. Run
python run.py                     # http://127.0.0.1:5000
```

**Verify a doctor or pharmacy** (administrator step):

```bash
flask --app run verify-user doctor.demo@example.com
flask --app run verify-user someone@example.com --revoke    # remove verification
```
(`seed-demo` already verifies its demo doctor and pharmacy.)

Demo logins (after `seed-demo`): `anish.demo@example.com`, `anitha.demo@example.com`, `anirudh.demo@example.com`,
`priya.demo@example.com` (patients), `doctor.demo@example.com`, `pharmacy.demo@example.com` — all `DemoPass123`.
Try typing `ani` in the doctor's search box.

**Back up `FILE_ENCRYPTION_KEY`.** Files encrypted with a lost key cannot be recovered.

## Tests

```bash
python -m pytest -q
```
Tests use a temporary database and upload folder per test and only fictional data. They cover registration,
login/logout, role isolation, search ranking, the full request→approve→upload→view→pharmacy→dispense
workflow, rejection, revocation, expiry, scope limits, encryption at rest, SHA-256 verification,
tampering, versioned corrections, audit logging and CSRF.

## Project structure

```
app/
  __init__.py        application factory, security headers, error pages
  config.py          settings from environment / .env
  extensions.py      db + CSRF objects
  cli.py             init-db, verify-user, seed-demo
  models/            User, MedicalRecord, AccessRequest, Permission, DispensingRecord, AuditLog
  routes/            auth, patient, doctor, pharmacy, search (JSON API), records (downloads)
  services/          authentication, permissions (ALL access rules), file_storage, integrity, audit, patient_search
  utils/             decorators (role guards), validators, clock
  templates/         base, index, login, register, 3 dashboards, shared components, error pages
  static/            css/style.css, js/ (main, patient_search), images/
tests/               pytest suite
uploads/             encrypted files (outside static/, git-ignored)
instance/            SQLite database (git-ignored)
run.py
```

## Security design

* **Passwords** hashed with Werkzeug (scrypt); login throttling locks an account for 15 minutes after 5 failures; generic error messages.
* **Sessions** are signed Flask sessions (HttpOnly, SameSite=Lax, 60-minute idle timeout); the session is reset at login.
* **CSRF** protection (Flask-WTF) on every POST form.
* **RBAC + database-backed permissions**: each route uses a role guard, and every record access goes through `services/permissions.py`, which checks the user, role, patient ownership, grantee, scope, revocation, expiry, record type and (for professionals) active + verified status. Hiding buttons is never relied on.
* **Scopes**: `all_records`, `specific_record` (one record, plus anything that doctor uploaded), `prescriptions_only` (pharmacies; current prescriptions only). A patient chooses the scope and an expiry (24 h, 7/30/90 days, none) when approving.
* **Files**: validated extension *and* file signature (PDF/JPG/PNG), size limit, random internal filename (user filenames are never paths), stored in `uploads/` outside `static/`, encrypted with Fernet (authenticated encryption) using a key from the environment.
* **Integrity**: SHA-256 of the original file is stored in the database. On every view/download the file is decrypted, re-hashed and compared; failures are blocked, show a security alert and are logged. (SHA-256 is a fingerprint, not encryption.)
* **Downloads** only via `GET /records/<id>/file` after authentication + authorization + integrity check; responses are `no-store`, `nosniff`.
* **No overwrites/deletes**: documents are immutable rows. A correction is a new version (`replaces_id`); the old version keeps its file, hash and audit trail. Dispensing writes to a separate table and never touches the prescription.
* **Audit log**: registration, login success/failure, logout, searches (length and result count only), requests, approvals/rejections, revocations, uploads, views, downloads, denied access, integrity failures, dispensing. No medical content is logged.

## Known limitations (honest notes)

* Tailwind and fonts load from CDNs (as in the original UI), so the pages need internet access. For production, build Tailwind locally.
* Use HTTPS in production and set `SESSION_COOKIE_SECURE=true`. Run with a real WSGI server (e.g. gunicorn), not `python run.py`.
* The audit log is a normal database table: it is append-only in the application, but a database administrator could still edit it.
* Files are encrypted/decrypted in memory (fine for the 10 MB limit). There is a single encryption key; key rotation is not implemented.
* There is no password-reset flow (the original reset pages had no backend and needed email infrastructure).
* No Content-Security-Policy on app pages because Tailwind's CDN needs inline scripts (document responses do send a strict CSP).
* SQLite is used for simplicity; search prefix matches use indexes, but the fallback "contains" search scans, which is fine at this scale.

## Summary of changes from the original project

**Removed**: `blockchain.py`, Web3/Ganache, the Solidity contract address/ABI, all "blockchain" wording in the UI, the bundled `venv/`, nested `.git` folders, the two stray databases, the debug `/test` route, and the uploaded sample files (they appeared to be personal documents such as a marksheet and a certificate and should not live in a repository).
**Kept**: project name, Tailwind look (colors, Inter + Material Symbols, rounded cards, blurred sticky header, bottom navigation, role-selector pills), landing/login/register layouts, the integrity-failure page.
**Refactored**: one 500-line `app.py` with raw SQL → application factory, blueprints, services, SQLAlchemy models. Three separate user tables → one `users` table with a role. Emails-as-foreign-keys → integer foreign keys. Request status flags → `AccessRequest` + `Permission`.
**Fixed original security problems**: unauthenticated approve/decline/revoke/download routes; path traversal in `/download/<path>`; hard-coded `secret_key`; user-supplied filenames used as paths (files overwrote each other); unencrypted files; pharmacies seeing all records; rejecting deleted the request; any patient could be viewed by changing the URL; no CSRF.
**Added**: scoped, expiring, revocable permissions; search with autocomplete; verification of professional accounts; encryption + SHA-256; versioned corrections; dispensing records; audit log; CLI helpers; tests.
**Merged pages**: the 16 original pages became three tabbed dashboards (patient/doctor/pharmacy) plus login, register, landing and error pages. The forgot-password pages were dropped.
