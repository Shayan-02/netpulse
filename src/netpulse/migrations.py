"""Small idempotent additive schema migrations for existing 0.2 databases."""

from sqlalchemy import inspect, text

from .db import Base


def migrate(engine):
    # The single-instance MVP owns startup migrations. Stop other workers first.
    with engine.begin() as connection:
        Base.metadata.create_all(connection)
        columns = {c["name"] for c in inspect(connection).get_columns("targets")}
        if "group_name" not in columns:
            connection.execute(
                text("ALTER TABLE targets ADD COLUMN group_name VARCHAR(80) NOT NULL DEFAULT ''")
            )
        if "maintenance_until" not in columns:
            time_type = (
                "TIMESTAMP WITH TIME ZONE" if engine.dialect.name == "postgresql" else "DATETIME"
            )
            connection.execute(
                text(f"ALTER TABLE targets ADD COLUMN maintenance_until {time_type} NULL")
            )
        if (
            connection.execute(
                text("SELECT version FROM schema_revisions WHERE version = 3")
            ).first()
            is None
        ):
            connection.execute(
                text(
                    "INSERT INTO schema_revisions (version, applied_at) "
                    "VALUES (3, CURRENT_TIMESTAMP)"
                )
            )
        additions = {
            "auth_users": {
                "mfa_secret": "TEXT NULL",
                "mfa_pending": "TEXT NULL",
                "mfa_counter": "INTEGER NOT NULL DEFAULT -1",
                "auth_version": "INTEGER NOT NULL DEFAULT 0",
            },
            "notifications": {"channel": "VARCHAR(16) NOT NULL DEFAULT 'webhook'"},
        }
        for table, fields in additions.items():
            existing = {c["name"] for c in inspect(connection).get_columns(table)}
            for name, definition in fields.items():
                if name not in existing:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))
        if (
            connection.execute(
                text("SELECT version FROM schema_revisions WHERE version = 4")
            ).first()
            is None
        ):
            connection.execute(
                text(
                    "INSERT INTO schema_revisions (version, applied_at) "
                    "VALUES (4, CURRENT_TIMESTAMP)"
                )
            )
