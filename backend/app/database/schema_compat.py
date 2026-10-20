"""Idempotent SQLite patches for existing databases.

`create_all` does not ALTER existing tables. This helper:
- adds visit-intake columns
- creates `audit_log` if missing
- makes `documents.file_data` nullable so new writes can omit blob bytes

Uses portable types (VARCHAR / CHAR(36)). Never logs PHI.
"""

from __future__ import annotations

import logging
from collections import defaultdict

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

logger = logging.getLogger(__name__)


def ensure_schema_compat(connection: Connection) -> None:
    _ensure_visit_intake_columns(connection)
    _ensure_visit_status_column(connection)
    _ensure_medication_prescription_columns(connection)
    _ensure_document_hospital_column(connection)
    _ensure_user_hospital_column(connection)
    _ensure_doctor_user_column(connection)
    _ensure_audit_log_table(connection)
    _ensure_document_file_data_nullable(connection)
    _ensure_audit_log_patient_id_unconstrained(connection)




def _ensure_visit_status_column(connection: Connection) -> None:
    inspector = inspect(connection)
    if "visits" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("visits")}
    if "status" not in existing:
        connection.execute(text("ALTER TABLE visits ADD COLUMN status VARCHAR(30) NOT NULL DEFAULT 'scheduled'"))
        logger.info("Added column visits.status")


def _ensure_medication_prescription_columns(connection: Connection) -> None:
    """Add structured prescription fields to existing installations safely."""
    inspector = inspect(connection)
    if "medications" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("medications")}
    wanted = {
        "timing": "VARCHAR(100)",
        "route": "VARCHAR(50)",
        "instructions": "TEXT",
        "quantity": "INTEGER",
        "refills": "INTEGER NOT NULL DEFAULT 0",
    }
    for name, ddl in wanted.items():
        if name not in existing:
            connection.execute(text(f"ALTER TABLE medications ADD COLUMN {name} {ddl}"))
            logger.info("Added column medications.%s", name)


def _ensure_document_hospital_column(connection: Connection) -> None:
    inspector = inspect(connection)
    if "documents" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("documents")}
    if "hospital_id" not in existing:
        connection.execute(text("ALTER TABLE documents ADD COLUMN hospital_id CHAR(36)"))
        logger.info("Added column documents.hospital_id")

def _ensure_user_hospital_column(connection: Connection) -> None:
    inspector = inspect(connection)
    if "users" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("users")}
    if "hospital_id" not in existing:
        connection.execute(text("ALTER TABLE users ADD COLUMN hospital_id CHAR(36)"))
        logger.info("Added column users.hospital_id")


def _ensure_doctor_user_column(connection: Connection) -> None:
    inspector = inspect(connection)
    if "doctors" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("doctors")}
    if "user_id" not in existing:
        connection.execute(text("ALTER TABLE doctors ADD COLUMN user_id CHAR(36)"))
        logger.info("Added column doctors.user_id")
    connection.execute(
        text("CREATE UNIQUE INDEX IF NOT EXISTS uq_doctors_user_id ON doctors (user_id)")
    )

def ensure_visit_intake_columns(connection: Connection) -> None:
    """Backward-compatible alias used by init_db and existing tests."""
    ensure_schema_compat(connection)


def _ensure_visit_intake_columns(connection: Connection) -> None:
    inspector = inspect(connection)
    guid_sql = "CHAR(36)"
    wanted: dict[str, list[tuple[str, str]]] = {
        "visits": [("intake_modality", "VARCHAR(20) DEFAULT 'manual'")],
        "medications": [("visit_id", guid_sql)],
        "lab_results": [("visit_id", guid_sql)],
        "allergies": [("visit_id", guid_sql)],
    }
    tables = set(inspector.get_table_names())
    for table, columns in wanted.items():
        if table not in tables:
            continue
        existing = {col["name"] for col in inspector.get_columns(table)}
        for name, ddl in columns:
            if name in existing:
                continue
            connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
            logger.info("Added column %s.%s", table, name)


def _ensure_audit_log_table(connection: Connection) -> None:
    from app.models.medical import AuditLog

    AuditLog.__table__.create(bind=connection, checkfirst=True)


def _ensure_document_file_data_nullable(connection: Connection) -> None:
    inspector = inspect(connection)
    if "documents" not in inspector.get_table_names():
        return
    columns = {col["name"]: col for col in inspector.get_columns("documents")}
    file_data = columns.get("file_data")
    if file_data is None or file_data.get("nullable", False):
        return
    if connection.dialect.name != "sqlite":
        return
    _sqlite_make_column_nullable(connection, "documents", "file_data")
    logger.info("Made documents.file_data nullable")


