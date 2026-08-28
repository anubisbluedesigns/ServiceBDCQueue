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


class NewListTypeRequest(BaseModel):
    list_name: str
    list_code: str
    priority_order: int = 99
    min_days_between_calls: int = 0
    is_append_only: bool = False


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
                ltc.is_append_only,
                COUNT(DISTINCT rlm.record_id)   AS total_records,
                COUNT(DISTINCT CASE
                    WHEN r.is_suppressed = FALSE
                     AND r.is_dnc = FALSE
                    THEN r.record_id END)        AS available_records,
                MAX(lu.uploaded_at)::TEXT        AS last_uploaded
            FROM list_type_config ltc
            LEFT JOIN record_list_membership rlm
                      ON ltc.list_type_id = rlm.list_type_id AND rlm.is_active = TRUE
            LEFT JOIN records r ON rlm.record_id = r.record_id
            LEFT JOIN list_uploads lu ON ltc.list_type_id = lu.list_type_id
            WHERE ltc.store_id = %s
            GROUP BY 1, 2, 3, 4, 5, 6, 7
            ORDER BY ltc.priority_order
            """,
            (store_id,),
        )
        return cur.fetchall()


@router.post("/create-list-type")
def create_list_type(body: NewListTypeRequest, agent: dict = Depends(require_lead)):
    """Create a new list type for this store. Requires lead/manager role."""
    store_id = agent["store_id"]
    list_code = body.list_code.upper().replace(" ", "_")
    with get_cursor() as cur:
        cur.execute(
            """
            INSERT INTO list_type_config
                (store_id, list_name, list_code, priority_order,
                 min_days_between_calls, is_active, is_append_only)
            VALUES (%s, %s, %s, %s, %s, TRUE, %s)
            RETURNING list_type_id
            """,
            (store_id, body.list_name, list_code,
             body.priority_order, body.min_days_between_calls, body.is_append_only),
        )
        new_id = cur.fetchone()["list_type_id"]
    return {"list_type_id": new_id, "list_name": body.list_name, "list_code": list_code}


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
                lc.last_called::TEXT   AS last_contacted_at,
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
        total = cur.fetchone()["total"]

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
def create_list_type_form(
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
        new_id = cur.fetchone()["id"]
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


def _detect_delimiter(content: bytes, skip_rows: int = 0) -> str:
    """Sniff delimiter from the first non-empty line at or after skip_rows."""
    import csv
    text = content.decode("utf-8", errors="replace")
    for i, line in enumerate(text.splitlines()):
        if i < skip_rows:
            continue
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
    header_row: int = Form(1),
    agent: dict = Depends(require_lead),
):
    """
    Step 1 of upload: read CSV headers, attempt auto-mapping,
    return preview so lead can confirm or adjust column mapping.
    """
    content = await file.read()
    auto_skip, _ = _find_header_row(content)
    skip = max(header_row - 1, auto_skip)
    delim = _detect_delimiter(content, skip_rows=skip)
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
    replace_mode: str       = Form("false"),  # "true" deactivates records not in this file
    header_row: int         = Form(1),
    agent: dict             = Depends(require_lead),
):
    """
    Step 2 of upload: process full CSV, upsert records, create memberships.
    """
    import json
    store_id = agent["store_id"]
    agent_id = int(agent["sub"])
    mapping  = json.loads(column_mapping)

    content = await file.read()
    auto_skip, _ = _find_header_row(content)
    skip    = max(header_row - 1, auto_skip)
    delim   = _detect_delimiter(content, skip_rows=skip)
    df      = pd.read_csv(io.BytesIO(content), skiprows=skip, sep=delim)
    df      = df.where(pd.notna(df), None)
    total   = len(df)

    is_replace = replace_mode.lower() == "true"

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
        upload_id = cur.fetchone()["id"]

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

        # ── Build rows in Python, then bulk-load via temp table ──────────────
        def _safe(val):
            try:
                if pd.isna(val):
                    return None
            except (TypeError, ValueError):
                pass
            return None if val == "" else val

        def _clean_int(val):
            if val is None:
                return None
            try:
                return int(str(val).replace(",", "").replace(" ", "").split(".")[0])
            except (ValueError, AttributeError):
                return None

        def _clean_phone(val):
            if val is None:
                return None
            # Strip float suffix pandas adds when column is read as numeric
            s = str(val).split(".")[0].strip()
            digits = "".join(c for c in s if c.isdigit())
            return digits if digits else None

        vin_col     = mapping.get("vin", "")
        mapped_cols = set(v for v in mapping.values() if v)

        col_lower = {c.lower().strip(): c for c in df.columns}

        def _find_col(*aliases):
            for a in aliases:
                if a in col_lower:
                    return col_lower[a]
            return None

        recall_cols = {
            "campaign_code":  _find_col(
                "campaign code", "campaign", "campaign #", "campaign number",
                "campaign no", "campaign no.", "recall campaign", "open campaign",
                "campaigncode", "campaignnumber",
            ),
            "procedure_code": _find_col(
                "procedure code", "procedure", "procedure #", "procedure number",
                "proc code", "proc", "procedurecode",
            ),
            "recall_type":    _find_col(
                "recall type", "type", "recall_type",
            ),
            "recall_status":  _find_col(
                "recall status", "status", "recall_status",
            ),
            "description":    _find_col(
                "recall description", "description", "recall desc", "campaign description",
                "campaign desc", "recall name", "remedy description",
            ),
        }
        is_recall_list = any(v for v in recall_cols.values())

        rows = []
        recall_rows = {}        # keyed by (campaign_code, procedure_code) → reference data
        vin_campaigns = {}      # keyed by vin → list of campaign_code strings
        skipped = 0

        recall_csv_cols = {v for v in recall_cols.values() if v}

        for _, row in df.iterrows():
            vin = str(row.get(vin_col, "") or "").strip().upper()
            if not vin or len(vin) != 17:
                skipped += 1
                continue

            def gv(key):
                col = mapping.get(key, "")
                return _safe(row.get(col)) if col else None

            if is_recall_list:
                campaign = _safe(row.get(recall_cols["campaign_code"])) if recall_cols["campaign_code"] else None
                if campaign:
                    campaign = str(campaign).strip().upper()
                    proc     = _safe(row.get(recall_cols["procedure_code"])) if recall_cols["procedure_code"] else None
                    key      = (campaign, str(proc or ""))
                    if key not in recall_rows:
                        recall_rows[key] = (
                            store_id,
                            campaign,
                            str(proc).strip() if proc else None,
                            _safe(row.get(recall_cols["recall_type"]))    if recall_cols["recall_type"]   else None,
                            _safe(row.get(recall_cols["recall_status"]))  if recall_cols["recall_status"] else None,
                            _safe(row.get(recall_cols["description"]))    if recall_cols["description"]   else None,
                        )
                    if vin not in vin_campaigns:
                        vin_campaigns[vin] = []
                    if campaign not in vin_campaigns[vin]:
                        vin_campaigns[vin].append(campaign)

            extra = {
                str(c): _safe(v) for c, v in row.items()
                if c not in mapped_cols and c not in recall_csv_cols
            }
            if mapping.get("customer_type"):
                extra["customer_type"] = gv("customer_type")
            if is_recall_list and vin in vin_campaigns:
                extra["_recall_campaigns"] = vin_campaigns[vin]

            vehicle_make = gv("vehicle_make")
            if is_recall_list and not vehicle_make:
                vehicle_make = "SUBARU"

            rows.append((
                vin, store_id,
                gv("customer_first"), gv("customer_last"),
                _clean_phone(gv("phone_primary")), _clean_phone(gv("phone_cell")),
                gv("email"),
                _clean_int(gv("vehicle_year")),
                vehicle_make,         gv("vehicle_model"),
                _clean_int(gv("vehicle_mileage")),
                json.dumps(extra),
            ))

        # Deduplicate rows by VIN — merge campaign lists
        vin_extra = {}
        for r in rows:
            vin = r[0]
            extra_val = json.loads(r[11])
            if vin not in vin_extra:
                vin_extra[vin] = extra_val
            else:
                existing = vin_extra[vin].get("_recall_campaigns", [])
                incoming = extra_val.get("_recall_campaigns", [])
                merged = list(dict.fromkeys(existing + incoming))
                vin_extra[vin] = {**vin_extra[vin], "_recall_campaigns": merged}

        seen_vins = set()
        deduped_rows = []
        for r in rows:
            vin = r[0]
            if vin not in seen_vins:
                seen_vins.add(vin)
                deduped_rows.append(r[:11] + (json.dumps(vin_extra[vin]),))

        inserted = len(deduped_rows)

        # Replace mode: deactivate all existing memberships for this list
        if is_replace:
            cur.execute(
                """
                UPDATE record_list_membership rlm
                SET is_active = FALSE
                FROM records r
                WHERE rlm.record_id   = r.record_id
                  AND r.store_id      = %s
                  AND rlm.list_type_id = %s
                  AND rlm.is_active   = TRUE
                """,
                (store_id, list_type_id),
            )

        if deduped_rows:
            # Create temp staging table (drop first in case of leftover from failed session)
            cur.execute("DROP TABLE IF EXISTS tmp_upload")
            cur.execute("""
                CREATE TEMP TABLE tmp_upload (
                    vin             TEXT,
                    store_id        INTEGER,
                    customer_first  TEXT,
                    customer_last   TEXT,
                    phone_primary   TEXT,
                    phone_cell      TEXT,
                    email           TEXT,
                    vehicle_year    INTEGER,
                    vehicle_make    TEXT,
                    vehicle_model   TEXT,
                    vehicle_mileage INTEGER,
                    extra_json      TEXT
                )
            """)

            cur.executemany(
                "INSERT INTO tmp_upload VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                deduped_rows,
            )

            # Upsert into records (requires UNIQUE constraint on vin, store_id)
            cur.execute("""
                INSERT INTO records (
                    store_id, vin, customer_first, customer_last,
                    phone_primary, phone_cell, email,
                    vehicle_year, vehicle_make, vehicle_model, vehicle_mileage,
                    is_dnc, extra_fields
                )
                SELECT
                    t.store_id, t.vin, t.customer_first, t.customer_last,
                    t.phone_primary, t.phone_cell, t.email,
                    t.vehicle_year, t.vehicle_make, t.vehicle_model, t.vehicle_mileage,
                    CASE WHEN d.dnc_id IS NOT NULL THEN TRUE ELSE FALSE END,
                    t.extra_json::jsonb
                FROM tmp_upload t
                LEFT JOIN dnc d ON d.vin = t.vin AND d.store_id = t.store_id AND d.is_active = TRUE
                ON CONFLICT (vin, store_id) DO UPDATE SET
                    customer_first   = COALESCE(EXCLUDED.customer_first,   records.customer_first),
                    customer_last    = COALESCE(EXCLUDED.customer_last,    records.customer_last),
                    phone_primary    = COALESCE(EXCLUDED.phone_primary,    records.phone_primary),
                    phone_cell       = COALESCE(EXCLUDED.phone_cell,       records.phone_cell),
                    email            = COALESCE(EXCLUDED.email,            records.email),
                    vehicle_year     = COALESCE(EXCLUDED.vehicle_year,     records.vehicle_year),
                    vehicle_make     = COALESCE(EXCLUDED.vehicle_make,     records.vehicle_make),
                    vehicle_model    = COALESCE(EXCLUDED.vehicle_model,    records.vehicle_model),
                    vehicle_mileage  = COALESCE(EXCLUDED.vehicle_mileage,  records.vehicle_mileage),
                    is_dnc           = EXCLUDED.is_dnc,
                    last_updated_at  = CURRENT_TIMESTAMP
            """)

            # Remove duplicate memberships for this list (keep most recent per record)
            cur.execute("""
                DELETE FROM record_list_membership
                WHERE list_type_id = %(list_type_id)s
                  AND (record_id, added_at) NOT IN (
                      SELECT record_id, MAX(added_at)
                      FROM record_list_membership
                      WHERE list_type_id = %(list_type_id)s
                      GROUP BY record_id
                  )
            """, {"list_type_id": list_type_id})

            # Upsert into record_list_membership (UNIQUE on record_id, list_type_id)
            cur.execute("""
                INSERT INTO record_list_membership
                    (record_id, upload_id, list_type_id, is_active, list_specific_data)
                SELECT r.record_id, %(upload_id)s, %(list_type_id)s, TRUE, t.extra_json::jsonb
                FROM records r
                JOIN tmp_upload t ON r.vin = t.vin AND r.store_id = t.store_id
                ON CONFLICT (record_id, list_type_id) DO UPDATE SET
                    upload_id          = EXCLUDED.upload_id,
                    is_active          = TRUE,
                    added_at           = CURRENT_TIMESTAMP,
                    list_specific_data = EXCLUDED.list_specific_data
            """, {"list_type_id": list_type_id, "upload_id": upload_id})

            # Clear non-permanent suppressions for re-uploaded records
            cur.execute("""
                DELETE FROM auto_suppressions
                WHERE store_id = %s
                  AND reason NOT IN ('dnc', 'moved', 'no_longer_owns')
                  AND record_id IN (
                      SELECT r.record_id FROM records r
                      JOIN tmp_upload t ON r.vin = t.vin AND r.store_id = t.store_id
                  )
            """, (store_id,))

            cur.execute("DROP TABLE IF EXISTS tmp_upload")

        # Upsert recall reference entries
        if recall_rows:
            for v in recall_rows.values():
                cur.execute(
                    """
                    INSERT INTO recall_reference
                        (store_id, campaign_code, procedure_code, recall_type, recall_status, description)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (store_id, campaign_code, COALESCE(procedure_code, ''))
                    DO UPDATE SET
                        recall_type   = COALESCE(EXCLUDED.recall_type,   recall_reference.recall_type),
                        recall_status = COALESCE(EXCLUDED.recall_status, recall_reference.recall_status),
                        description   = COALESCE(EXCLUDED.description,   recall_reference.description),
                        updated_at    = CURRENT_TIMESTAMP
                    """,
                    (v[0], v[1], v[2], v[3], v[4], v[5]),
                )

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
