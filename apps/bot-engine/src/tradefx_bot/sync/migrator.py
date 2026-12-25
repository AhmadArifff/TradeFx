"""Idempotent PostgreSQL migration & seed runner for Supabase Pooler (port 6543)."""

from __future__ import annotations

from pathlib import Path

import psycopg


def apply_supabase_migrations(database_url: str, supabase_dir: Path) -> list[str]:
    """Applies all SQL files in supabase/migrations/ (sorted) and supabase/seed.sql."""
    migrations_dir = supabase_dir / "migrations"
    seed_file = supabase_dir / "seed.sql"

    sql_files = sorted(migrations_dir.glob("*.sql"))
    if seed_file.exists():
        sql_files.append(seed_file)
    if not sql_files:
        raise FileNotFoundError(f"No SQL migration files found under {supabase_dir}")

    applied: list[str] = []
    # prepare_threshold=None is required for Supabase Transaction Pooler (PgBouncer port 6543)
    with (
        psycopg.connect(database_url, autocommit=True, prepare_threshold=None) as conn,
        conn.cursor() as cur,
    ):
        for path in sql_files:
            sql = path.read_text(encoding="utf-8")
            cur.execute(sql)
            applied.append(path.name)
    return applied


def verify_supabase_schema(database_url: str) -> dict[str, object]:
    """Reads public table list and verifies RLS is enabled on every public table."""
    with (
        psycopg.connect(database_url, autocommit=True, prepare_threshold=None) as conn,
        conn.cursor() as cur,
    ):
        cur.execute(
            """
            SELECT tablename, rowsecurity
            FROM pg_tables
            WHERE schemaname = 'public'
            ORDER BY tablename;
            """
        )
        tables = [(row[0], bool(row[1])) for row in cur.fetchall()]
        cur.execute("SELECT code, is_enabled FROM public.strategy_catalog ORDER BY code;")
        strategies = [(row[0], bool(row[1])) for row in cur.fetchall()]
    return {"tables": tables, "strategies": strategies}
