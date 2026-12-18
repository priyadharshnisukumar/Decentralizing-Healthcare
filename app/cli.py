"""Flask CLI helpers: init-db, verify-user, seed-demo."""
import click
from flask import current_app

from .extensions import db
from .models import User
from .services import audit, authentication


def register_cli(app):
    @app.cli.command("init-db")
    def init_db():
        """Create all database tables (safe to run repeatedly)."""
        db.create_all()
        click.echo("Database ready.")

    @app.cli.command("verify-user")
    @click.argument("email")
    @click.option("--revoke", is_flag=True, help="Remove verification instead of granting it.")
    def verify_user(email, revoke):
        """Administrator action: verify (or un-verify) a doctor or pharmacy account."""
        user = User.query.filter_by(email=email.strip().lower()).first()
        if user is None or user.role == "patient":
            raise click.ClickException("No doctor or pharmacy account with that email.")
        user.is_verified = not revoke
        db.session.commit()
        audit.log_event(audit.ACCOUNT_VERIFIED, None, "user", user.id, f"verified={user.is_verified}")
        click.echo(f"{user.email}: verified={user.is_verified}")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Create fictional demo accounts for local testing (password: DemoPass123)."""
        db.create_all()
        demo = [
            ("patient", "Anish Kumar", "anish.demo@example.com", None),
            ("patient", "Anitha Raj", "anitha.demo@example.com", None),
            ("patient", "Anirudh Menon", "anirudh.demo@example.com", None),
            ("patient", "Priya Demo", "priya.demo@example.com", None),
            ("doctor", "Dr. Asha Demo", "doctor.demo@example.com", "Demo General Hospital"),
            ("pharmacy", "Demo Pharmacy", "pharmacy.demo@example.com", "Demo Pharmacy"),
        ]
        created = 0
        for i, (role, name, email, org) in enumerate(demo):
            if User.query.filter_by(email=email).first():
                continue
            user = authentication.register_user({
                "role": role, "full_name": name, "email": email, "phone": f"+91 90000 0000{i}",
                "organization": org, "license_number": "DEMO-0001" if org else None,
                "password": "DemoPass123",
            })
            if role != "patient":
                user.is_verified = True
                db.session.commit()
            created += 1
        click.echo(f"Created {created} demo account(s). Password for all: DemoPass123")
