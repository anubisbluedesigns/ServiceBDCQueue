from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from typing import Optional
from ..core.db import get_cursor
from ..core.auth import require_agent, require_lead

router = APIRouter(prefix="/recalls", tags=["recalls"])


class RecallReferenceCreate(BaseModel):
    campaign_code: str
    procedure_code: Optional[str] = None
    recall_type: Optional[str] = None       # 'R' | 'C'
    recall_status: str = "Open"
    description: str
    time_estimate: Optional[str] = None
    scheduling_notes: Optional[str] = None
    other_notes: Optional[str] = None


class RecallReferenceUpdate(BaseModel):
    recall_status: Optional[str] = None
    description: Optional[str] = None
    time_estimate: Optional[str] = None
    scheduling_notes: Optional[str] = None
    other_notes: Optional[str] = None


@router.get("/")
def get_recall_reference(
    search: Optional[str] = Query(None),
    agent: dict = Depends(require_agent),
):
    """Full recall reference table — all agents can read."""
    store_id = agent["store_id"]
    search_filter = ""
    search_params = ()
    if search:
        search_filter = """
            AND (campaign_code ILIKE %s
              OR description    ILIKE %s
              OR recall_status  ILIKE %s)
        """
        s = f"%{search}%"
        search_params = (s, s, s)

    with get_cursor() as cur:
        cur.execute(
            f"""
            SELECT recall_ref_id, campaign_code, procedure_code,
                   recall_type, recall_status, description,
                   time_estimate, scheduling_notes, other_notes,
                   updated_at::VARCHAR AS updated_at
            FROM   recall_reference
            WHERE  store_id = %s
              {search_filter}
            ORDER  BY campaign_code, procedure_code
            """,
            (store_id,) + search_params,
        )
        return cur.fetchall()


@router.post("/")
def create_recall(
    body: RecallReferenceCreate,
    agent: dict = Depends(require_lead),
):
    """Add a new recall campaign — lead/manager only."""
    store_id = agent["store_id"]
    agent_id = int(agent["sub"])

    with get_cursor() as cur:
        cur.execute(
            """
            INSERT INTO recall_reference
                (store_id, campaign_code, procedure_code, recall_type,
                 recall_status, description, time_estimate,
                 scheduling_notes, other_notes, updated_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                store_id, body.campaign_code.upper(), body.procedure_code,
                body.recall_type, body.recall_status, body.description,
                body.time_estimate, body.scheduling_notes,
                body.other_notes, agent_id,
            ),
        )
    return {"message": f"Recall {body.campaign_code} added"}


@router.patch("/{recall_ref_id}")
def update_recall(
    recall_ref_id: int,
    body: RecallReferenceUpdate,
    agent: dict = Depends(require_lead),
):
    """Update an existing recall entry — lead/manager only."""
    store_id = agent["store_id"]
    agent_id = int(agent["sub"])
    updates  = {k: v for k, v in body.dict().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")

    set_clause = ", ".join(f"{k} = %s" for k in updates)
    with get_cursor() as cur:
        cur.execute(
            f"""
            UPDATE recall_reference
            SET    {set_clause},
                   updated_by = %s,
                   updated_at = CURRENT_TIMESTAMP
            WHERE  recall_ref_id = %s AND store_id = %s
            """,
            (*updates.values(), agent_id, recall_ref_id, store_id),
        )
    return {"message": "Recall entry updated"}


@router.delete("/{recall_ref_id}")
def delete_recall(
    recall_ref_id: int,
    agent: dict = Depends(require_lead),
):
    """Remove a recall entry — lead/manager only."""
    store_id = agent["store_id"]
    with get_cursor() as cur:
        cur.execute(
            "DELETE FROM recall_reference WHERE recall_ref_id = %s AND store_id = %s",
            (recall_ref_id, store_id),
        )
    return {"message": "Recall entry deleted"}


@router.get("/lookup/{campaign_code}")
def lookup_recall(
    campaign_code: str,
    agent: dict = Depends(require_agent),
):
    """
    Quick lookup by campaign code — used when an agent is on a Recall list record
    and needs to see scheduling notes and time estimate instantly.
    """
    store_id = agent["store_id"]
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT campaign_code, procedure_code, recall_type,
                   recall_status, description, time_estimate,
                   scheduling_notes, other_notes
            FROM   recall_reference
            WHERE  store_id      = %s
              AND  campaign_code = %s
            ORDER  BY procedure_code
            """,
            (store_id, campaign_code.upper()),
        )
        rows = cur.fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail=f"No recall found for {campaign_code}")
    return rows