def _sqlite_make_column_nullable(
    connection: Connection, table: str, column: str
) -> None:
    info = connection.execute(text(f"PRAGMA table_info({table})")).fetchall()
    if not info:
        return
    index_sql = [
        row[0]
        for row in connection.execute(
            text(
                "SELECT sql FROM sqlite_master "
                "WHERE type = 'index' AND tbl_name = :t AND sql IS NOT NULL"
            ),
            {"t": table},
        ).fetchall()
        if row[0]
    ]
    fk_rows = connection.execute(text(f"PRAGMA foreign_key_list({table})")).fetchall()
    pk_cols = [row[1] for row in info if row[5]]
    single_pk = len(pk_cols) == 1
    col_sql: list[str] = []
    names: list[str] = []
    for _cid, name, coltype, notnull, default, pk in info:
        names.append(name)
        parts = [f'"{name}"', coltype or "BLOB"]
        if notnull and name != column:
            parts.append("NOT NULL")
        if default is not None:
            parts.append(f"DEFAULT {default}")
        if pk and single_pk:
            parts.append("PRIMARY KEY")
        col_sql.append(" ".join(parts))
    if not single_pk and pk_cols:
        pk_list = ", ".join(f'"{name}"' for name in pk_cols)
        col_sql.append(f"PRIMARY KEY ({pk_list})")
    grouped: dict[int, list] = defaultdict(list)
    for row in fk_rows:
        grouped[row[0]].append(row)
    for parts in grouped.values():
        src = ", ".join(f'"{p[3]}"' for p in parts)
        tgt = ", ".join(f'"{p[4]}"' for p in parts)
        ref_table = parts[0][2]
        clause = f'FOREIGN KEY ({src}) REFERENCES "{ref_table}" ({tgt})'
        on_delete = parts[0][6]
        on_update = parts[0][5]
        if on_delete and str(on_delete).upper() not in {"", "NO ACTION"}:
            clause += f" ON DELETE {on_delete}"
        if on_update and str(on_update).upper() not in {"", "NO ACTION"}:
            clause += f" ON UPDATE {on_update}"
        col_sql.append(clause)

    tmp = f"{table}__compat_new"
    connection.execute(text("PRAGMA foreign_keys=OFF"))
    try:
        connection.execute(text(f'CREATE TABLE "{tmp}" ({", ".join(col_sql)})'))
        quoted = ", ".join(f'"{name}"' for name in names)
        connection.execute(
            text(f'INSERT INTO "{tmp}" ({quoted}) SELECT {quoted} FROM "{table}"')
        )
        connection.execute(text(f'DROP TABLE "{table}"'))
        connection.execute(text(f'ALTER TABLE "{tmp}" RENAME TO "{table}"'))
        for sql in index_sql:
            connection.execute(text(sql))
    finally:
        connection.execute(text("PRAGMA foreign_keys=ON"))


def _ensure_audit_log_patient_id_unconstrained(connection: Connection) -> None:
    """Drop patients FK so audit rows survive patient hard-deletes."""
    inspector = inspect(connection)
    if "audit_log" not in inspector.get_table_names():
        return
    if connection.dialect.name != "sqlite":
        return
    fks = connection.execute(text("PRAGMA foreign_key_list(audit_log)")).fetchall()
    if not any(str(row[2]) == "patients" for row in fks):
        return
    connection.execute(text("PRAGMA foreign_keys=OFF"))
    try:
        connection.execute(
            text(
                "CREATE TABLE audit_log__new ("
                "id CHAR(36) NOT NULL PRIMARY KEY, "
                "user_id CHAR(36) NOT NULL, "
                "patient_id CHAR(36) NOT NULL, "
                "action VARCHAR(30) NOT NULL, "
                "resource_type VARCHAR(50) NOT NULL, "
                "resource_id CHAR(36) NOT NULL, "
                "intake_modality VARCHAR(20), "
                "created_at DATETIME NOT NULL, "
                "FOREIGN KEY(user_id) REFERENCES users(id)"
                ")"
            )
        )
        connection.execute(text("INSERT INTO audit_log__new SELECT * FROM audit_log"))
        connection.execute(text("DROP TABLE audit_log"))
        connection.execute(text("ALTER TABLE audit_log__new RENAME TO audit_log"))
        logger.info("Removed audit_log.patient_id foreign key")
    finally:
        connection.execute(text("PRAGMA foreign_keys=ON"))
