"""least-privilege database roles

- newspulse_ro: SELECT only. Used by the public FastAPI service.
- newspulse_rw: SELECT/INSERT/UPDATE/DELETE on data. Used by scheduled jobs.
The migration owner keeps DDL rights. Passwords are NEVER set here; set them
out-of-band:  ALTER ROLE newspulse_ro WITH PASSWORD '...';

Revision ID: a1b2c3d4e5f6
Revises: d2eacb45d5a1
Create Date: 2026-12-12 22:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "d2eacb45d5a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for role in ("newspulse_ro", "newspulse_rw"):
        op.execute(
            f"""
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                    CREATE ROLE {role} LOGIN;
                END IF;
            END
            $$;
            """
        )
        op.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
        op.execute(f"GRANT CONNECT ON DATABASE {_current_db()} TO {role}")

    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA public TO newspulse_ro")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO newspulse_ro")

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO newspulse_rw"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO newspulse_rw")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO newspulse_rw"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO newspulse_rw"
    )
    # The RW role must not be able to change the migration history.
    op.execute("REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM newspulse_rw")


def _current_db() -> str:
    return op.get_bind().exec_driver_sql("SELECT current_database()").scalar_one()


def downgrade() -> None:
    # Roles are cluster-wide (shared with other databases), so only revoke here.
    for role in ("newspulse_ro", "newspulse_rw"):
        op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM {role}")
        op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM {role}")
        op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {role}")
        op.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {role}")
        op.execute(f"REVOKE USAGE ON SCHEMA public FROM {role}")
