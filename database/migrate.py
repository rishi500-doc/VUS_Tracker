"""
ACMG Clinical Safety Refactor — Database Migration
====================================================

Adds the following new columns to the `acmg_evidence` table:

  Column                   | Type      | Purpose
  -------------------------+-----------+-------------------------------------
  computational_source     | VARCHAR   | FIX 1: "real"/"fallback"/NULL
  inheritance              | VARCHAR   | FIX 4: "AD"/"AR"/"X-linked"/"unknown"
  gene_missense_mechanism  | BOOLEAN   | FIX 5: PP2 eligibility flag
  clinvar_classification   | VARCHAR   | BP6: ClinVar text classification
  clinvar_conflict         | BOOLEAN   | BP6: Conflicting submissions flag

This script is IDEMPOTENT — safe to run multiple times.
Each column is added with ADD COLUMN IF NOT EXISTS, so re-running
will simply skip columns that already exist.

Usage:
    python database/migrate.py

Or from the project root:
    venv\\Scripts\\python.exe database\\migrate.py
"""

import sys
import os
import logging
from datetime import datetime

# ── Allow running from project root or database/ ─────────────────────────────
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import psycopg2
from psycopg2 import sql
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# ── Connection settings ───────────────────────────────────────────────────────
DB_CONFIG = {
    "host":     os.getenv("DB_HOST",     "localhost"),
    "port":     int(os.getenv("DB_PORT", "5432")),
    "dbname":   os.getenv("DB_NAME",     "vus_tracker"),
    "user":     os.getenv("DB_USERNAME", "postgres"),
    "password": os.getenv("DB_PASSWORD", "rishi"),
}

# ── Migration definition ──────────────────────────────────────────────────────
MIGRATION_ID  = "acmg_safety_refactor_v1"
MIGRATION_DESC = "Add computational_source, inheritance, gene_missense_mechanism, clinvar_classification, clinvar_conflict to acmg_evidence"

#  Each entry: (column_name, SQL_type_definition, safe_default, description)
NEW_COLUMNS = [
    (
        "computational_source",
        "VARCHAR(10)",
        "NULL",
        "FIX 1 — 'real'/'fallback'/NULL; engine blocks PP3/BP4 when not 'real'"
    ),
    (
        "inheritance",
        "VARCHAR(20)",
        "NULL",
        "FIX 4 — 'AD'/'AR'/'X-linked'/'unknown'; controls PM2 AF threshold"
    ),
    (
        "gene_missense_mechanism",
        "BOOLEAN",
        "DEFAULT FALSE",
        "FIX 5 — TRUE only if gene has curated missense mechanism (PP2 gate)"
    ),
    (
        "clinvar_classification",
        "VARCHAR(100)",
        "NULL",
        "BP6 — ClinVar text classification e.g. 'Benign', 'Pathogenic'"
    ),
    (
        "clinvar_conflict",
        "BOOLEAN",
        "DEFAULT FALSE",
        "BP6 — TRUE if ClinVar has conflicting submissions for this variant"
    ),
]


# ── Helpers ───────────────────────────────────────────────────────────────────

def ensure_migrations_log(cur):
    """Create a migrations_log table if it doesn't exist (audit trail)."""
    cur.execute("""
        CREATE TABLE IF NOT EXISTS migrations_log (
            migration_id   VARCHAR(100) PRIMARY KEY,
            description    TEXT,
            applied_at     TIMESTAMP DEFAULT NOW(),
            applied_by     VARCHAR(100)
        )
    """)
    logger.info("migrations_log table ready.")


def already_applied(cur, migration_id: str) -> bool:
    cur.execute(
        "SELECT 1 FROM migrations_log WHERE migration_id = %s",
        (migration_id,)
    )
    return cur.fetchone() is not None


def column_exists(cur, table: str, column: str) -> bool:
    cur.execute("""
        SELECT 1
        FROM   information_schema.columns
        WHERE  table_name  = %s
          AND  column_name = %s
    """, (table, column))
    return cur.fetchone() is not None


def add_column_if_missing(cur, table: str, col: str, col_type: str, default: str, desc: str):
    if column_exists(cur, table, col):
        logger.info(f"  SKIP  {table}.{col}  (already exists)")
        return False

    ddl = f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {col_type} {default}"
    logger.info(f"  ADD   {table}.{col}  ({col_type} {default})  — {desc}")
    cur.execute(ddl)
    return True


def record_migration(cur, migration_id: str, desc: str):
    cur.execute("""
        INSERT INTO migrations_log (migration_id, description, applied_by)
        VALUES (%s, %s, %s)
        ON CONFLICT (migration_id) DO NOTHING
    """, (migration_id, desc, os.getenv("USERNAME", "system")))


# ── Main migration runner ─────────────────────────────────────────────────────

def run():
    logger.info("=" * 60)
    logger.info("ACMG Clinical Safety Refactor — Database Migration")
    logger.info("=" * 60)
    logger.info(f"Target: {DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['dbname']}")

    try:
        conn = psycopg2.connect(**DB_CONFIG)
    except psycopg2.OperationalError as e:
        logger.error(f"Cannot connect to database: {e}")
        logger.error("Check DB_HOST / DB_PORT / DB_NAME / DB_USERNAME / DB_PASSWORD in your .env")
        sys.exit(1)

    conn.autocommit = False
    cur = conn.cursor()

    try:
        # 1. Ensure audit table exists
        ensure_migrations_log(cur)

        # 2. Guard: already fully applied?
        if already_applied(cur, MIGRATION_ID):
            logger.info(f"\n✅  Migration '{MIGRATION_ID}' was already applied. Nothing to do.")
            conn.rollback()
            return

        # 3. Apply column additions
        logger.info(f"\nApplying migration: {MIGRATION_ID}")
        logger.info(f"Description: {MIGRATION_DESC}\n")

        added = 0
        for col, col_type, default, desc in NEW_COLUMNS:
            did_add = add_column_if_missing(cur, "acmg_evidence", col, col_type, default, desc)
            if did_add:
                added += 1

        # 4. Backfill safe defaults for existing rows
        logger.info("\nBackfilling existing rows with safe defaults...")

        # computational_source: NULL → existing rows have unknown provenance.
        # Engine already treats NULL as "blocked" so no change needed.
        logger.info("  computational_source: leaving NULL for existing rows (treated as blocked)")

        # inheritance: NULL → engine treats as "unknown" → PM2 blocked. Safe.
        logger.info("  inheritance: leaving NULL for existing rows (PM2 blocked when unknown)")

        # gene_missense_mechanism: DEFAULT FALSE already set at column creation.
        logger.info("  gene_missense_mechanism: already defaulted to FALSE")

        # clinvar_conflict: DEFAULT FALSE already set.
        logger.info("  clinvar_conflict: already defaulted to FALSE")

        # 5. Record migration
        record_migration(cur, MIGRATION_ID, MIGRATION_DESC)

        conn.commit()
        logger.info(f"\n✅  Migration complete. {added} column(s) added.")
        logger.info(f"    Recorded in migrations_log as '{MIGRATION_ID}'.")

    except Exception as e:
        conn.rollback()
        logger.error(f"\n❌  Migration FAILED and was ROLLED BACK: {e}")
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    run()
