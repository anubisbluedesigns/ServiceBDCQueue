from fastapi import APIRouter, HTTPException, status, Depends, Query
from pydantic import BaseModel
from typing import Optional
from ..core.db import get_cursor
from ..core.auth import get_current_agent, require_agent

router = APIRouter(prefix="/queue", tags=["queue"])


# ── Response models ────────────────────────────────────────────────────────

class ContactHistoryItem(BaseModel):
    log_id: int
    logged_at: str
    agent_name: str
    disposition: str
    notes: Optional[str]
    list_name: Optional[str]


class QueueRecord(BaseModel):
    record_id: int
    store_id: int
    vin: str
    customer_first: Optional[str]
    customer_last: Optional[str]
    phone_primary: Optional[str]
    phone_cell: Optional[str]
    email: Optional[str]
    vehicle_year: Optional[int]
    vehicle_make: Optional[str]
    vehicle_model: Optional[str]
    is_spanish: bool
    is_dnc: bool
    active_lists: list[dict]           # [{list_code, list_name, list_specific_data}]
    last_contacted_at: Optional[str]
    last_disposition: Optional[str]
    last_contacted_by: Optional[str]
    days_since_contact: Optional[int]
    sales_activity: bool               # VinSolutions flag
    contact_history: list[ContactHistoryItem]
    queue_position: int
    queue_total: int


class LogCallRequest(BaseModel):
    record_id: int
    list_type_id: int
    disposition: str
    is_spanish: bool = False
    notes: Optional[str] = None
    appointment_dt: Optional[str] = None   # ISO string, required when disposition = "Set Appointment"
    appt_type: Optional[str] = None        # "Express" or "Main Shop"
    call_direction: str = "outbound"       # "inbound" or "outbound"
    follow_up_date: Optional[str] = None   # YYYY-MM-DD, used with "Not Needed Yet" / "Not Due"


class LogCallResponse(BaseModel):
    log_id: int
    message: str
    suppressed: bool                   # True if disposition triggers suppression
    next_available: Optional[str]      # Date if call interval suppression applied


# ── Helpers ────────────────────────────────────────────────────────────────

def _get_active_lists(cursor, record_id: int, store_id: int = None) -> list[dict]:
    import json as _json

    cursor.execute(
        """
        SELECT ltc.list_type_id, ltc.list_code, ltc.list_name,
               ltc.store_id,
               rlm.list_specific_data
        FROM   record_list_membership rlm
        JOIN   list_type_config ltc ON rlm.list_type_id = ltc.list_type_id
        WHERE  rlm.record_id = %s AND rlm.is_active = TRUE
          AND  rlm.added_at = (
              SELECT MAX(added_at) FROM record_list_membership r2
              WHERE r2.record_id = rlm.record_id AND r2.list_type_id = rlm.list_type_id
          )
        ORDER  BY ltc.priority_order
        """,
        (record_id,),
    )
    list_rows = cursor.fetchall()

    # Use the record's own store_id for recall lookups — the list config store_id
    # can point to the wrong store if lists are shared or misconfigured.
    if store_id is None and list_rows:
        store_id = list_rows[0]["STORE_ID"]
    recall_store_ids = [store_id] if store_id and any(r["LIST_CODE"] == "RECALL" for r in list_rows) else []

    # Fetch ALL recall_reference rows for those stores in one query
    recall_by_store: dict = {}
    if recall_store_ids:
        placeholders = ", ".join(["%s"] * len(recall_store_ids))
        cursor.execute(
            f"""
            SELECT store_id, campaign_code, procedure_code,
                   recall_type, recall_status, description
            FROM   recall_reference
            WHERE  store_id IN ({placeholders})
            ORDER  BY campaign_code, procedure_code
            """,
            recall_store_ids,
        )
        for rc in cursor.fetchall():
            sid = rc["STORE_ID"]
            recall_by_store.setdefault(sid, []).append({
                "campaign_code":  rc["CAMPAIGN_CODE"],
                "procedure_code": rc["PROCEDURE_CODE"],
                "recall_type":    rc["RECALL_TYPE"],
                "recall_status":  rc["RECALL_STATUS"],
                "description":    rc["DESCRIPTION"],
            })

    rows = []
    for r in list_rows:
        raw_lsd = r["LIST_SPECIFIC_DATA"]
        if isinstance(raw_lsd, str):
            try:
                lsd = _json.loads(raw_lsd)
            except Exception:
                lsd = {}
        elif isinstance(raw_lsd, dict):
            lsd = raw_lsd
        else:
            lsd = {}

        entry = {
            "list_type_id": r["LIST_TYPE_ID"],
            "list_code": r["LIST_CODE"],
            "list_name": r["LIST_NAME"],
            "list_specific_data": lsd,
        }
        if r["LIST_CODE"] == "RECALL":
            all_recalls = recall_by_store.get(r["STORE_ID"], [])
            campaigns = lsd.get("_recall_campaigns") if lsd else None
            if campaigns:
                entry["recalls"] = [rc for rc in all_recalls if rc["campaign_code"] in campaigns]
            else:
                # No per-record campaign codes stored — don't dump all store recalls
                entry["recalls"] = []
                entry["recalls_unspecified"] = True
        rows.append(entry)
    return rows


