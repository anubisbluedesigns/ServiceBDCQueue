from fastapi import APIRouter, Depends, Query
from typing import Optional
from datetime import date, timedelta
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
                COUNT(*)                                                              AS total_calls,
                COUNT(CASE WHEN disposition = 'Set Appointment'      THEN 1 END)     AS appts_set,
                COUNT(CASE WHEN call_direction = 'outbound'          THEN 1 END)     AS outbound_calls,
                COUNT(CASE WHEN call_direction = 'inbound'           THEN 1 END)     AS inbound_calls,
                COUNT(CASE WHEN call_direction = 'inbound'
                            AND disposition   = 'Set Appointment'    THEN 1 END)     AS inbound_appts
            FROM contact_log
            WHERE agent_id  = %s
              AND store_id  = %s
              AND is_auto   = FALSE
              AND logged_at::DATE = CURRENT_DATE
              AND (is_primary_log = TRUE OR is_primary_log IS NULL)
            """,
            (agent_id, store_id),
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
              AND (is_primary_log = TRUE OR is_primary_log IS NULL)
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
              AND (is_primary_log = TRUE OR is_primary_log IS NULL)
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
              AND (is_primary_log = TRUE OR is_primary_log IS NULL)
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
              AND (is_primary_log = TRUE OR is_primary_log IS NULL)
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
              AND (is_primary_log = TRUE OR is_primary_log IS NULL)
            """,
            (store_id,),
        )
        month_team = cur.fetchone()

        # Recommendation items today (excluding non-service entries)
        cur.execute(
            """
            WITH rec_items AS (
                SELECT TRIM(UNNEST(string_to_array(
                    SPLIT_PART(notes, 'Recommendations: ', 2), ','
                ))) AS item
                FROM contact_log
                WHERE agent_id = %s
                  AND store_id = %s
                  AND is_auto  = FALSE
                  AND logged_at::DATE = CURRENT_DATE
                  AND notes ILIKE 'Recommendations:%%'
                  AND (is_primary_log = TRUE OR is_primary_log IS NULL)
            )
            SELECT COUNT(*) AS recs_today
            FROM rec_items
            WHERE item NOT ILIKE 'Declined All%%'
              AND item NOT ILIKE 'Left Message%%'
              AND item NOT ILIKE 'Deferred Services%%'
              AND item != ''
            """,
            (agent_id, store_id),
        )
        recs_today = cur.fetchone()["recs_today"]

        # Recommendation items MTD
        cur.execute(
            """
            WITH rec_items AS (
                SELECT TRIM(UNNEST(string_to_array(
                    SPLIT_PART(notes, 'Recommendations: ', 2), ','
                ))) AS item
                FROM contact_log
                WHERE agent_id = %s
                  AND store_id = %s
                  AND is_auto  = FALSE
                  AND logged_at >= DATE_TRUNC('month', CURRENT_DATE)
                  AND notes ILIKE 'Recommendations:%%'
                  AND (is_primary_log = TRUE OR is_primary_log IS NULL)
            )
            SELECT COUNT(*) AS recs_month
            FROM rec_items
            WHERE item NOT ILIKE 'Declined All%%'
              AND item NOT ILIKE 'Left Message%%'
              AND item NOT ILIKE 'Deferred Services%%'
              AND item != ''
            """,
            (agent_id, store_id),
        )
        recs_month = cur.fetchone()["recs_month"]

        # List progress bars — pre-aggregate each table separately to avoid cross-join explosion
        cur.execute(
            """
            WITH record_counts AS (
                SELECT rlm.list_type_id, COUNT(DISTINCT r.record_id) AS total_records
                FROM record_list_membership rlm
                JOIN records r ON rlm.record_id = r.record_id
                WHERE rlm.is_active = TRUE
                  AND r.store_id = %s
                  AND r.is_suppressed = FALSE
                GROUP BY rlm.list_type_id
            ),
            call_counts AS (
                SELECT
                    list_type_id,
                    COUNT(*)                                                              AS team_calls_today,
                    COUNT(CASE WHEN agent_id = %s                          THEN 1 END)   AS agent_calls_today,
                    COUNT(CASE WHEN agent_id = %s
                                AND disposition = 'Set Appointment'        THEN 1 END)   AS agent_appts_today
                FROM contact_log
                WHERE store_id       = %s
                  AND is_auto        = FALSE
                  AND logged_at::DATE = CURRENT_DATE
                GROUP BY list_type_id
            )
            SELECT
                ltc.list_type_id,
                ltc.list_code,
                ltc.list_name,
                ltc.priority_order,
                COALESCE(rc.total_records, 0)      AS total_records,
                COALESCE(cc.team_calls_today, 0)   AS team_calls_today,
                COALESCE(cc.agent_calls_today, 0)  AS agent_calls_today,
                COALESCE(cc.agent_appts_today, 0)  AS agent_appts_today
            FROM list_type_config ltc
            LEFT JOIN record_counts rc ON ltc.list_type_id = rc.list_type_id
            LEFT JOIN call_counts   cc ON ltc.list_type_id = cc.list_type_id
            WHERE ltc.store_id  = %s
              AND ltc.is_active = TRUE
            ORDER BY ltc.priority_order
            """,
            (store_id, agent_id, agent_id, store_id, store_id),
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

        # Per-agent goals for this month
        cur.execute(
            """
            SELECT outbound_goal, appt_set_goal, appt_show_goal
            FROM goals
            WHERE store_id  = %s
              AND goal_month = DATE_TRUNC('month', CURRENT_DATE)::DATE
              AND agent_id  = %s
            """,
            (store_id, agent_id),
        )
        goals_row = cur.fetchone()
        if not goals_row:
            cur.execute(
                """
                SELECT outbound_goal, appt_set_goal, appt_show_goal
                FROM goals
                WHERE store_id  = %s
                  AND goal_month = DATE_TRUNC('month', CURRENT_DATE)::DATE
                  AND agent_id  IS NULL
                """,
                (store_id,),
            )
            goals_row = cur.fetchone()

        # Show rate this month
        cur.execute(
            """
            SELECT
                COUNT(CASE WHEN show_status = 'Showed'  THEN 1 END) AS showed,
                COUNT(CASE WHEN show_status = 'No-Show' THEN 1 END) AS no_show
            FROM appointments
            WHERE store_id   = %s
              AND created_at >= DATE_TRUNC('month', CURRENT_DATE)
            """,
            (store_id,),
        )
        show_row = cur.fetchone()

        # Days elapsed this month for pace calculation
        cur.execute(
            """
            SELECT
                (CURRENT_DATE - DATE_TRUNC('month', CURRENT_DATE)::DATE) + 1 AS days_elapsed,
                EXTRACT(day FROM (DATE_TRUNC('month', CURRENT_DATE) + interval '1 month' - interval '1 day'))::INTEGER AS days_in_month
            """
        )
        pace_row = cur.fetchone()

    goals = {
        "outbound_goal":  goals_row["outbound_goal"]  if goals_row else None,
        "appt_set_goal":  goals_row["appt_set_goal"]  if goals_row else None,
        "appt_show_goal": goals_row["appt_show_goal"] if goals_row else None,
    }
    days_elapsed  = pace_row["days_elapsed"]
    days_in_month = pace_row["days_in_month"]
    pace_pct      = round(days_elapsed / days_in_month * 100, 1) if days_in_month else 0

    return {
        "today": {
            "total_calls":    today["total_calls"],
            "appts_set":      today["appts_set"],
            "outbound_calls": today["outbound_calls"],
            "inbound_calls":  today["inbound_calls"],
            "inbound_appts":  today["inbound_appts"],
            "team_avg_calls": team_today["avg_calls"],
            "team_avg_appts": team_today["avg_appts"],
            "recs":           recs_today,
        },
        "week": {
            "agent_calls":  week_agent["total_calls"],
            "agent_appts":  week_agent["appts_set"],
            "team_calls":   week_team["total_calls"],
            "team_appts":   week_team["appts_set"],
        },
        "month": {
            "agent_calls":  month_agent["total_calls"],
            "agent_appts":  month_agent["appts_set"],
            "team_calls":   month_team["total_calls"],
            "team_appts":   month_team["appts_set"],
            "recs":         recs_month,
        },
        "goals":      goals,
        "pace_pct":   pace_pct,
        "days_elapsed":  days_elapsed,
        "days_in_month": days_in_month,
        "show_rate": {
            "showed":  show_row["showed"],
            "no_show": show_row["no_show"],
        },
        "list_progress": list_progress,
        "rep_breakdown":  breakdown,
    }


# ── Manager dashboard ──────────────────────────────────────────────────────

@router.get("/manager")
def manager_dashboard(
    store_id:  Optional[int] = Query(None, description="Filter by store. Omit for both stores."),
    date_from: Optional[str] = Query(None, description="YYYY-MM-DD start of range (default: first of current month)"),
    date_to:   Optional[str] = Query(None, description="YYYY-MM-DD end of range (default: today)"),
    agent: dict = Depends(require_manager),
):
    """
    Manager view: per-list and per-rep breakdowns with alert logic.
    """
    if agent["role"] == "lead":
        store_id = agent["store_id"]

    today = date.today()
    d_from = date.fromisoformat(date_from) if date_from else today.replace(day=1)
    d_to   = date.fromisoformat(date_to)   if date_to   else today
    is_current_month = (d_from == today.replace(day=1) and d_to == today)

    store_filter      = "AND cl.store_id = %s" if store_id else ""
    store_filter_bare = "AND store_id = %s"    if store_id else ""
    store_filter_r    = "AND r.store_id  = %s" if store_id else ""
    store_filter_ltc  = "AND ltc.store_id = %s" if store_id else ""
    params_store      = (store_id,) if store_id else ()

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
              AND logged_at::DATE BETWEEN %s AND %s
              AND (is_primary_log = TRUE OR is_primary_log IS NULL)
              {store_filter_bare}
            """,
            (d_from, d_to) + params_store,
        )
        topline = cur.fetchone()

        # Avg hours between calls on any record within the selected range
        cur.execute(
            f"""
            WITH attempts AS (
                SELECT record_id, logged_at,
                       LAG(logged_at) OVER (
                           PARTITION BY record_id ORDER BY logged_at
                       ) AS prev
                FROM contact_log
                WHERE is_auto = FALSE
                  AND logged_at::DATE BETWEEN %s AND %s
                  {store_filter_bare}
            )
            SELECT ROUND(AVG(EXTRACT(epoch FROM (logged_at - prev)) / 60.0) / 60.0, 1) AS avg_hrs
            FROM   attempts
            WHERE  prev IS NOT NULL
            """,
            (d_from, d_to) + params_store,
        )
        avg_hrs = cur.fetchone()

        # DNC added in range
        cur.execute(
            f"""
            SELECT
                COUNT(*)                                                    AS total_dnc,
                COUNT(CASE WHEN reason ILIKE '%%moved%%'       THEN 1 END) AS moved,
                COUNT(CASE WHEN reason ILIKE '%%longer%%'      THEN 1 END) AS no_longer_owns,
                COUNT(CASE WHEN reason NOT ILIKE '%%moved%%'
                            AND reason NOT ILIKE '%%longer%%'  THEN 1 END) AS other_dnc
            FROM dnc
            WHERE is_active          = TRUE
              AND added_at::DATE BETWEEN %s AND %s
              {'AND store_id = %s' if store_id else ''}
            """,
            (d_from, d_to) + params_store,
        )
        dnc_today = cur.fetchone()

        # Per-list breakdown — use CTEs to pre-aggregate before joining
        # so we never cross-join the full contact_log history against records
        store_filter_r_bare   = "AND r.store_id  = %s" if store_id else ""
        cur.execute(
            f"""
            WITH record_counts AS (
                SELECT rlm.list_type_id, COUNT(DISTINCT r.record_id) AS total_records
                FROM record_list_membership rlm
                JOIN records r ON rlm.record_id = r.record_id
                WHERE rlm.is_active    = TRUE
                  AND r.is_suppressed  = FALSE
                  {store_filter_r_bare}
                GROUP BY rlm.list_type_id
            ),
            call_counts AS (
                SELECT
                    list_type_id,
                    COUNT(DISTINCT record_id)                                        AS contacted,
                    COUNT(*)                                                         AS calls,
                    COUNT(CASE WHEN disposition = 'Set Appointment' THEN 1 END)      AS appts
                FROM contact_log
                WHERE is_auto          = FALSE
                  AND logged_at::DATE BETWEEN %s AND %s
                  {store_filter_bare}
                GROUP BY list_type_id
            )
            SELECT
                ltc.list_type_id,
                ltc.list_code,
                ltc.list_name,
                ltc.priority_order,
                ltc.store_id,
                s.store_name,
                COALESCE(rc.total_records, 0)  AS total_records,
                COALESCE(cc.contacted, 0)      AS contacted_today,
                COALESCE(cc.calls, 0)          AS calls_today,
                COALESCE(cc.appts, 0)          AS appts_today
            FROM list_type_config ltc
            JOIN stores s ON s.store_id = ltc.store_id
            LEFT JOIN record_counts rc ON ltc.list_type_id = rc.list_type_id
            LEFT JOIN call_counts   cc ON ltc.list_type_id = cc.list_type_id
            WHERE ltc.is_active = TRUE
              {store_filter_ltc}
            ORDER BY ltc.store_id, ltc.priority_order
            """,
            params_store + (d_from, d_to) + params_store + params_store,
        )
        by_list = cur.fetchall()

        # Per-rep per-list calls (for stacked bar breakdown)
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
              AND cl.logged_at::DATE BETWEEN %s AND %s
              {store_filter}
            GROUP BY 1, 2, 3, 4, 5
            ORDER BY cl.agent_id, calls DESC
            """,
            (d_from, d_to) + params_store,
        )
        rep_list_breakdown = cur.fetchall()

        # Per-rep totals for range
        cur.execute(
            f"""
            SELECT
                cl.agent_id,
                a.first_name || ' ' || a.last_name   AS agent_name,
                COUNT(*)                              AS total_calls,
                COUNT(CASE WHEN cl.disposition = 'Set Appointment'       THEN 1 END) AS total_appts,
                COUNT(CASE WHEN cl.call_direction = 'outbound'           THEN 1 END) AS outbound_calls,
                COUNT(CASE WHEN cl.call_direction = 'inbound'            THEN 1 END) AS inbound_calls,
                COUNT(CASE WHEN cl.call_direction = 'inbound'
                            AND cl.disposition   = 'Set Appointment'     THEN 1 END) AS inbound_appts,
                COUNT(CASE WHEN cl.call_direction = 'callback'           THEN 1 END) AS callback_calls
            FROM contact_log cl
            JOIN agents a ON cl.agent_id = a.agent_id
            WHERE cl.is_auto         = FALSE
              AND cl.logged_at::DATE BETWEEN %s AND %s
              AND (cl.is_primary_log = TRUE OR cl.is_primary_log IS NULL)
              {store_filter}
            GROUP BY 1, 2
            ORDER BY total_calls DESC
            """,
            (d_from, d_to) + params_store,
        )
        rep_totals = cur.fetchall()

        # Per-agent goals this month
        cur.execute(
            f"""
            SELECT agent_id, outbound_goal, appt_set_goal, appt_show_goal
            FROM goals
            WHERE goal_month = DATE_TRUNC('month', CURRENT_DATE)::DATE
              AND agent_id IS NOT NULL
              {'AND store_id = %s' if store_id else ''}
            """,
            params_store,
        )
        agent_goals = {r["agent_id"]: dict(r) for r in cur.fetchall()}

        # All active agents for this store
        cur.execute(
            f"""
            SELECT agent_id, first_name || ' ' || last_name AS agent_name, role
            FROM agents
            WHERE is_active = TRUE
              {'AND store_id = %s' if store_id else ''}
            ORDER BY role, first_name
            """,
            params_store,
        )
        all_agents = [dict(r) for r in cur.fetchall()]

        # Monthly goals
        cur.execute(
            f"""
            SELECT outbound_goal, appt_set_goal, appt_show_goal
            FROM goals
            WHERE goal_month = DATE_TRUNC('month', CURRENT_DATE)::DATE
              {'AND store_id = %s' if store_id else ''}
            """,
            params_store,
        )
        goals_row = cur.fetchone()

        # Show rate for range
        cur.execute(
            f"""
            SELECT
                COUNT(CASE WHEN show_status = 'Showed'  THEN 1 END) AS showed,
                COUNT(CASE WHEN show_status = 'No-Show' THEN 1 END) AS no_show,
                COUNT(CASE WHEN show_status = 'Pending' THEN 1 END) AS pending
            FROM appointments
            WHERE created_at::DATE BETWEEN %s AND %s
              {'AND store_id = %s' if store_id else ''}
            """,
            (d_from, d_to) + params_store,
        )
        show_row = cur.fetchone()

        # Appt set/show breakdown by type for range
        cur.execute(
            f"""
            SELECT
                COALESCE(appt_type, 'Unknown')                             AS appt_type,
                COUNT(*)                                                    AS total_set,
                COUNT(CASE WHEN show_status = 'Showed'  THEN 1 END)        AS showed,
                COUNT(CASE WHEN show_status = 'No-Show' THEN 1 END)        AS no_show,
                COUNT(CASE WHEN show_status = 'Pending' THEN 1 END)        AS pending
            FROM appointments
            WHERE created_at::DATE BETWEEN %s AND %s
              {'AND store_id = %s' if store_id else ''}
            GROUP BY 1
            ORDER BY total_set DESC
            """,
            (d_from, d_to) + params_store,
        )
        by_type = cur.fetchall()

        # Rolling 12-month trend
        cur.execute(
            f"""
            SELECT
                DATE_TRUNC('month', cl.logged_at)::DATE  AS month,
                COUNT(*)                                  AS total_calls,
                COUNT(CASE WHEN cl.disposition = 'Set Appointment' THEN 1 END) AS appts_set,
                COUNT(CASE WHEN a.show_status  = 'Showed'          THEN 1 END) AS appts_showed
            FROM contact_log cl
            LEFT JOIN appointments a ON a.log_id = cl.log_id
            WHERE cl.is_auto    = FALSE
              AND cl.logged_at >= DATE_TRUNC('month', CURRENT_DATE) - interval '11 months'
              AND (cl.is_primary_log = TRUE OR cl.is_primary_log IS NULL)
              {store_filter}
            GROUP BY 1
            ORDER BY 1
            """,
            params_store,
        )
        trend = cur.fetchall()

        # Days elapsed for pace
        cur.execute(
            """
            SELECT
                (CURRENT_DATE - DATE_TRUNC('month', CURRENT_DATE)::DATE) + 1 AS days_elapsed,
                EXTRACT(day FROM (DATE_TRUNC('month', CURRENT_DATE) + interval '1 month' - interval '1 day'))::INTEGER AS days_in_month
            """
        )
        pace_row = cur.fetchone()

    # Alert logic — flag lists where completion % lags top list by >30 points
    if by_list:
        max_pct = max(
            (r["contacted_today"] / r["total_records"] * 100)
            if r["total_records"] else 0
            for r in by_list
        )
        for r in by_list:
            pct = (r["contacted_today"] / r["total_records"] * 100) if r["total_records"] else 0
            r["completion_pct"] = round(pct, 1)
            r["alert"] = pct < (max_pct - 30) and r["total_records"] > 0

    # Alert logic — flag reps with zero calls on any active list
    active_list_ids = {r["list_type_id"] for r in by_list if r["total_records"] > 0}
    rep_list_ids    = {}
    for r in rep_list_breakdown:
        rep_list_ids.setdefault(r["agent_id"], set()).add(r["list_type_id"])

    for rep in rep_totals:
        touched   = rep_list_ids.get(rep["agent_id"], set())
        missing   = active_list_ids - touched
        rep_pcts  = {}
        total_rep_calls = rep["total_calls"] or 1
        for r in rep_list_breakdown:
            if r["agent_id"] == rep["agent_id"]:
                rep_pcts[r["list_code"]] = round(r["calls"] / total_rep_calls * 100, 1)
        rep["missing_lists"] = list(missing)
        rep["list_pcts"]     = rep_pcts
        rep["skewed"] = any(v > 50 for v in rep_pcts.values())

    days_elapsed  = pace_row["days_elapsed"]
    days_in_month = pace_row["days_in_month"]
    pace_pct      = round(days_elapsed / days_in_month * 100, 1) if (days_in_month and is_current_month) else None

    return {
        "date_from":        d_from.isoformat(),
        "date_to":          d_to.isoformat(),
        "is_current_month": is_current_month,
        "topline": {
            "total_calls":     topline["total_calls"],
            "total_appts":     topline["total_appts"],
            "active_agents":   topline["active_agents"],
            "avg_hrs_between": avg_hrs["avg_hrs"],
            "dnc_today":       dnc_today["total_dnc"],
            "dnc_moved":       dnc_today["moved"],
            "dnc_no_longer":   dnc_today["no_longer_owns"],
        },
        "goals": {
            "outbound_goal":  goals_row["outbound_goal"]  if goals_row else None,
            "appt_set_goal":  goals_row["appt_set_goal"]  if goals_row else None,
            "appt_show_goal": goals_row["appt_show_goal"] if goals_row else None,
        },
        "show_rate": {
            "showed":  show_row["showed"],
            "no_show": show_row["no_show"],
            "pending": show_row["pending"],
        },
        "pace_pct":      pace_pct,
        "days_elapsed":  days_elapsed,
        "days_in_month": days_in_month,
        "trend":         [dict(r) for r in trend],
        "by_list":           by_list,
        "rep_list_breakdown": rep_list_breakdown,
        "rep_totals":        rep_totals,
        "agent_goals":       agent_goals,
        "all_agents":        all_agents,
        "by_type":           [dict(r) for r in by_type],
    }


