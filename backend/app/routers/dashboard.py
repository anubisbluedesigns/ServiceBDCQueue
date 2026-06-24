from fastapi import APIRouter, Depends, Query
from typing import Optional
from ..core.db import get_cursor
from ..core.auth import require_agent, require_manager

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


# ── Agent dashboard ────────────────────────────────────────────────────────

@router.get("/agent")
def agent_dashboard(
    agent: dict = Depends(require_agent),
):
    """
    Agent's own daily/weekly/monthly stats plus list progress bars.
    """
    store_id  = agent["store_id"]
    agent_id  = int(agent["sub"])

    with get_cursor() as cur:

        # Daily metrics for this agent
        cur.execute(
            """
            SELECT
                COUNT(*)                                                          AS total_calls,
                COUNT(CASE WHEN disposition = 'Set Appointment'   THEN 1 END)    AS appts_set,
                COUNT(CASE WHEN list_type_id IN (
                    SELECT list_type_id FROM list_type_config
                    WHERE store_id = %s AND list_code IN ('FMC','RECALL','OSR','6MONTH','7MONTH','DFS','MISSED')
                ) THEN 1 END)                                                     AS outbound_calls
            FROM contact_log
            WHERE agent_id  = %s
              AND store_id  = %s
              AND is_auto   = FALSE
              AND logged_at::DATE = CURRENT_DATE
            """,
            (store_id, agent_id, store_id),
        )
        today = cur.fetchone()

        # Team daily averages (all agents same store)
        cur.execute(
            """
            SELECT
                COUNT(*)         / NULLIF(COUNT(DISTINCT agent_id), 0)  AS avg_calls,
                COUNT(CASE WHEN disposition = 'Set Appointment' THEN 1 END)
                                 / NULLIF(COUNT(DISTINCT agent_id), 0)  AS avg_appts
            FROM contact_log
            WHERE store_id      = %s
              AND is_auto       = FALSE
              AND logged_at::DATE = CURRENT_DATE
            """,
            (store_id,),
        )
        team_today = cur.fetchone()

        # Weekly totals — agent
        cur.execute(
            """
            SELECT
                COUNT(*)                                                       AS total_calls,
                COUNT(CASE WHEN disposition = 'Set Appointment' THEN 1 END)   AS appts_set
            FROM contact_log
            WHERE agent_id    = %s
              AND store_id    = %s
              AND is_auto     = FALSE
              AND logged_at  >= DATE_TRUNC('week', CURRENT_DATE)
            """,
            (agent_id, store_id),
        )
        week_agent = cur.fetchone()

        # Weekly totals — whole team
        cur.execute(
            """
            SELECT
                COUNT(*)                                                       AS total_calls,
                COUNT(CASE WHEN disposition = 'Set Appointment' THEN 1 END)   AS appts_set
            FROM contact_log
            WHERE store_id  = %s
              AND is_auto   = FALSE
              AND logged_at >= DATE_TRUNC('week', CURRENT_DATE)
            """,
            (store_id,),
        )
        week_team = cur.fetchone()

        # Monthly totals — agent
        cur.execute(
            """
            SELECT
                COUNT(*)                                                       AS total_calls,
                COUNT(CASE WHEN disposition = 'Set Appointment' THEN 1 END)   AS appts_set
            FROM contact_log
            WHERE agent_id  = %s
              AND store_id  = %s
              AND is_auto   = FALSE
              AND logged_at >= DATE_TRUNC('month', CURRENT_DATE)
            """,
            (agent_id, store_id),
        )
        month_agent = cur.fetchone()

        # Monthly totals — whole team
        cur.execute(
            """
            SELECT
                COUNT(*)                                                       AS total_calls,
                COUNT(CASE WHEN disposition = 'Set Appointment' THEN 1 END)   AS appts_set
            FROM contact_log
            WHERE store_id  = %s
              AND is_auto   = FALSE
              AND logged_at >= DATE_TRUNC('month', CURRENT_DATE)
            """,
            (store_id,),
        )
        month_team = cur.fetchone()

        # List progress bars — calls per list per agent vs team total today
        cur.execute(
            """
            SELECT
                ltc.list_type_id,
                ltc.list_code,
                ltc.list_name,
                ltc.priority_order,
                -- Total records on list (active, not suppressed)
                COUNT(DISTINCT r.record_id)                                    AS total_records,
                -- Team calls today on this list
                COUNT(DISTINCT CASE
                    WHEN cl.logged_at::DATE = CURRENT_DATE
                     AND cl.is_auto = FALSE
                    THEN cl.log_id END)                                        AS team_calls_today,
                -- This agent's calls today on this list
                COUNT(DISTINCT CASE
                    WHEN cl.agent_id = %s
                     AND cl.logged_at::DATE = CURRENT_DATE
                     AND cl.is_auto = FALSE
                    THEN cl.log_id END)                                        AS agent_calls_today,
                -- This agent's appts today on this list
                COUNT(DISTINCT CASE
                    WHEN cl.agent_id = %s
                     AND cl.disposition = 'Set Appointment'
                     AND cl.logged_at::DATE = CURRENT_DATE
                    THEN cl.log_id END)                                        AS agent_appts_today
            FROM list_type_config ltc
            LEFT JOIN record_list_membership rlm
                      ON ltc.list_type_id = rlm.list_type_id AND rlm.is_active = TRUE
            LEFT JOIN records r
                      ON rlm.record_id = r.record_id
                     AND r.store_id = %s
                     AND r.is_suppressed = FALSE
            LEFT JOIN contact_log cl
                      ON cl.list_type_id = ltc.list_type_id
                     AND cl.store_id = %s
            WHERE ltc.store_id  = %s
              AND ltc.is_active = TRUE
            GROUP BY 1, 2, 3, 4
            ORDER BY ltc.priority_order
            """,
            (agent_id, agent_id, store_id, store_id, store_id),
        )
        list_progress = cur.fetchall()

        # Per-list calls by every agent today (for stacked bar breakdown)
        cur.execute(
            """
            SELECT
                cl.list_type_id,
                cl.agent_id,
                a.first_name || ' ' || a.last_name  AS agent_name,
                COUNT(*)                             AS calls,
                COUNT(CASE WHEN cl.disposition = 'Set Appointment' THEN 1 END) AS appts
            FROM contact_log cl
            JOIN agents a ON cl.agent_id = a.agent_id
            WHERE cl.store_id       = %s
              AND cl.is_auto        = FALSE
              AND cl.logged_at::DATE = CURRENT_DATE
            GROUP BY 1, 2, 3
            ORDER BY 1, calls DESC
            """,
            (store_id,),
        )
        breakdown = cur.fetchall()

    return {
        "today": {
            "total_calls":   today["TOTAL_CALLS"],
            "appts_set":     today["APPTS_SET"],
            "outbound_calls": today["OUTBOUND_CALLS"],
            "team_avg_calls": team_today["AVG_CALLS"],
            "team_avg_appts": team_today["AVG_APPTS"],
        },
        "week": {
            "agent_calls":  week_agent["TOTAL_CALLS"],
            "agent_appts":  week_agent["APPTS_SET"],
            "team_calls":   week_team["TOTAL_CALLS"],
            "team_appts":   week_team["APPTS_SET"],
        },
        "month": {
            "agent_calls":  month_agent["TOTAL_CALLS"],
            "agent_appts":  month_agent["APPTS_SET"],
            "team_calls":   month_team["TOTAL_CALLS"],
            "team_appts":   month_team["APPTS_SET"],
        },
        "list_progress": list_progress,
        "rep_breakdown":  breakdown,
    }


