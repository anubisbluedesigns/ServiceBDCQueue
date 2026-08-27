from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from typing import Optional
from ..core.db import get_cursor
from ..core.auth import require_agent, require_lead, require_manager

router = APIRouter(prefix="/appointments", tags=["appointments"])


class MarkShowRequest(BaseModel):
    show_status: str   # "Showed" or "No-Show"
    notes: Optional[str] = None


class RescheduleRequest(BaseModel):
    appointment_dt: str   # ISO datetime string
    appt_type: Optional[str] = None


class SetGoalRequest(BaseModel):
    goal_month: str            # "YYYY-MM-01"
    agent_id: Optional[int] = None
    outbound_goal: Optional[int] = None
    appt_set_goal: Optional[int] = None
    appt_show_goal: Optional[int] = None


# ── List appointments ──────────────────────────────────────────────────────

@router.get("/")
def list_appointments(
    date_from: Optional[str] = Query(None),
    date_to:   Optional[str] = Query(None),
    agent_id:  Optional[int] = Query(None),
    appt_type: Optional[str] = Query(None),
    show_status: Optional[str] = Query(None),
    agent: dict = Depends(require_agent),
):
    store_id = agent["store_id"]

    filters = ["a.store_id = %s"]
    params  = [store_id]

    if date_from:
        filters.append("a.appointment_dt >= %s")
        params.append(date_from)
    if date_to:
        filters.append("a.appointment_dt < %s::DATE + interval '1 day'")
        params.append(date_to)
    if agent_id:
        filters.append("a.agent_id = %s")
        params.append(agent_id)
    if appt_type:
        filters.append("a.appt_type = %s")
        params.append(appt_type)
    if show_status:
        filters.append("a.show_status = %s")
        params.append(show_status)

    where = " AND ".join(filters)

    with get_cursor() as cur:
        cur.execute(
            f"""
            SELECT
                a.appointment_id,
                a.log_id,
                a.record_id,
                a.appointment_dt::TEXT         AS appointment_dt,
                a.appt_type,
                a.show_status,
                a.notes,
                a.created_at::TEXT             AS created_at,
                a.marked_at::TEXT              AS marked_at,
                COALESCE(r.customer_first, cl.customer_name_override)  AS customer_first,
                COALESCE(r.customer_last,  CASE WHEN r.record_id IS NULL THEN NULL ELSE '' END) AS customer_last,
                COALESCE(r.phone_primary,  cl.phone_override)           AS phone_primary,
                r.phone_cell,
                r.vin,
                r.vehicle_year,
                r.vehicle_make,
                r.vehicle_model,
                ag.first_name || ' ' || ag.last_name  AS agent_name,
                mb.first_name || ' ' || mb.last_name  AS marked_by_name,
                ltc.list_name
            FROM appointments a
            LEFT JOIN records r       ON a.record_id  = r.record_id
            JOIN agents ag            ON a.agent_id   = ag.agent_id
            LEFT JOIN agents mb  ON a.marked_by  = mb.agent_id
            LEFT JOIN contact_log cl  ON a.log_id = cl.log_id
            LEFT JOIN list_type_config ltc ON cl.list_type_id = ltc.list_type_id
            WHERE {where}
            ORDER BY a.appointment_dt ASC
            """,
            params,
        )
        rows = cur.fetchall()

    return [dict(r) for r in rows]


# ── Mark show / no-show ────────────────────────────────────────────────────

@router.patch("/{appointment_id}")
def mark_appointment(
    appointment_id: int,
    body: MarkShowRequest,
    agent: dict = Depends(require_agent),
):
    store_id = agent["store_id"]
    agent_id = int(agent["sub"])

    if body.show_status not in ("Showed", "No-Show", "Pending"):
        raise HTTPException(status_code=400, detail="Invalid show_status")

    with get_cursor() as cur:
        cur.execute(
            "SELECT store_id FROM appointments WHERE appointment_id = %s",
            (appointment_id,),
        )
        row = cur.fetchone()
        if not row or row["store_id"] != store_id:
            raise HTTPException(status_code=404, detail="Appointment not found")

        cur.execute(
            """
            UPDATE appointments SET
                show_status = %s,
                marked_by   = %s,
                marked_at   = CURRENT_TIMESTAMP,
                notes       = COALESCE(%s, notes)
            WHERE appointment_id = %s
            """,
            (body.show_status, agent_id, body.notes, appointment_id),
        )

    return {"appointment_id": appointment_id, "show_status": body.show_status}


