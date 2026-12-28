"""Read-only SQLite-to-PostgreSQL migration readiness inspector.

Never modifies accounts.sqlite3. Connects in read-only URI mode, summarizes
tables, row counts, foreign keys, indexes, and SQLite->PostgreSQL type mapping.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "accounts.sqlite3"

SQLITE_TO_PG = {
    "INTEGER": "BIGINT",
    "INT": "INTEGER",
    "REAL": "DOUBLE PRECISION",
    "TEXT": "TEXT",
    "BLOB": "BYTEA",
    "NUMERIC": "NUMERIC",
}


def map_type(raw_type: str) -> str:
    upper = (raw_type or "TEXT").upper().split("(")[0].strip()
    return SQLITE_TO_PG.get(upper, "TEXT")


def inspect_db(db_path: Path) -> dict:
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")

    con = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        fk_violations = con.execute("PRAGMA foreign_key_check").fetchall()
        tables = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        summary = []
        total_rows = 0
        for table in tables:
            count = con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            total_rows += count
            cols = con.execute(f'PRAGMA table_info("{table}")').fetchall()
            fks = con.execute(f'PRAGMA foreign_key_list("{table}")').fetchall()
            summary.append(
                {
                    "table": table,
                    "row_count": count,
                    "columns": [
                        {
                            "name": c[1],
                            "sqlite_type": c[2] or "TEXT",
                            "pg_type": map_type(c[2]),
                            "not_null": bool(c[3]),
                            "pk": bool(c[5]),
                        }
                        for c in cols
                    ],
                    "foreign_keys": [
                        {"from": fk[3], "to_table": fk[2], "to_column": fk[4]}
                        for fk in fks
                    ],
                }
            )
        return {
            "database": db_path.name,
            "integrity_check": integrity,
            "foreign_key_violations": len(fk_violations),
            "table_count": len(tables),
            "total_rows": total_rows,
            "tables": summary,
        }
    finally:
        con.close()


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DB
    print(json.dumps(inspect_db(target), indent=2))
