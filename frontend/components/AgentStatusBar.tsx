"use client";

import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import api from "@/lib/api";
import { Phone, Calendar, CheckCircle, ChevronUp } from "lucide-react";

const LS_KEY = "bdc_statusbar_open";

interface AgentStats {
  today: { outbound_calls: number };
  month: { agent_calls: number; agent_appts: number };
  goals: { outbound_goal: number | null; appt_set_goal: number | null; appt_show_goal: number | null };
  show_rate: { showed: number; no_show: number };
  pace_pct: number;
  days_elapsed: number;
  days_in_month: number;
}

function Divider() {
  return <div className="w-px h-5 bg-gray-200 shrink-0" />;
}

function Chip({ value, label, color }: { value: string | number; label: string; color?: string }) {
  return (
    <div className="flex items-center gap-1">
      <span className={`text-sm font-bold ${color ?? "text-gray-900"}`}>{value}</span>
      <span className="text-xs text-gray-400">{label}</span>
    </div>
  );
}

export default function AgentStatusBar() {
  const { agent } = useAuth();
  const [stats, setStats] = useState<AgentStats | null>(null);
  const [open, setOpen] = useState(true);

  useEffect(() => {
    const stored = localStorage.getItem(LS_KEY);
    if (stored !== null) setOpen(stored === "1");
  }, []);

  useEffect(() => {
    if (!agent) return;
    const fetch = () =>
      api.get("/dashboard/agent").then((r) => setStats(r.data)).catch(() => {});
    fetch();
    const interval = setInterval(fetch, 3 * 60 * 1000);
    const onVisible = () => { if (!document.hidden) fetch(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(interval);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [agent]);

  if (!agent || !stats) return null;

  const { today, month, goals, show_rate, pace_pct, days_elapsed, days_in_month } = stats;
  const hasGoals = goals.outbound_goal || goals.appt_set_goal || goals.appt_show_goal;

  // ── Call pace ──────────────────────────────────────────────────────────
  // How many calls should have been made by today vs. how many actually have been.
  const callsExpected = goals.outbound_goal != null
    ? Math.round(goals.outbound_goal * (pace_pct / 100))
    : null;
  const callsBehind = callsExpected != null
    ? Math.max(0, callsExpected - month.agent_calls)
    : null;
  const callsAhead = callsExpected != null && callsBehind === 0
    ? Math.max(0, month.agent_calls - callsExpected)
    : null;

  // Daily call target — how many calls per day needed to hit monthly goal
  const dailyCallTarget = goals.outbound_goal != null
    ? Math.round(goals.outbound_goal / days_in_month)
    : null;

  // ── Appt pace ─────────────────────────────────────────────────────────
  // How many appts should have been set by today vs. actuals.
  const apptsExpected = goals.appt_set_goal != null
    ? Math.round(goals.appt_set_goal * (pace_pct / 100))
    : null;
  const apptsBehind = apptsExpected != null
    ? Math.max(0, apptsExpected - month.agent_appts)
    : null;
  const apptsToGoal = goals.appt_set_goal != null
    ? Math.max(0, goals.appt_set_goal - month.agent_appts)
    : null;

  // Daily appt target
  const dailyApptTarget = goals.appt_set_goal != null
    ? (goals.appt_set_goal / days_in_month).toFixed(1)
    : null;

  // ── Show rate ──────────────────────────────────────────────────────────
  const resolved = show_rate.showed + show_rate.no_show;
  const showPct  = resolved > 0 ? Math.round((show_rate.showed / resolved) * 100) : null;
  const showsToGoal = goals.appt_show_goal != null
    ? Math.max(0, goals.appt_show_goal - show_rate.showed)
    : null;

  // ── Strip color: based on monthly call pace ────────────────────────────
  const callPaceRatio = callsExpected ? month.agent_calls / callsExpected : 1;
  const stripColor =
    !hasGoals         ? "bg-blue-400" :
    callPaceRatio >= 0.95 ? "bg-green-500" :
    callPaceRatio >= 0.70 ? "bg-yellow-400" :
                            "bg-red-500";

  const toggle = () => {
    setOpen((prev) => {
      const next = !prev;
      localStorage.setItem(LS_KEY, next ? "1" : "0");
      return next;
    });
  };

  if (!open) {
    return (
      <div
        className={`w-full h-2 ${stripColor} cursor-pointer`}
        onClick={toggle}
        title="Click to expand status bar"
      />
    );
  }

  return (
    <div className="bg-white border-b border-gray-200 px-4 py-2">
      <div className="max-w-4xl mx-auto flex items-center gap-3 flex-wrap">

        {/* ── Calls ── */}
        <Chip value={today.outbound_calls} label="calls today" color="text-blue-600" />

        {dailyCallTarget != null && (
          <span className="text-xs text-gray-400">/ {dailyCallTarget} target</span>
        )}

        {callsExpected != null && (
          <>
            <Divider />
            <div className="flex items-center gap-1">
              <span className="text-xs text-gray-400">MTD:</span>
              <span className="text-sm font-bold text-gray-900">{month.agent_calls}</span>
              {callsBehind != null && callsBehind > 0 && (
                <span className="text-xs font-semibold text-red-500">— {callsBehind} behind pace</span>
              )}
              {callsAhead != null && callsAhead > 0 && (
                <span className="text-xs font-semibold text-green-600">— {callsAhead} ahead</span>
              )}
              {callsBehind === 0 && callsAhead === 0 && (
                <span className="text-xs text-green-600">— on pace</span>
              )}
              {goals.outbound_goal != null && (
                <span className="text-xs text-gray-400">/ {goals.outbound_goal} goal</span>
              )}
            </div>
          </>
        )}

        {/* ── Appts ── */}
        <Divider />
        <div className="flex items-center gap-1.5">
          <Calendar size={13} className="text-green-500 shrink-0" />
          <span className="text-sm font-bold text-gray-900">{month.agent_appts}</span>
          <span className="text-xs text-gray-400">appts set</span>
          {dailyApptTarget != null && (
            <span className="text-xs text-gray-400">· {dailyApptTarget}/day needed</span>
          )}
          {apptsBehind != null && apptsBehind > 0 && (
            <span className="text-xs font-semibold text-red-500">· {apptsBehind} behind pace</span>
          )}
          {apptsToGoal != null && (
            <span className={`text-xs font-medium ${apptsToGoal === 0 ? "text-green-600" : "text-gray-500"}`}>
              · {apptsToGoal === 0 ? "goal reached" : `${apptsToGoal} to goal`}
            </span>
          )}
        </div>

        {/* ── Shows ── */}
        <Divider />
        <div className="flex items-center gap-1.5">
          <CheckCircle size={13} className="text-purple-500 shrink-0" />
          <span className="text-sm font-bold text-gray-900">{show_rate.showed}</span>
          <span className="text-xs text-gray-400">shown</span>
          {showsToGoal != null && (
            <span className={`text-xs font-medium ${showsToGoal === 0 ? "text-green-600" : "text-gray-500"}`}>
              · {showsToGoal === 0 ? "goal reached" : `${showsToGoal} to go`}
            </span>
          )}
          {showPct != null && (
            <span className={`text-xs font-bold ml-0.5 ${showPct >= 70 ? "text-green-600" : showPct >= 50 ? "text-yellow-600" : "text-red-600"}`}>
              · {showPct}%
            </span>
          )}
        </div>

        {/* Collapse */}
        <button onClick={toggle} className="ml-auto text-gray-300 hover:text-gray-500 shrink-0" title="Collapse">
          <ChevronUp size={15} />
        </button>

      </div>

      {/* No goals set hint */}
      {!hasGoals && (
        <p className="max-w-4xl mx-auto text-xs text-gray-400 mt-0.5">
          Ask a manager to set your monthly goals to see pace tracking.
        </p>
      )}
    </div>
  );
}
