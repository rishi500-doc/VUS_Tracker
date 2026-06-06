"""
ACMG Senior Geneticist Refactor — Database Migration
=====================================================

Adds columns for senior-level reasoning:
  - gene_disease_validity
  - denovo_status
  - PM1 hotspot/domain flags
  - PS3/BS3 assay metadata
  - PM4 length change flags

Usage:
    python database/migrate_senior.py
"""

import sys
import os
import logging
import psycopg2
from dotenv import load_dotenv

load_dotenv()

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)-8s  %(message)s")
logger = logging.getLogger(__name__)

DB_CONFIG = {
    "host":     os.getenv("DB_HOST",     "localhost"),
    "port":     int(os.getenv("DB_PORT", "5432")),
    "dbname":   os.getenv("DB_NAME",     "vus_tracker"),
    "user":     os.getenv("DB_USERNAME", "postgres"),
    "password": os.getenv("DB_PASSWORD", "rishi"),
}

MIGRATION_ID = "acmg_senior_refactor_v1"

COLUMNS = [
    ("gene_disease_validity", "VARCHAR(50)", "NULL"),
    ("denovo_status", "VARCHAR(20)", "DEFAULT 'unknown'"),
    ("in_hotspot", "BOOLEAN", "DEFAULT FALSE"),
    ("in_critical_domain", "BOOLEAN", "DEFAULT FALSE"),
    ("domain_pathogenic_clustering", "BOOLEAN", "DEFAULT FALSE"),
    ("assay_type", "VARCHAR(50)", "NULL"),
    ("assay_replication", "VARCHAR(50)", "NULL"),
    ("is_inframe_indel", "BOOLEAN", "DEFAULT FALSE"),
    ("is_stoploss", "BOOLEAN", "DEFAULT FALSE"),
    ("constrained_region_affected", "BOOLEAN", "DEFAULT FALSE"),
    ("region_critical", "BOOLEAN", "DEFAULT FALSE"),
]

def run():
    logger.info("Senior Geneticist Migration Starting...")
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        cur = conn.cursor()

        # Audit table from previous migration
        cur.execute("SELECT 1 FROM migrations_log WHERE migration_id = %s", (MIGRATION_ID,))
        if cur.fetchone():
            logger.info(f"Migration '{MIGRATION_ID}' already applied.")
            return

        # Drop old is_denovo column if it exists (optional but cleaner)
        # cur.execute("ALTER TABLE acmg_evidence DROP COLUMN IF EXISTS is_denovo")

        for col, col_type, default in COLUMNS:
            cur.execute(f"ALTER TABLE acmg_evidence ADD COLUMN IF NOT EXISTS {col} {col_type} {default}")
            logger.info(f"  Added/Checked {col}")

        cur.execute("INSERT INTO migrations_log (migration_id, description, applied_by) VALUES (%s, %s, %s)",
                    (MIGRATION_ID, "Senior Geneticist reasoning fields", "system"))
        
        conn.commit()
        logger.info("✅ Senior Migration Complete.")
    except Exception as e:
        logger.error(f"❌ Migration FAILED: {e}")
        if 'conn' in locals(): conn.rollback()
    finally:
        if 'cur' in locals(): cur.close()
        if 'conn' in locals(): conn.close()

if __name__ == "__main__":
    run()
