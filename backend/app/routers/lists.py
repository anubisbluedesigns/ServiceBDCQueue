from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from pydantic import BaseModel
from typing import Optional
import pandas as pd
import io
from ..core.db import get_cursor
from ..core.auth import require_agent, require_lead

router = APIRouter(prefix="/lists", tags=["lists"])


# ── Models ─────────────────────────────────────────────────────────────────

class ListTypeUpdate(BaseModel):
    list_name: Optional[str]
    priority_order: Optional[int]
    min_days_between_calls: Optional[int]
    is_active: Optional[bool]


class ListTypePriorityItem(BaseModel):
    list_type_id: int
    priority_order: int


# ── Browse lists ───────────────────────────────────────────────────────────

@router.get("/")
def get_lists(agent: dict = Depends(require_agent)):
    """All active list types for this store with record counts."""
    store_id = agent["store_id"]
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT
                ltc.list_type_id,
                ltc.list_code,
                ltc.list_name,
                ltc.priority_order,
                ltc.min_days_between_calls,
                ltc.is_active,
                COUNT(DISTINCT rlm.record_id)   AS total_records,
                COUNT(DISTINCT CASE
                    WHEN r.is_suppressed = FALSE
                     AND r.is_dnc = FALSE
                    THEN r.record_id END)        AS available_records,
                MAX(lu.uploaded_at)::VARCHAR     AS last_uploaded
            FROM list_type_config ltc
            LEFT JOIN record_list_membership rlm
                      ON ltc.list_type_id = rlm.list_type_id AND rlm.is_active = TRUE
            LEFT JOIN records r ON rlm.record_id = r.record_id
            LEFT JOIN list_uploads lu ON ltc.list_type_id = lu.list_type_id
            WHERE ltc.store_id = %s
            GROUP BY 1, 2, 3, 4, 5, 6
            ORDER BY ltc.priority_order
            """,
            (store_id,),
        )
        return cur.fetchall()


@router.get("/{list_type_id}/records")
def get_list_records(
    list_type_id: int,
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    agent: dict = Depends(require_agent),
):
    """Paginated records for a specific list with last contact info."""
    store_id = agent["store_id"]
    offset   = (page - 1) * page_size
    search_filter = ""
    search_params = ()
    if search:
        search_filter = """
            AND (r.vin ILIKE %s
              OR r.customer_first ILIKE %s
              OR r.customer_last  ILIKE %s
              OR r.phone_primary  ILIKE %s)
        """
        s = f"%{search}%"
        search_params = (s, s, s, s)

    with get_cursor() as cur:
        cur.execute(
            f"""
            WITH last_contact AS (
                SELECT record_id,
                       MAX(logged_at)   AS last_called,
                       MAX(CASE WHEN ROW_NUMBER() OVER (
                               PARTITION BY record_id ORDER BY logged_at DESC
                           ) = 1 THEN disposition END) AS last_disposition
                FROM contact_log
                GROUP BY record_id
            )
            SELECT
                r.record_id, r.vin, r.customer_first, r.customer_last,
                r.phone_primary, r.phone_cell, r.vehicle_year,
                r.vehicle_make, r.vehicle_model, r.is_spanish,
                r.is_dnc, r.is_suppressed, r.suppression_reason,
                lc.last_called::VARCHAR   AS last_contacted_at,
                lc.last_disposition,
                rlm.list_specific_data
            FROM records r
            JOIN record_list_membership rlm
                 ON r.record_id = rlm.record_id AND rlm.is_active = TRUE
            LEFT JOIN last_contact lc ON r.record_id = lc.record_id
            WHERE r.store_id        = %s
              AND rlm.list_type_id  = %s
              {search_filter}
            ORDER BY lc.last_called ASC NULLS FIRST
            LIMIT %s OFFSET %s
            """,
            (store_id, list_type_id) + search_params + (page_size, offset),
        )
        records = cur.fetchall()

        # Total count for pagination
        cur.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM records r
            JOIN record_list_membership rlm
                 ON r.record_id = rlm.record_id AND rlm.is_active = TRUE
            WHERE r.store_id       = %s
              AND rlm.list_type_id = %s
              {search_filter}
            """,
            (store_id, list_type_id) + search_params,
        )
        total = cur.fetchone()["TOTAL"]

    return {"records": records, "total": total, "page": page, "page_size": page_size}


# ── List config management (lead/manager only) ─────────────────────────────