# ── Manager dashboard ──────────────────────────────────────────────────────

@router.get("/manager")
def manager_dashboard(
    store_id: Optional[int] = Query(None, description="Filter by store. Omit for both stores."),
    agent: dict  = Depends(require_manager),
):
    """
    Manager view: per-list and per-rep breakdowns with alert logic.
    BDC manager can pass store_id=None to see both stores combined.
    Store lead must always see their own store only.
    """
    # Store leads are locked to their own store
    if agent["role"] == "lead":
        store_id = agent["store_id"]

    store_filter     = "AND cl.store_id = %s" if store_id else ""
    store_filter_r   = "AND r.store_id  = %s" if store_id else ""
    store_filter_ltc = "AND ltc.store_id = %s" if store_id else ""
    params_store     = (store_id,) if store_id else ()

    with get_cursor() as cur:

        # Top-line metrics
        cur.execute(
            f"""
            SELECT
                COUNT(*)                                                        AS total_calls,
                COUNT(CASE WHEN disposition = 'Set Appointment' THEN 1 END)    AS total_appts,
                COUNT(DISTINCT agent_id)                                        AS active_agents
            FROM contact_log
            WHERE is_auto          = FALSE
              AND logged_at::DATE  = CURRENT_DATE
              {store_filter}
            """,
            params_store,
        )
        topline = cur.fetchone()

        # Avg hours between attempts (all VINs, last 30 days)
        cur.execute(
            f"""
            WITH attempts AS (
                SELECT record_id, logged_at,
                       LAG(logged_at) OVER (
                           PARTITION BY record_id ORDER BY logged_at
                       ) AS prev
                FROM contact_log
                WHERE is_auto = FALSE
                  AND logged_at >= DATEADD('day', -30, CURRENT_DATE)
                  {store_filter}
            )
            SELECT ROUND(AVG(DATEDIFF('hour', prev, logged_at)), 1) AS avg_hrs
            FROM   attempts
            WHERE  prev IS NOT NULL
            """,
            params_store,
        )
        avg_hrs = cur.fetchone()

        # DNC added today
        cur.execute(
            f"""
            SELECT
                COUNT(*)                                                  AS total_dnc,
                COUNT(CASE WHEN reason ILIKE '%moved%'       THEN 1 END) AS moved,
                COUNT(CASE WHEN reason ILIKE '%longer%'      THEN 1 END) AS no_longer_owns,
                COUNT(CASE WHEN reason NOT ILIKE '%moved%'
                            AND reason NOT ILIKE '%longer%'  THEN 1 END) AS other_dnc
            FROM dnc
            WHERE is_active     = TRUE
              AND added_at::DATE = CURRENT_DATE
              {'AND store_id = %s' if store_id else ''}
            """,
            params_store,
        )
        dnc_today = cur.fetchone()

        # Per-list breakdown — calls and appts per rep today
        cur.execute(
            f"""
            SELECT
                ltc.list_type_id,
                ltc.list_code,
                ltc.list_name,
                ltc.priority_order,
                -- Total active records
                COUNT(DISTINCT r.record_id)                                     AS total_records,
                -- Contacted today (unique VINs)
                COUNT(DISTINCT CASE
                    WHEN cl.logged_at::DATE = CURRENT_DATE AND cl.is_auto = FALSE
                    THEN cl.record_id END)                                       AS contacted_today,
                -- Total calls today
                COUNT(DISTINCT CASE
                    WHEN cl.logged_at::DATE = CURRENT_DATE AND cl.is_auto = FALSE
                    THEN cl.log_id END)                                          AS calls_today,
                -- Appts today
                COUNT(DISTINCT CASE
                    WHEN cl.disposition = 'Set Appointment'
                     AND cl.logged_at::DATE = CURRENT_DATE
                    THEN cl.log_id END)                                          AS appts_today
            FROM list_type_config ltc
            LEFT JOIN record_list_membership rlm
                      ON ltc.list_type_id = rlm.list_type_id AND rlm.is_active = TRUE
            LEFT JOIN records r
                      ON rlm.record_id = r.record_id AND r.is_suppressed = FALSE
                      {store_filter_r}
            LEFT JOIN contact_log cl ON cl.list_type_id = ltc.list_type_id
                      {store_filter}
            WHERE ltc.is_active = TRUE
              {store_filter_ltc}
            GROUP BY 1, 2, 3, 4
            ORDER BY ltc.priority_order
            """,
            params_store + params_store + params_store,
        )
        by_list = cur.fetchall()

        # Per-rep per-list calls today (for by-list rep bars AND by-rep stacked bar)
        cur.execute(
            f"""
            SELECT
                cl.agent_id,
                a.first_name || ' ' || a.last_name  AS agent_name,
                cl.list_type_id,
                ltc.list_code,
                ltc.list_name,
                COUNT(*)                             AS calls,
                COUNT(CASE WHEN cl.disposition = 'Set Appointment'
                           THEN 1 END)              AS appts
            FROM contact_log cl
            JOIN agents a            ON cl.agent_id    = a.agent_id
            JOIN list_type_config ltc ON cl.list_type_id = ltc.list_type_id
            WHERE cl.is_auto         = FALSE
              AND cl.logged_at::DATE = CURRENT_DATE
              {store_filter}
            GROUP BY 1, 2, 3, 4, 5
            ORDER BY cl.agent_id, calls DESC
            """,
            params_store,
        )
        rep_list_breakdown = cur.fetchall()

        # Per-rep totals today (for by-rep card headers)
        cur.execute(
            f"""
            SELECT
                cl.agent_id,
                a.first_name || ' ' || a.last_name  AS agent_name,
                COUNT(*)                             AS total_calls,
                COUNT(CASE WHEN cl.disposition = 'Set Appointment'
                           THEN 1 END)              AS total_appts
            FROM contact_log cl
            JOIN agents a ON cl.agent_id = a.agent_id
            WHERE cl.is_auto         = FALSE
              AND cl.logged_at::DATE = CURRENT_DATE
              {store_filter}
            GROUP BY 1, 2
            ORDER BY total_calls DESC
            """,
            params_store,
        )
        rep_totals = cur.fetchall()

    # Alert logic — flag lists where completion % lags top list by >30 points
    if by_list:
        max_pct = max(
            (r["CONTACTED_TODAY"] / r["TOTAL_RECORDS"] * 100)
            if r["TOTAL_RECORDS"] else 0
            for r in by_list
        )
        for r in by_list:
            pct = (r["CONTACTED_TODAY"] / r["TOTAL_RECORDS"] * 100) if r["TOTAL_RECORDS"] else 0
            r["completion_pct"] = round(pct, 1)
            r["alert"] = pct < (max_pct - 30) and r["TOTAL_RECORDS"] > 0

    # Alert logic — flag reps with zero calls on any active list
    active_list_ids = {r["LIST_TYPE_ID"] for r in by_list if r["TOTAL_RECORDS"] > 0}
    rep_list_ids    = {}
    for r in rep_list_breakdown:
        rep_list_ids.setdefault(r["AGENT_ID"], set()).add(r["LIST_TYPE_ID"])

    for rep in rep_totals:
        touched   = rep_list_ids.get(rep["AGENT_ID"], set())
        missing   = active_list_ids - touched
        rep_pcts  = {}
        total_rep_calls = rep["TOTAL_CALLS"] or 1
        for r in rep_list_breakdown:
            if r["AGENT_ID"] == rep["AGENT_ID"]:
                rep_pcts[r["LIST_CODE"]] = round(r["CALLS"] / total_rep_calls * 100, 1)
        rep["missing_lists"] = list(missing)
        rep["list_pcts"]     = rep_pcts
        # Flag if >50% of effort on one list
        rep["skewed"] = any(v > 50 for v in rep_pcts.values())

    return {
        "topline": {
            "total_calls":    topline["TOTAL_CALLS"],
            "total_appts":    topline["TOTAL_APPTS"],
            "active_agents":  topline["ACTIVE_AGENTS"],
            "avg_hrs_between": avg_hrs["AVG_HRS"],
            "dnc_today":      dnc_today["TOTAL_DNC"],
            "dnc_moved":      dnc_today["MOVED"],
            "dnc_no_longer":  dnc_today["NO_LONGER_OWNS"],
        },
        "by_list":           by_list,
        "rep_list_breakdown": rep_list_breakdown,
        "rep_totals":        rep_totals,
    }