# ── Rep detail drill-down ──────────────────────────────────────────────────

@router.get("/rep/{rep_agent_id}")
def rep_detail(
    rep_agent_id: int,
    date_from: Optional[str] = Query(None),
    date_to:   Optional[str] = Query(None),
    agent: dict = Depends(require_manager),
):
    """Drill-down stats for a single rep, used by manager rep card expansion."""
    store_id = agent["store_id"]
    today = date.today()
    d_from = date.fromisoformat(date_from) if date_from else today.replace(day=1)
    d_to   = date.fromisoformat(date_to)   if date_to   else today

    with get_cursor() as cur:
        # Disposition breakdown
        cur.execute(
            """
            SELECT disposition, COUNT(*) AS cnt
            FROM contact_log
            WHERE agent_id     = %s
              AND store_id     = %s
              AND is_auto      = FALSE
              AND logged_at::DATE BETWEEN %s AND %s
              AND (is_primary_log = TRUE OR is_primary_log IS NULL)
            GROUP BY 1
            ORDER BY cnt DESC
            """,
            (rep_agent_id, store_id, d_from, d_to),
        )
        dispositions = cur.fetchall()

        # Appts by type + show status
        cur.execute(
            """
            SELECT
                COALESCE(a.appt_type, 'Unknown')                  AS appt_type,
                COUNT(*)                                           AS total_set,
                COUNT(CASE WHEN a.show_status = 'Showed'  THEN 1 END) AS showed,
                COUNT(CASE WHEN a.show_status = 'No-Show' THEN 1 END) AS no_show,
                COUNT(CASE WHEN a.show_status = 'Pending' THEN 1 END) AS pending
            FROM appointments a
            JOIN contact_log cl ON a.log_id = cl.log_id
            WHERE cl.agent_id      = %s
              AND cl.store_id      = %s
              AND a.created_at::DATE BETWEEN %s AND %s
            GROUP BY 1
            ORDER BY total_set DESC
            """,
            (rep_agent_id, store_id, d_from, d_to),
        )
        appts_by_type = cur.fetchall()

        # Hourly call distribution
        cur.execute(
            """
            SELECT
                EXTRACT(hour FROM logged_at)::INTEGER  AS hour_of_day,
                COUNT(*)                               AS calls
            FROM contact_log
            WHERE agent_id     = %s
              AND store_id     = %s
              AND is_auto      = FALSE
              AND logged_at::DATE BETWEEN %s AND %s
              AND (is_primary_log = TRUE OR is_primary_log IS NULL)
            GROUP BY 1
            ORDER BY 1
            """,
            (rep_agent_id, store_id, d_from, d_to),
        )
        hourly = cur.fetchall()

    return {
        "agent_id":     rep_agent_id,
        "date_from":    d_from.isoformat(),
        "date_to":      d_to.isoformat(),
        "dispositions": [dict(r) for r in dispositions],
        "appts_by_type": [dict(r) for r in appts_by_type],
        "hourly":       [dict(r) for r in hourly],
    }
