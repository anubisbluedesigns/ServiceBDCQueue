from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from typing import Optional
from ..core.db import get_cursor
from ..core.auth import require_agent, require_lead

router = APIRouter(prefix="/dnc", tags=["dnc"])


class AddDNCRequest(BaseModel):
    vin: str
    phone: Optional[str] = None
    customer_name: Optional[str] = None
    reason: str
    marked_in_cc: bool = False
    marked_in_vin: bool = False


class UpdateDNCRequest(BaseModel):
    verified: Optional[bool] = None
    marked_in_cc: Optional[bool] = None
    marked_in_vin: Optional[bool] = None
    reason: Optional[str] = None


@router.get("/")
def get_dnc_list(
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, le=200),
    agent: dict = Depends(require_lead),
):
    """Paginated DNC list for this store."""
    store_id = agent["store_id"]
    offset   = (page - 1) * page_size
    search_filter  = ""
    search_params  = ()
    if search:
        search_filter = "AND (vin ILIKE %s OR customer_name ILIKE %s OR phone ILIKE %s)"
        s = f"%{search}%"
        search_params = (s, s, s)

    with get_cursor() as cur:
        cur.execute(
            f"""
            SELECT d.dnc_id, d.vin, d.phone, d.customer_name, d.reason,
                   d.verified, d.marked_in_cc, d.marked_in_vin,
                   d.added_at::VARCHAR   AS added_at,
                   a.first_name || ' ' || a.last_name AS added_by_name
            FROM dnc d
            JOIN agents a ON d.added_by = a.agent_id
            WHERE d.store_id  = %s
              AND d.is_active = TRUE
              {search_filter}
            ORDER BY d.added_at DESC
            LIMIT %s OFFSET %s
            """,
            (store_id,) + search_params + (page_size, offset),
        )
        records = cur.fetchall()

        cur.execute(
            f"""
            SELECT COUNT(*) AS total FROM dnc
            WHERE store_id = %s AND is_active = TRUE {search_filter}
            """,
            (store_id,) + search_params,
        )
        total = cur.fetchone()["TOTAL"]

    return {"records": records, "total": total, "page": page, "page_size": page_size}


@router.post("/")
def add_to_dnc(
    body: AddDNCRequest,
    agent: dict = Depends(require_agent),
):
    """Add a VIN to the DNC list and suppress it across all queues."""
    store_id = agent["store_id"]
    agent_id = int(agent["sub"])
    vin      = body.vin.strip().upper()

    with get_cursor() as cur:
        # Check if already on DNC
        cur.execute(
            "SELECT dnc_id FROM dnc WHERE vin = %s AND store_id = %s AND is_active = TRUE",
            (vin, store_id),
        )
        if cur.fetchone():
            raise HTTPException(status_code=409, detail="VIN is already on the DNC list")

        cur.execute(
            """
            INSERT INTO dnc
                (store_id, vin, phone, customer_name, reason,
                 marked_in_cc, marked_in_vin, added_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (store_id, vin, body.phone, body.customer_name, body.reason,
             body.marked_in_cc, body.marked_in_vin, agent_id),
        )

        # Suppress the record in the records table
        cur.execute(
            """
            UPDATE records
            SET    is_dnc          = TRUE,
                   is_suppressed   = TRUE,
                   suppression_reason = 'dnc',
                   last_updated_at = CURRENT_TIMESTAMP
            WHERE  vin = %s AND store_id = %s
            """,
            (vin, store_id),
        )

    return {"message": f"VIN {vin} added to DNC list"}


@router.patch("/{dnc_id}")
def update_dnc_entry(
    dnc_id: int,
    body: UpdateDNCRequest,
    agent: dict = Depends(require_lead),
):
    """Update verified/marked status on a DNC entry."""
    store_id = agent["store_id"]
    updates  = {k: v for k, v in body.dict().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")

    set_clause = ", ".join(f"{k} = %s" for k in updates)
    with get_cursor() as cur:
        cur.execute(
            f"""
            UPDATE dnc SET {set_clause}
            WHERE dnc_id = %s AND store_id = %s AND is_active = TRUE
            """,
            (*updates.values(), dnc_id, store_id),
        )
    return {"message": "DNC entry updated"}


@router.delete("/{dnc_id}")
def remove_from_dnc(
    dnc_id: int,
    agent: dict = Depends(require_lead),
):
    """Remove a VIN from the DNC list (manager/lead only)."""
    store_id = agent["store_id"]
    agent_id = int(agent["sub"])

    with get_cursor() as cur:
        cur.execute(
            """
            SELECT vin FROM dnc
            WHERE dnc_id = %s AND store_id = %s AND is_active = TRUE
            """,
            (dnc_id, store_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="DNC entry not found")

        vin = row["VIN"]
        cur.execute(
            """
            UPDATE dnc
            SET    is_active   = FALSE,
                   removed_by  = %s,
                   removed_at  = CURRENT_TIMESTAMP
            WHERE  dnc_id = %s
            """,
            (agent_id, dnc_id),
        )
        # Restore the record
        cur.execute(
            """
            UPDATE records
            SET    is_dnc          = FALSE,
                   is_suppressed   = FALSE,
                   suppression_reason = NULL,
                   last_updated_at = CURRENT_TIMESTAMP
            WHERE  vin = %s AND store_id = %s
            """,
            (vin, store_id),
        )

    return {"message": f"VIN {vin} removed from DNC list"}