@router.delete("/{appointment_id}")
def delete_appointment(
    appointment_id: int,
    agent: dict = Depends(require_lead),
):
    store_id = agent["store_id"]
    with get_cursor() as cur:
        cur.execute(
            "SELECT store_id FROM appointments WHERE appointment_id = %s",
            (appointment_id,),
        )
        row = cur.fetchone()
        if not row or row["store_id"] != store_id:
            raise HTTPException(status_code=404, detail="Appointment not found")
        cur.execute(
            "DELETE FROM appointments WHERE appointment_id = %s",
            (appointment_id,),
        )
    return {"appointment_id": appointment_id, "deleted": True}


@router.patch("/{appointment_id}/reschedule")
def reschedule_appointment(
    appointment_id: int,
    body: RescheduleRequest,
    agent: dict = Depends(require_agent),
):
    store_id = agent["store_id"]
    with get_cursor() as cur:
        cur.execute(
            "SELECT store_id FROM appointments WHERE appointment_id = %s",
            (appointment_id,),
        )
        row = cur.fetchone()
        if not row or row["store_id"] != store_id:
            raise HTTPException(status_code=404, detail="Appointment not found")

        cur.execute(
            """
            UPDATE appointments SET
                appointment_dt = %s,
                appt_type      = COALESCE(%s, appt_type),
                show_status    = 'Showed'
            WHERE appointment_id = %s
            """,
            (body.appointment_dt, body.appt_type, appointment_id),
        )
    return {"appointment_id": appointment_id, "appointment_dt": body.appointment_dt}


# ── Goals ──────────────────────────────────────────────────────────────────

@router.get("/goals")
def get_goals(
    goal_month: Optional[str] = Query(None),
    agent: dict = Depends(require_agent),
):
    store_id = agent["store_id"]
    with get_cursor() as cur:
        if goal_month:
            cur.execute(
                "SELECT * FROM goals WHERE store_id = %s AND goal_month = %s::DATE",
                (store_id, goal_month),
            )
        else:
            cur.execute(
                """
                SELECT * FROM goals WHERE store_id = %s
                ORDER BY goal_month DESC LIMIT 12
                """,
                (store_id,),
            )
        rows = cur.fetchall()
    return [dict(r) for r in rows]


@router.post("/goals")
def upsert_goal(
    body: SetGoalRequest,
    agent: dict = Depends(require_manager),
):
    store_id = agent["store_id"]
    agent_id = int(agent["sub"])
    target_agent_id = body.agent_id  # None = store-wide, set = per-agent

    with get_cursor() as cur:
        if target_agent_id is None:
            # Store-wide goal — unique on (store_id, goal_month) WHERE agent_id IS NULL
            cur.execute(
                """
                INSERT INTO goals
                    (store_id, goal_month, agent_id, outbound_goal, appt_set_goal, appt_show_goal, created_by)
                VALUES (%s, %s::DATE, NULL, %s, %s, %s, %s)
                ON CONFLICT (store_id, goal_month) WHERE agent_id IS NULL
                DO UPDATE SET
                    outbound_goal  = COALESCE(EXCLUDED.outbound_goal,  goals.outbound_goal),
                    appt_set_goal  = COALESCE(EXCLUDED.appt_set_goal,  goals.appt_set_goal),
                    appt_show_goal = COALESCE(EXCLUDED.appt_show_goal, goals.appt_show_goal),
                    updated_at     = CURRENT_TIMESTAMP
                """,
                (store_id, body.goal_month,
                 body.outbound_goal, body.appt_set_goal, body.appt_show_goal,
                 agent_id),
            )
        else:
            # Per-agent goal — unique on (store_id, goal_month, agent_id) WHERE agent_id IS NOT NULL
            cur.execute(
                """
                INSERT INTO goals
                    (store_id, goal_month, agent_id, outbound_goal, appt_set_goal, appt_show_goal, created_by)
                VALUES (%s, %s::DATE, %s, %s, %s, %s, %s)
                ON CONFLICT (store_id, goal_month, agent_id) WHERE agent_id IS NOT NULL
                DO UPDATE SET
                    outbound_goal  = COALESCE(EXCLUDED.outbound_goal,  goals.outbound_goal),
                    appt_set_goal  = COALESCE(EXCLUDED.appt_set_goal,  goals.appt_set_goal),
                    appt_show_goal = COALESCE(EXCLUDED.appt_show_goal, goals.appt_show_goal),
                    updated_at     = CURRENT_TIMESTAMP
                """,
                (store_id, body.goal_month, target_agent_id,
                 body.outbound_goal, body.appt_set_goal, body.appt_show_goal,
                 agent_id),
            )

    return {"message": "Goal saved", "goal_month": body.goal_month}
