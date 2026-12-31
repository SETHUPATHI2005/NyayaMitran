"""Apply checked-in PostgreSQL schema migrations."""

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv()

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
MIGRATION_LOCK = "nyayamithra-schema-migrations"


def main() -> None:
    database_url = os.getenv("DATABASE_URL_UNPOOLED", "").strip()
    if not database_url:
        raise RuntimeError("Set DATABASE_URL_UNPOOLED to run schema migrations.")

    migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not migration_files:
        raise RuntimeError(f"No SQL migrations found in {MIGRATIONS_DIR}.")

    with psycopg.connect(database_url) as connection:
        connection.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (MIGRATION_LOCK,))
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        applied_versions = {
            row[0] for row in connection.execute("SELECT version FROM schema_migrations").fetchall()
        }
        for migration_file in migration_files:
            version = migration_file.stem
            if version in applied_versions:
                print(f"[skip] {version} already applied")
                continue
            connection.execute(migration_file.read_text(encoding="utf-8"))
            connection.execute(
                "INSERT INTO schema_migrations (version) VALUES (%s)",
                (version,),
            )
            print(f"[ok] Applied {version}")


if __name__ == "__main__":
    main()