@router.patch("/{list_type_id}/config")
def update_list_config(
    list_type_id: int,
    body: ListTypeUpdate,
    agent: dict = Depends(require_lead),
):
    """Update list name, priority, call interval, or active status."""
    store_id = agent["store_id"]
    updates  = {k: v for k, v in body.dict().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")

    set_clause = ", ".join(f"{k} = %s" for k in updates)
    with get_cursor() as cur:
        cur.execute(
            f"""
            UPDATE list_type_config
            SET    {set_clause},
                   updated_by = %s,
                   updated_at = CURRENT_TIMESTAMP
            WHERE  list_type_id = %s AND store_id = %s
            """,
            (*updates.values(), int(agent["sub"]), list_type_id, store_id),
        )
    return {"message": "List config updated"}


@router.post("/priority")
def update_priority_order(
    items: list[ListTypePriorityItem],
    agent: dict = Depends(require_lead),
):
    """Bulk update priority order (from drag-and-drop in UI)."""
    store_id = agent["store_id"]
    with get_cursor() as cur:
        for item in items:
            cur.execute(
                """
                UPDATE list_type_config
                SET    priority_order = %s,
                       updated_by    = %s,
                       updated_at    = CURRENT_TIMESTAMP
                WHERE  list_type_id = %s AND store_id = %s
                """,
                (item.priority_order, int(agent["sub"]), item.list_type_id, store_id),
            )
    return {"message": f"Updated priority for {len(items)} lists"}


@router.post("/new")
def create_list_type(
    list_name: str = Form(...),
    list_code: str = Form(...),
    priority_order: int = Form(...),
    min_days_between_calls: int = Form(7),
    agent: dict = Depends(require_lead),
):
    """Create a new list type (triggered when uploading an unrecognized CSV)."""
    store_id = agent["store_id"]
    with get_cursor() as cur:
        cur.execute(
            """
            INSERT INTO list_type_config
                (store_id, list_name, list_code, priority_order,
                 min_days_between_calls, updated_by)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (store_id, list_name, list_code.upper(), priority_order,
             min_days_between_calls, int(agent["sub"])),
        )
        cur.execute(
            "SELECT MAX(list_type_id) AS id FROM list_type_config WHERE store_id = %s",
            (store_id,),
        )
        new_id = cur.fetchone()["ID"]
    return {"message": "List type created", "list_type_id": new_id}


# ── CSV Upload ─────────────────────────────────────────────────────────────

STANDARD_FIELD_MAP = {
    "vin":            ["vin", "vehicle vin", "vin number"],
    "customer_first": ["first name", "firstname", "first", "customer first"],
    "customer_last":  ["last name", "lastname", "last", "customer last"],
    "phone_primary":  ["phone", "phone number", "primary phone", "customer phone"],
    "phone_cell":     ["cell", "cell phone", "mobile"],
    "email":          ["email", "email address", "customer email"],
    "vehicle_year":   ["year", "model year", "vehicle year"],
    "vehicle_make":   ["make", "vehicle make"],
    "vehicle_model":  ["model", "vehicle model"],
    "vehicle_mileage":["mileage", "miles", "odometer"],
}


def _detect_delimiter(content: bytes) -> str:
    """Sniff delimiter from first non-empty line."""
    import csv
    text = content.decode("utf-8", errors="replace")
    for line in text.splitlines():
        if line.strip():
            try:
                dialect = csv.Sniffer().sniff(line, delimiters=",\t|;")
                return dialect.delimiter
            except Exception:
                pass
    return ","


def _find_header_row(content: bytes, max_scan: int = 10) -> tuple[int, str]:
    """
    Returns (skiprows, delimiter).
    Scans raw rows to find the first row where most cells are
    short non-numeric strings — i.e. column headers, not a title.
    """
    import csv
    delimiter = _detect_delimiter(content)
    text = content.decode("utf-8", errors="replace")
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    for i, row in enumerate(reader):
        if i >= max_scan:
            break
        if not row:
            continue
        non_empty = [c.strip() for c in row if c.strip()]
        if len(non_empty) < 2:
            continue
        short_strings = [
            c for c in non_empty
            if len(c) <= 40 and not c.lstrip("-").replace(".", "").replace(" ", "").isdigit()
        ]
        if len(short_strings) >= max(2, len(non_empty) * 0.6):
            return i, delimiter
    return 0, delimiter


def _map_columns(df_columns: list[str]) -> dict:
    """Auto-map CSV columns to standard fields by normalized name matching."""
    mapping = {}
    normalized = {col.strip().lower(): col for col in df_columns}
    for standard_field, aliases in STANDARD_FIELD_MAP.items():
        for alias in aliases:
            if alias in normalized:
                mapping[standard_field] = normalized[alias]
                break
    return mapping


def _fingerprint(columns: list[str]) -> str:
    return "|".join(sorted(c.strip().lower() for c in columns))


@router.post("/upload/debug")
async def upload_debug(file: UploadFile = File(...)):
    """Temporary debug endpoint — remove after testing."""
    content = await file.read()
    delimiter = _detect_delimiter(content)
    skip, delim = _find_header_row(content)
    import csv
    text = content.decode("utf-8", errors="replace")
    raw_rows = []
    for i, row in enumerate(csv.reader(io.StringIO(text), delimiter=delim)):
        raw_rows.append({"row": i, "cells": row})
        if i >= 5:
            break
    df = pd.read_csv(io.BytesIO(content), skiprows=skip, nrows=3, sep=delim)
    return {
        "detected_delimiter": repr(delimiter),
        "skip_rows": skip,
        "columns_after_skip": list(df.columns),
        "raw_rows": raw_rows,
    }


@router.post("/upload/preview")
async def upload_preview(
    file: UploadFile = File(...),
    agent: dict = Depends(require_lead),
):
    """
    Step 1 of upload: read CSV headers, attempt auto-mapping,
    return preview so lead can confirm or adjust column mapping.
    """
    content = await file.read()
    skip, delim = _find_header_row(content)
    df = pd.read_csv(io.BytesIO(content), skiprows=skip, nrows=5, sep=delim)
    columns  = list(df.columns)
    mapping  = _map_columns(columns)
    fingerprint = _fingerprint(columns)
    print(f"DEBUG preview: skip={skip} delim={repr(delim)} columns={columns} mapping={mapping}")

    # Check if this fingerprint matches a known list type
    store_id = agent["store_id"]
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT list_type_id, list_name, list_code
            FROM   list_type_config
            WHERE  store_id            = %s
              AND  header_fingerprint  = %s
              AND  is_active           = TRUE
            LIMIT 1
            """,
            (store_id, fingerprint),
        )
        matched = cur.fetchone()

    return {
        "filename":         file.filename,
        "columns":          columns,
        "auto_mapping":     mapping,
        "fingerprint":      fingerprint,
        "matched_list":     matched,
        "preview_rows":     df.fillna("").to_dict(orient="records"),
        "unmapped_columns": [c for c in columns if c not in mapping.values()],
    }


@router.post("/upload/confirm")
async def upload_confirm(
    file: UploadFile        = File(...),
    list_type_id: int       = Form(...),
    column_mapping: str     = Form(...),   # JSON string of {standard_field: csv_column}
    agent: dict             = Depends(require_lead),
):
    """
    Step 2 of upload: process full CSV, upsert records, create memberships.
    column_mapping is a JSON string sent from the frontend after lead confirms.
    """
    import json
    store_id = agent["store_id"]
    agent_id = int(agent["sub"])
    mapping  = json.loads(column_mapping)

    content = await file.read()
    skip, delim = _find_header_row(content)
    df      = pd.read_csv(io.BytesIO(content), skiprows=skip, sep=delim)
    df      = df.where(pd.notna(df), None)
    total   = len(df)

    with get_cursor() as cur:
        # Save upload record
        cur.execute(
            """
            INSERT INTO list_uploads
                (store_id, list_type_id, uploaded_by, filename, row_count, status)
            VALUES (%s, %s, %s, %s, %s, 'processing')
            """,
            (store_id, list_type_id, agent_id, file.filename, total),
        )
        cur.execute(
            "SELECT MAX(upload_id) AS id FROM list_uploads WHERE store_id = %s",
            (store_id,),
        )
        upload_id = cur.fetchone()["ID"]

        # Update header fingerprint on list config
        fingerprint = _fingerprint(list(df.columns))
        cur.execute(
            """
            UPDATE list_type_config
            SET header_fingerprint = %s
            WHERE list_type_id = %s
            """,
            (fingerprint, list_type_id),
        )

        inserted = 0
        skipped  = 0

        # Helpers defined outside loop to avoid closure issues
        def _get_val(row, col_key):
            csv_col = mapping.get(col_key, "")
            if not csv_col or csv_col not in row:
                return None
            val = row[csv_col]
            try:
                if pd.isna(val):
                    return None
            except (TypeError, ValueError):
                pass
            return val if val != "" else None

        def _clean_int_val(row, col_key):
            val = _get_val(row, col_key)
            if val is None:
                return None
            try:
                return int(str(val).replace(",", "").replace(" ", "").split(".")[0])
            except (ValueError, AttributeError):
                return None

        def _safe_val(val):
            try:
                if pd.isna(val):
                    return None
            except (TypeError, ValueError):
                pass
            if isinstance(val, float) and (val != val):  # NaN check
                return None
            return val if val != "" else None

        mapped_csv_cols = set(v for v in mapping.values() if v)

        for _, row in df.iterrows():
            vin_col = mapping.get("vin", "")
            vin = str(row.get(vin_col, "") or "").strip().upper()
            if not vin or len(vin) != 17:
                skipped += 1
                continue

            # Build standard fields
            fields = {
                "customer_first":  _get_val(row, "customer_first"),
                "customer_last":   _get_val(row, "customer_last"),
                "phone_primary":   _get_val(row, "phone_primary"),
                "phone_cell":      _get_val(row, "phone_cell"),
                "email":           _get_val(row, "email"),
                "vehicle_year":    _clean_int_val(row, "vehicle_year"),
                "vehicle_make":    _get_val(row, "vehicle_make"),
                "vehicle_model":   _get_val(row, "vehicle_model"),
                "vehicle_mileage": _clean_int_val(row, "vehicle_mileage"),
            }

            # Extra fields — all columns not in standard mapping, serializable values only
            extra = {
                str(col): _safe_val(val)
                for col, val in row.items()
                if col not in mapped_csv_cols
            }

            # Check DNC before inserting
            cur.execute(
                "SELECT dnc_id FROM dnc WHERE vin = %s AND store_id = %s AND is_active = TRUE",
                (vin, store_id),
            )
            is_dnc = cur.fetchone() is not None

            # Upsert master record
            cur.execute(
                """
                MERGE INTO records AS tgt
                USING (
                    SELECT %s AS vin, %s AS store_id, PARSE_JSON(%s) AS extra_fields
                ) AS src
                ON tgt.vin = src.vin AND tgt.store_id = src.store_id
                WHEN MATCHED THEN UPDATE SET
                    customer_first   = COALESCE(%s, tgt.customer_first),
                    customer_last    = COALESCE(%s, tgt.customer_last),
                    phone_primary    = COALESCE(%s, tgt.phone_primary),
                    phone_cell       = COALESCE(%s, tgt.phone_cell),
                    email            = COALESCE(%s, tgt.email),
                    vehicle_year     = COALESCE(%s, tgt.vehicle_year),
                    vehicle_make     = COALESCE(%s, tgt.vehicle_make),
                    vehicle_model    = COALESCE(%s, tgt.vehicle_model),
                    vehicle_mileage  = COALESCE(%s, tgt.vehicle_mileage),
                    is_dnc           = %s,
                    last_updated_at  = CURRENT_TIMESTAMP
                WHEN NOT MATCHED THEN INSERT (
                    store_id, vin, customer_first, customer_last,
                    phone_primary, phone_cell, email,
                    vehicle_year, vehicle_make, vehicle_model,
                    vehicle_mileage, is_dnc, extra_fields
                ) VALUES (
                    src.store_id, src.vin, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    src.extra_fields
                )
                """,
                (
                    # USING clause: vin, store_id, extra_fields
                    vin, store_id, json.dumps(extra),
                    # UPDATE values
                    fields["customer_first"], fields["customer_last"],
                    fields["phone_primary"],  fields["phone_cell"],
                    fields["email"],          fields["vehicle_year"],
                    fields["vehicle_make"],   fields["vehicle_model"],
                    fields["vehicle_mileage"], is_dnc,
                    # INSERT values (store_id, vin, extra_fields come from src)
                    fields["customer_first"], fields["customer_last"],
                    fields["phone_primary"],  fields["phone_cell"],
                    fields["email"],          fields["vehicle_year"],
                    fields["vehicle_make"],   fields["vehicle_model"],
                    fields["vehicle_mileage"], is_dnc,
                ),
            )

            # Get record_id
            cur.execute(
                "SELECT record_id FROM records WHERE vin = %s AND store_id = %s",
                (vin, store_id),
            )
            record_id = cur.fetchone()["RECORD_ID"]

            # Upsert list membership
            cur.execute(
                """
                MERGE INTO record_list_membership AS tgt
                USING (SELECT %s AS record_id, %s AS list_type_id, %s AS upload_id) AS src
                ON tgt.record_id = src.record_id AND tgt.list_type_id = src.list_type_id
                WHEN MATCHED THEN UPDATE SET
                    upload_id  = src.upload_id,
                    is_active  = TRUE,
                    added_at   = CURRENT_TIMESTAMP
                WHEN NOT MATCHED THEN INSERT
                    (record_id, upload_id, list_type_id, is_active)
                VALUES (src.record_id, src.upload_id, src.list_type_id, TRUE)
                """,
                (record_id, list_type_id, upload_id),
            )
            inserted += 1

        # Mark upload complete
        cur.execute(
            "UPDATE list_uploads SET status = 'complete' WHERE upload_id = %s",
            (upload_id,),
        )

    return {
        "message":   "Upload complete",
        "upload_id": upload_id,
        "inserted":  inserted,
        "skipped":   skipped,
        "total":     total,
    }