def _get_contact_history(cursor, record_id: int) -> list[ContactHistoryItem]:
    cursor.execute(
        """
        SELECT cl.log_id,
               cl.logged_at::VARCHAR         AS logged_at,
               a.first_name || ' ' || a.last_name AS agent_name,
               cl.disposition,
               cl.notes,
               ltc.list_name
        FROM   contact_log cl
        JOIN   agents a   ON cl.agent_id    = a.agent_id
        LEFT JOIN list_type_config ltc ON cl.list_type_id = ltc.list_type_id
        WHERE  cl.record_id = %s
        ORDER  BY cl.logged_at DESC
        LIMIT  10
        """,
        (record_id,),
    )
    return [
        ContactHistoryItem(
            log_id=r["LOG_ID"],
            logged_at=r["LOGGED_AT"],
            agent_name=r["AGENT_NAME"],
            disposition=r["DISPOSITION"],
            notes=r["NOTES"],
            list_name=r["LIST_NAME"],
        )
        for r in cursor.fetchall()
    ]


def _has_recent_sales_activity(cursor, vin: str, store_id: int) -> bool:
    cursor.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM   vinsolutions_import
        WHERE  vin = %s
          AND  store_id = %s
          AND  sales_rep IS NOT NULL
          AND  import_date >= DATEADD('day', -30, CURRENT_DATE)
        """,
        (vin, store_id),
    )
    row = cursor.fetchone()
    return (row["CNT"] or 0) > 0


def _suppress_record(cursor, record_id: int, store_id: int,
                     reason: str, source: str, days: int = None, until_date: str = None):
    """Write an auto-suppression row and update the record flag."""
    if until_date:
        suppressed_until = f"'{until_date}'::DATE"
    elif days:
        suppressed_until = f"DATEADD('day', {days}, CURRENT_DATE)"
    else:
        suppressed_until = "NULL"
    cursor.execute(
        f"""
        INSERT INTO auto_suppressions
            (record_id, store_id, reason, suppressed_until, source, is_active)
        VALUES (%s, %s, %s, {suppressed_until}, %s, TRUE)
        """,
        (record_id, store_id, reason, source),
    )
    if reason in ("moved", "no_longer_owns", "dnc"):
        cursor.execute(
            """
            UPDATE records
            SET    is_suppressed      = TRUE,
                   suppression_reason = %s,
                   last_updated_at    = CURRENT_TIMESTAMP
            WHERE  record_id = %s
            """,
            (reason, record_id),
        )
        if reason == "dnc":
            cursor.execute(
                "UPDATE records SET is_dnc = TRUE WHERE record_id = %s",
                (record_id,),
            )


# ── Endpoints ──────────────────────────────────────────────────────────────

@router.get("/next", response_model=QueueRecord)
def get_next_record(
    list_type_id: int = Query(..., description="Which list to work"),
    agent: dict = Depends(require_agent),
):
    """
    Returns the next record in the queue for a given list.
    Applies all suppression rules: DNC, VinSolutions RO, call interval.
    """
    store_id = agent["store_id"]
    agent_id = int(agent["sub"])

    with get_cursor() as cur:
        # Get call interval for this list
        cur.execute(
            "SELECT min_days_between_calls FROM list_type_config WHERE list_type_id = %s",
            (list_type_id,),
        )
        config = cur.fetchone()
        if not config:
            raise HTTPException(status_code=404, detail="List type not found")
        min_days = config["MIN_DAYS_BETWEEN_CALLS"]

        # Queue position counter
        cur.execute(
            """
            SELECT COUNT(*) AS total
            FROM   records r
            JOIN   record_list_membership rlm
                   ON r.record_id = rlm.record_id AND rlm.is_active = TRUE
            WHERE  r.store_id        = %s
              AND  rlm.list_type_id  = %s
              AND  r.is_dnc          = FALSE
              AND  r.is_suppressed   = FALSE
            """,
            (store_id, list_type_id),
        )
        queue_total = cur.fetchone()["TOTAL"]

        # Next record: not DNC, not suppressed, outside call interval
        # Spanish-flagged records float to top when agent is Spanish-capable
        spanish_sort = "DESC" if agent.get("is_spanish") else "ASC"

        cur.execute(
            f"""
            WITH last_contact AS (
                SELECT record_id,
                       MAX(logged_at) AS last_called
                FROM   contact_log
                GROUP  BY record_id
            )
            SELECT r.record_id,
                   r.vin,
                   r.customer_first,
                   r.customer_last,
                   r.phone_primary,
                   r.phone_cell,
                   r.email,
                   r.vehicle_year,
                   r.vehicle_make,
                   r.vehicle_model,
                   r.is_spanish,
                   r.is_dnc,
                   lc.last_called,
                   DATEDIFF('day', lc.last_called, CURRENT_TIMESTAMP) AS days_since
            FROM   records r
            JOIN   record_list_membership rlm
                   ON r.record_id = rlm.record_id AND rlm.is_active = TRUE
            LEFT JOIN last_contact lc ON r.record_id = lc.record_id
            WHERE  r.store_id        = %s
              AND  rlm.list_type_id  = %s
              AND  r.is_dnc          = FALSE
              AND  r.is_suppressed   = FALSE
              AND (lc.last_called IS NULL
                   OR DATEDIFF('day', lc.last_called, CURRENT_TIMESTAMP) >= %s)
              AND  r.record_id NOT IN (
                   SELECT record_id FROM auto_suppressions
                   WHERE  store_id   = %s
                     AND  is_active  = TRUE
                     AND  (suppressed_until IS NULL OR suppressed_until > CURRENT_TIMESTAMP)
              )
              AND  r.record_id NOT IN (
                   SELECT record_id FROM queue_claims
                   WHERE  store_id  = %s
                     AND  claimed_at > DATEADD('minute', -20, CURRENT_TIMESTAMP)
              )
            ORDER  BY r.is_spanish {spanish_sort},
                      lc.last_called ASC NULLS FIRST
            LIMIT  1
            """,
            (store_id, list_type_id, min_days, store_id, store_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No records available in queue right now",
            )

        record_id = row["RECORD_ID"]

        # Claim this record atomically. INSERT fails on duplicate (unique constraint
        # on record_id) if another agent claimed the same record in the same instant.
        # On collision, refresh the claim timestamp if we already own it; otherwise
        # raise 409 so the frontend retries immediately.
        try:
            cur.execute(
                """
                INSERT INTO queue_claims (record_id, agent_id, store_id)
                VALUES (%s, %s, %s)
                """,
                (record_id, agent_id, store_id),
            )
        except Exception:
            # Check if we already own this claim (same agent re-fetching)
            cur.execute(
                "SELECT agent_id FROM queue_claims WHERE record_id = %s",
                (record_id,),
            )
            existing = cur.fetchone()
            if existing and existing["AGENT_ID"] == int(agent_id):
                # Refresh our own claim timestamp
                cur.execute(
                    "UPDATE queue_claims SET claimed_at = CURRENT_TIMESTAMP WHERE record_id = %s",
                    (record_id,),
                )
            else:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Record just claimed by another agent — fetching next",
                )
        active_lists = _get_active_lists(cur, record_id, store_id)
        contact_history = _get_contact_history(cur, record_id)
        sales_activity = _has_recent_sales_activity(cur, row["VIN"], store_id)

        # Queue position (rank of this record)
        cur.execute(
            f"""
            WITH last_contact AS (
                SELECT record_id, MAX(logged_at) AS last_called
                FROM   contact_log GROUP BY record_id
            ),
            ranked AS (
                SELECT r.record_id,
                       ROW_NUMBER() OVER (
                           ORDER BY r.is_spanish {spanish_sort},
                                    lc.last_called ASC NULLS FIRST
                       ) AS pos
                FROM   records r
                JOIN   record_list_membership rlm
                       ON r.record_id = rlm.record_id AND rlm.is_active = TRUE
                LEFT JOIN last_contact lc ON r.record_id = lc.record_id
                WHERE  r.store_id       = %s
                  AND  rlm.list_type_id = %s
                  AND  r.is_dnc         = FALSE
                  AND  r.is_suppressed  = FALSE
                  AND (lc.last_called IS NULL
                       OR DATEDIFF('day', lc.last_called, CURRENT_TIMESTAMP) >= %s)
            )
            SELECT pos FROM ranked WHERE record_id = %s
            """,
            (store_id, list_type_id, min_days, record_id),
        )
        pos_row = cur.fetchone()
        queue_position = pos_row["POS"] if pos_row else 1

        # Last contact info
        last_contact = contact_history[0] if contact_history else None

        return QueueRecord(
            record_id=record_id,
            store_id=store_id,
            vin=row["VIN"],
            customer_first=row["CUSTOMER_FIRST"],
            customer_last=row["CUSTOMER_LAST"],
            phone_primary=row["PHONE_PRIMARY"],
            phone_cell=row["PHONE_CELL"],
            email=row["EMAIL"],
            vehicle_year=row["VEHICLE_YEAR"],
            vehicle_make=row["VEHICLE_MAKE"],
            vehicle_model=row["VEHICLE_MODEL"],
            is_spanish=row["IS_SPANISH"],
            is_dnc=row["IS_DNC"],
            active_lists=active_lists,
            last_contacted_at=last_contact.logged_at if last_contact else None,
            last_disposition=last_contact.disposition if last_contact else None,
            last_contacted_by=last_contact.agent_name if last_contact else None,
            days_since_contact=row["DAYS_SINCE"],
            sales_activity=sales_activity,
            contact_history=contact_history,
            queue_position=queue_position,
            queue_total=queue_total,
        )


@router.post("/log", response_model=LogCallResponse)
def log_call(
    body: LogCallRequest,
    agent: dict = Depends(require_agent),
):
    """Log a call disposition and advance the queue."""
    store_id = agent["store_id"]
    agent_id = agent["sub"]

    suppressed = False
    next_available = None

    with get_cursor() as cur:
        # Verify record belongs to this agent's store
        cur.execute(
            "SELECT store_id, vin FROM records WHERE record_id = %s",
            (body.record_id,),
        )
        record = cur.fetchone()
        if not record or record["STORE_ID"] != store_id:
            raise HTTPException(status_code=404, detail="Record not found")

        # Find all active lists this record is on
        cur.execute(
            """
            SELECT list_type_id FROM record_list_membership
            WHERE record_id = %s AND is_active = TRUE
            """,
            (body.record_id,),
        )
        all_list_type_ids = [r["LIST_TYPE_ID"] for r in cur.fetchall()]
        # Always include the list being worked, even if membership is stale
        if body.list_type_id not in all_list_type_ids:
            all_list_type_ids.append(body.list_type_id)

        # Insert contact log entry for every active list simultaneously.
        # is_primary_log=TRUE only for the list being worked — secondary copies
        # are excluded from call counts so multi-list records don't inflate stats.
        for ltid in all_list_type_ids:
            cur.execute(
                """
                INSERT INTO contact_log
                    (record_id, agent_id, store_id, list_type_id,
                     disposition, is_spanish, notes, is_auto, call_direction,
                     is_primary_log)
                VALUES (%s, %s, %s, %s, %s, %s, %s, FALSE, %s, %s)
                """,
                (
                    body.record_id, agent_id, store_id, ltid,
                    body.disposition, body.is_spanish, body.notes,
                    body.call_direction,
                    ltid == body.list_type_id,
                ),
            )

        # Get the log_id for the primary list (used for appointment linking)
        cur.execute(
            """
            SELECT MAX(log_id) AS log_id FROM contact_log
            WHERE record_id = %s AND agent_id = %s AND list_type_id = %s
            """,
            (body.record_id, agent_id, body.list_type_id),
        )
        log_id = cur.fetchone()["LOG_ID"]

        # Terminal dispositions: deactivate this list membership so the record
        # doesn't resurface until the next upload cycle.
        # No separate auto_suppression needed — is_active=FALSE is the gate,
        # and a suppression would survive re-uploads and block the whole list.
        TERMINAL_DISPOSITIONS = {"Completed", "Appt Exists / Already Done", "Set Appointment", "Elsewhere/Self"}
        if body.disposition in TERMINAL_DISPOSITIONS:
            cur.execute(
                """
                UPDATE record_list_membership
                SET    is_active = FALSE
                WHERE  record_id = %s
                """,
                (body.record_id,),
            )

        # Create appointment record if disposition is Set Appointment
        if body.disposition == "Set Appointment" and body.appointment_dt:
            cur.execute(
                """
                INSERT INTO appointments
                    (log_id, record_id, agent_id, store_id, appointment_dt, appt_type, show_status)
                VALUES (%s, %s, %s, %s, %s, %s, 'Showed')
                """,
                (log_id, body.record_id, agent_id, store_id,
                 body.appointment_dt, body.appt_type or "Main Shop"),
            )

        # Handle suppression dispositions
        if body.disposition == "ON DNC LIST":
            _suppress_record(cur, body.record_id, store_id, "dnc", "agent_disposition")
            suppressed = True

        elif body.disposition in ("Moved", "NO LONGER OWNS"):
            reason = "moved" if body.disposition == "Moved" else "no_longer_owns"
            _suppress_record(cur, body.record_id, store_id, reason, "agent_disposition")
            suppressed = True

        elif body.disposition in ("Not Needed Yet", "Not Due"):
            if body.follow_up_date:
                _suppress_record(cur, body.record_id, store_id, "follow_up", "agent_disposition",
                                 until_date=body.follow_up_date)
            else:
                # No date provided — suppress for 30 days by default
                _suppress_record(cur, body.record_id, store_id, "follow_up", "agent_disposition", days=30)
            suppressed = True

        elif body.disposition == "Skipped":
            # Suppress for 1 day so record returns tomorrow
            _suppress_record(cur, body.record_id, store_id, "call_interval", "queue_rule", days=1)

        elif body.disposition in TERMINAL_DISPOSITIONS:
            pass  # membership deactivated above; no suppression row needed

        else:
            # Per-disposition floor: minimum days regardless of list config
            DISPOSITION_FLOOR = {
                "Set Appointment":            30,
                "Completed":                  30,
                "Appt Exists / Already Done": 14,
                "Declined Appointment":       14,
                "Elsewhere/Self":             14,
                "Follow Up Promised":          3,
                "Spoke to Customer":           3,
                "Left Message":                1,
                "No Answer":                   1,
                "No Mailbox":                  1,
                "Guest Hung Up":               1,
                "Disconnected/Bad #":          1,
            }
            floor = DISPOSITION_FLOOR.get(body.disposition, 0)

            # Use MAX min_days across ALL active lists this record belongs to
            # so one call satisfies the strictest suppression rule across all lists.
            cur.execute(
                """
                SELECT MAX(COALESCE(ltc.min_days_between_calls, 0)) AS max_days
                FROM record_list_membership rlm
                JOIN list_type_config ltc ON ltc.list_type_id = rlm.list_type_id
                WHERE rlm.record_id = %s AND rlm.is_active = TRUE
                """,
                (body.record_id,),
            )
            cfg = cur.fetchone()
            list_days = cfg["MAX_DAYS"] if cfg else 0
            days = max(list_days or 0, floor)
            if days < 1:
                days = 1  # always suppress at minimum 1 day after any contact
            _suppress_record(
                cur, body.record_id, store_id,
                "call_interval", "queue_rule", days=days,
            )
            cur.execute(
                f"SELECT DATEADD('day', {days}, CURRENT_DATE)::VARCHAR AS next_date"
            )
            next_available = cur.fetchone()["NEXT_DATE"]

        # Release queue claim so record moves on appropriately
        cur.execute(
            "DELETE FROM queue_claims WHERE record_id = %s",
            (body.record_id,),
        )

        # Spanish flag update
        if body.is_spanish:
            cur.execute(
                "UPDATE records SET is_spanish = TRUE WHERE record_id = %s",
                (body.record_id,),
            )

    return LogCallResponse(
        log_id=log_id,
        message="Call logged successfully",
        suppressed=suppressed,
        next_available=next_available,
    )


@router.get("/lookup-phone")
def lookup_phone(
    phone: str = Query(...),
    agent: dict = Depends(require_agent),
):
    """Find an active queue record by phone number for inbound call linking."""
    store_id = agent["store_id"]
    digits = "".join(c for c in phone if c.isdigit())
    if len(digits) < 7:
        return {"record": None}
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT
                r.record_id, r.customer_first, r.customer_last,
                r.phone_primary, r.phone_cell,
                r.vehicle_year, r.vehicle_make, r.vehicle_model, r.vin,
                LISTAGG(ltc.list_name, ', ') WITHIN GROUP (ORDER BY ltc.list_name) AS active_lists
            FROM records r
            JOIN record_list_membership rlm ON rlm.record_id = r.record_id AND rlm.is_active = TRUE
            JOIN list_type_config ltc ON ltc.list_type_id = rlm.list_type_id
            WHERE r.store_id = %s
              AND (
                REGEXP_REPLACE(r.phone_primary, '[^0-9]', '') LIKE '%%' || %s || '%%'
                OR REGEXP_REPLACE(r.phone_cell, '[^0-9]', '') LIKE '%%' || %s || '%%'
              )
            GROUP BY r.record_id, r.customer_first, r.customer_last,
                     r.phone_primary, r.phone_cell,
                     r.vehicle_year, r.vehicle_make, r.vehicle_model, r.vin
            LIMIT 1
            """,
            (store_id, digits, digits),
        )
        row = cur.fetchone()
        if not row:
            return {"record": None}
        record = dict(row)
        # Check if any outbound attempt exists so the UI can label this as a callback
        cur.execute(
            "SELECT 1 FROM contact_log WHERE record_id = %s AND call_direction = 'outbound' LIMIT 1",
            (record["RECORD_ID"],),
        )
        record["HAS_PRIOR_OUTBOUND"] = cur.fetchone() is not None
    return {"record": record}


