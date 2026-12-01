"""
Non-destructive migration script from Hiring-Portal (Django/PostgreSQL) to KoForge (FastAPI/PostgreSQL).

Safety guarantees:
- Strictly READ-ONLY against Hiring-Portal database and files.
- Runs in --dry-run mode by default; --execute is required to write to target DB or copy files.
- Never prints credentials, emails, or password hashes.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys

from dotenv import dotenv_values
import psycopg
from sqlalchemy import create_engine, text


KOFORGE_BACKEND_DIR = Path(__file__).resolve().parents[1]
HIRING_PORTAL_DIR = KOFORGE_BACKEND_DIR.parents[1] / "Hiring-Portal" / "backend" / "config"


def build_source_dsn(hp_env_path: Path) -> str:
    env = dotenv_values(hp_env_path)
    return (
        f"dbname={env['DB_NAME']} "
        f"user={env['DB_USER']} "
        f"password={env['DB_PASSWORD']} "
        f"host={env['DB_HOST']} "
        f"port={env.get('DB_PORT', '5432')}"
    )


def find_source_resume(relative_path: str) -> Path | None:
    rel = Path(relative_path.replace("\\", "/").lstrip("/"))
    candidates = [
        HIRING_PORTAL_DIR / "private_media" / rel,
        HIRING_PORTAL_DIR / "media" / rel,
        HIRING_PORTAL_DIR / rel,
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


def find_source_profile_picture(relative_path: str) -> Path | None:
    rel = Path(relative_path.replace("\\", "/").lstrip("/"))
    candidates = [
        HIRING_PORTAL_DIR / "media" / rel,
        HIRING_PORTAL_DIR / rel,
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


def read_source_records(source_dsn: str) -> dict[str, list[dict]]:
    data: dict[str, list[dict]] = {}
    queries = {
        "users": (
            "SELECT id, username, email, first_name, last_name, password, "
            "is_staff, is_superuser, is_active, date_joined "
            "FROM auth_user ORDER BY id"
        ),
        "hr_profiles": (
            "SELECT id, user_id, profile_picture FROM accounts_hrprofile ORDER BY id"
        ),
        "jobs": (
            "SELECT id, title, department, location, description, requirements, "
            "status, created_by_id, created_at, updated_at FROM jobs_job ORDER BY id"
        ),
        "applications": (
            "SELECT id, job_id, candidate_name, email, phone, resume, tracking_id, "
            "status, created_at, updated_at FROM applications_application ORDER BY id"
        ),
        "status_histories": (
            "SELECT id, application_id, status, changed_by_id, candidate_note, "
            "internal_note, changed_at FROM applications_statushistory ORDER BY id"
        ),
    }

    with psycopg.connect(source_dsn) as conn:
        with conn.cursor() as cur:
            for key, sql in queries.items():
                cur.execute(sql)
                cols = [d[0] for d in cur.description]
                data[key] = [dict(zip(cols, row)) for row in cur.fetchall()]

    return data


def plan_file_copies(records: dict[str, list[dict]]) -> tuple[list[tuple[Path, Path]], list[str]]:
    copies: list[tuple[Path, Path]] = []
    missing: list[str] = []

    target_resumes_root = KOFORGE_BACKEND_DIR / "private_uploads"
    for app in records["applications"]:
        rel = app["resume"]
        if not rel:
            continue
        src = find_source_resume(rel)
        if src is None:
            missing.append(f"application:{app['id']}:{rel}")
        else:
            dst = target_resumes_root / rel.replace("\\", "/").lstrip("/")
            copies.append((src, dst))

    target_public_root = KOFORGE_BACKEND_DIR / "uploads"
    for prof in records["hr_profiles"]:
        rel = prof["profile_picture"]
        if not rel:
            continue
        src = find_source_profile_picture(rel)
        if src is None:
            missing.append(f"hr_profile:{prof['id']}:{rel}")
        else:
            dst = target_public_root / rel.replace("\\", "/").lstrip("/")
            copies.append((src, dst))

    return copies, missing


def execute_migration(
    records: dict[str, list[dict]],
    copies: list[tuple[Path, Path]],
    target_db_url: str,
) -> None:
    engine = create_engine(target_db_url)

    with engine.begin() as conn:
        for row in records["users"]:
            conn.execute(
                text(
                    """
                    INSERT INTO users (
                        id, username, email, first_name, last_name, password_hash,
                        is_staff, is_superuser, is_active, created_at, updated_at
                    )
                    VALUES (
                        :id, :username, :email, :first_name, :last_name, :password,
                        :is_staff, :is_superuser, :is_active, :date_joined, :date_joined
                    )
                    ON CONFLICT (id) DO NOTHING
                    """
                ),
                row,
            )

        for row in records["hr_profiles"]:
            conn.execute(
                text(
                    """
                    INSERT INTO hr_profiles (id, user_id, profile_picture)
                    VALUES (:id, :user_id, :profile_picture)
                    ON CONFLICT (id) DO NOTHING
                    """
                ),
                row,
            )

        for row in records["jobs"]:
            conn.execute(
                text(
                    """
                    INSERT INTO jobs (
                        id, title, department, location, employment_type,
                        experience_level, key_skills, description, requirements,
                        status, created_by_id, created_at, updated_at
                    )
                    VALUES (
                        :id, :title, :department, :location, 'Full-time',
                        '', '', :description, :requirements,
                        :status, :created_by_id, :created_at, :updated_at
                    )
                    ON CONFLICT (id) DO NOTHING
                    """
                ),
                row,
            )

        for row in records["applications"]:
            normalized = {
                **row,
                "email": (row["email"] or "").strip().lower(),
            }
            conn.execute(
                text(
                    """
                    INSERT INTO applications (
                        id, job_id, candidate_name, email, phone,
                        total_experience, current_company, portfolio_url,
                        cover_note, consent, resume, tracking_id, status,
                        created_at, updated_at
                    )
                    VALUES (
                        :id, :job_id, :candidate_name, :email, :phone,
                        NULL, '', '', '', true,
                        :resume, :tracking_id, :status,
                        :created_at, :updated_at
                    )
                    ON CONFLICT (id) DO NOTHING
                    """
                ),
                normalized,
            )

        for row in records["status_histories"]:
            conn.execute(
                text(
                    """
                    INSERT INTO status_histories (
                        id, application_id, status, changed_by_id,
                        candidate_note, internal_note, changed_at
                    )
                    VALUES (
                        :id, :application_id, :status, :changed_by_id,
                        :candidate_note, :internal_note, :changed_at
                    )
                    ON CONFLICT (id) DO NOTHING
                    """
                ),
                row,
            )

        for table in ("users", "hr_profiles", "jobs", "applications", "status_histories"):
            conn.execute(
                text(
                    f"""
                    SELECT setval(
                        pg_get_serial_sequence('{table}', 'id'),
                        COALESCE((SELECT MAX(id) FROM {table}), 1),
                        (SELECT COUNT(*) > 0 FROM {table})
                    )
                    """
                )
            )

    for src, dst in copies:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists():
            shutil.copy2(src, dst)


def verify_target(records: dict[str, list[dict]], target_db_url: str) -> None:
    engine = create_engine(target_db_url)
    with engine.connect() as conn:
        for table, expected_key in [
            ("users", "users"),
            ("hr_profiles", "hr_profiles"),
            ("jobs", "jobs"),
            ("applications", "applications"),
            ("status_histories", "status_histories"),
        ]:
            count = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
            print(f"Target {table}: {count} rows (source had {len(records[expected_key])})")


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate Hiring-Portal data to KoForge.")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Perform the database inserts and file copies. Without this flag, runs in dry-run mode.",
    )
    parser.add_argument(
        "--target-db-url",
        default=None,
        help="Override target SQLAlchemy DATABASE_URL (defaults to KoForge backend .env DATABASE_URL).",
    )
    args = parser.parse_args()

    hp_env_path = HIRING_PORTAL_DIR / ".env"
    kf_env_path = KOFORGE_BACKEND_DIR / ".env"

    if not hp_env_path.is_file():
        print(f"Missing source .env: {hp_env_path}", file=sys.stderr)
        return 1

    source_dsn = build_source_dsn(hp_env_path)
    records = read_source_records(source_dsn)
    copies, missing = plan_file_copies(records)

    print("=== Hiring-Portal Migration Summary ===")
    for k, rows in records.items():
        print(f"  Source {k}: {len(rows)} records")
    print(f"  Media files resolved for copy: {len(copies)}")
    print(f"  Missing source media files: {len(missing)}")
    if missing:
        for item in missing:
            print(f"    MISSING: {item}")

    if not args.execute:
        print("DRY-RUN complete. No database records or files were modified.")
        return 0

    kf_env = dotenv_values(kf_env_path)
    target_db_url = args.target_db_url or kf_env["DATABASE_URL"]
    execute_migration(records, copies, target_db_url)
    verify_target(records, target_db_url)
    print("Migration execution complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