class LogInboundRequest(BaseModel):
    customer_name: str
    phone: str
    email: Optional[str] = None
    disposition: str
    notes: Optional[str] = None
    appointment_dt: Optional[str] = None
    appt_type: Optional[str] = None
    record_id: Optional[int] = None
    direction: Optional[str] = "inbound"   # "inbound" or "outbound"


@router.post("/log-inbound")
def log_inbound(
    body: LogInboundRequest,
    agent: dict = Depends(require_agent),
):
    store_id = agent["store_id"]
    agent_id = agent["sub"]

    VALID = {
        "Set Appointment", "Completed", "Appt Exists / Already Done",
        "Left Message", "No Answer", "No Mailbox", "Disconnected/Bad #",
        "Guest Hung Up", "Follow Up Promised", "Not Needed Yet", "Not Due",
        "Declined Appointment", "Elsewhere/Self",
        "ON DNC LIST", "Moved", "NO LONGER OWNS", "Spoke to Customer",
        # Legacy values kept for backward compatibility
        "Wrong Number", "Already Scheduled", "Declined", "Not Interested",
    }
    if body.disposition not in VALID:
        raise HTTPException(status_code=400, detail="Invalid disposition")

    record_id = body.record_id

    with get_cursor() as cur:
        # If linked to a record, log against all active lists (same as outbound)
        if record_id:
            if body.direction == 'outbound':
                # Agent explicitly chose outbound — honour it directly
                direction = 'outbound'
            else:
                # Inbound: credit as callback only if a prior outbound attempt exists
                cur.execute(
                    """
                    SELECT 1 FROM contact_log
                    WHERE record_id = %s AND call_direction = 'outbound'
                    LIMIT 1
                    """,
                    (record_id,),
                )
                has_prior_outbound = cur.fetchone() is not None
                direction = 'outbound' if has_prior_outbound else 'inbound'

            cur.execute(
                "SELECT list_type_id FROM record_list_membership WHERE record_id = %s AND is_active = TRUE",
                (record_id,),
            )
            list_type_ids = [r["LIST_TYPE_ID"] for r in cur.fetchall()] or [None]
            for ltid in list_type_ids:
                cur.execute(
                    """
                    INSERT INTO contact_log
                        (record_id, agent_id, store_id, list_type_id,
                         disposition, notes, is_auto, call_direction,
                         customer_name_override, phone_override, email_override)
                    VALUES (%s, %s, %s, %s, %s, %s, FALSE, %s, %s, %s, %s)
                    """,
                    (record_id, agent_id, store_id, ltid,
                     body.disposition, body.notes, direction,
                     body.customer_name, body.phone, body.email),
                )
            # Apply suppression respecting list config min_days, same as outbound log_call
            SUPPRESS_FLOOR = {
                "Set Appointment": 30, "Completed": 30,
                "Appt Exists / Already Done": 14,
                "Declined Appointment": 14, "Elsewhere/Self": 14,
                "Follow Up Promised": 3, "Spoke to Customer": 3,
                "Left Message": 1, "No Answer": 1,
                "No Mailbox": 1, "Guest Hung Up": 1, "Disconnected/Bad #": 1,
            }
            floor = SUPPRESS_FLOOR.get(body.disposition, 0)
            if floor > 0:
                # Look up the highest min_days across all active lists for this record
                cur.execute(
                    """
                    SELECT MAX(COALESCE(ltc.min_days_between_calls, 0)) AS max_days
                    FROM record_list_membership rlm
                    JOIN list_type_config ltc ON ltc.list_type_id = rlm.list_type_id
                    WHERE rlm.record_id = %s AND rlm.is_active = TRUE
                    """,
                    (record_id,),
                )
                cfg = cur.fetchone()
                list_days = cfg["MAX_DAYS"] if cfg else 0
                days = max(list_days or 0, floor)
                cur.execute(
                    """
                    INSERT INTO auto_suppressions
                        (record_id, store_id, reason, suppressed_until, source, is_active)
                    VALUES (%s, %s, 'call_interval', DATEADD('day', %s, CURRENT_DATE), 'agent_disposition', TRUE)
                    """,
                    (record_id, store_id, days),
                )
        else:
            cur.execute(
                """
                INSERT INTO contact_log
                    (record_id, agent_id, store_id, list_type_id,
                     disposition, notes, is_auto, call_direction,
                     customer_name_override, phone_override, email_override)
                VALUES (NULL, %s, %s, NULL, %s, %s, FALSE, %s, %s, %s, %s)
                """,
                (agent_id, store_id, body.disposition, body.notes,
                 body.direction or 'inbound',
                 body.customer_name, body.phone, body.email),
            )

        cur.execute(
            """
            SELECT MAX(log_id) AS log_id FROM contact_log
            WHERE agent_id = %s AND store_id = %s
            """,
            (agent_id, store_id),
        )
        log_id = cur.fetchone()["LOG_ID"]

        if body.disposition == "Set Appointment" and body.appointment_dt:
            cur.execute(
                """
                INSERT INTO appointments
                    (log_id, record_id, agent_id, store_id, appointment_dt, appt_type, show_status)
                VALUES (%s, %s, %s, %s, %s, %s, 'Showed')
                """,
                (log_id, record_id, agent_id, store_id,
                 body.appointment_dt, body.appt_type or "Main Shop"),
            )

    return {"log_id": log_id, "message": "Inbound call logged"}



@router.get("/lists")
def get_available_lists(agent: dict = Depends(require_agent)):
    """Returns active list types for this agent's store, in priority order."""
    store_id = agent["store_id"]
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT ltc.list_type_id, ltc.list_code, ltc.list_name,
                   ltc.priority_order, ltc.min_days_between_calls,
                   COUNT(DISTINCT CASE
                       WHEN r.is_dnc = FALSE AND r.is_suppressed = FALSE
                       THEN r.record_id END) AS available_count,
                   COUNT(DISTINCT r.record_id) AS total_count
            FROM   list_type_config ltc
            LEFT JOIN record_list_membership rlm
                      ON ltc.list_type_id = rlm.list_type_id AND rlm.is_active = TRUE
            LEFT JOIN records r ON rlm.record_id = r.record_id AND r.store_id = %s
            WHERE  ltc.store_id   = %s
              AND  ltc.is_active  = TRUE
            GROUP  BY 1, 2, 3, 4, 5
            ORDER  BY ltc.priority_order
            """,
            (store_id, store_id),
        )
        return cur.fetchall()
