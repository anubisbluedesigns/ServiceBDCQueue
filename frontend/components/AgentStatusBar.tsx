"use client";

import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import api from "@/lib/api";
import { Phone, Calendar, CheckCircle, ChevronUp } from "lucide-react";

const LS_KEY = "bdc_statusbar_open";

interface AgentStats {
  today: { outbound_calls: number; appts_set: number };
  month: { agent_calls: number; agent_appts: number };
  goals: { outbound_goal: number | null; appt_set_goal: number | null; appt_show_goal: number | null };
  show_rate: { showed: number; no_show: number };
  days_elapsed: number;
  days_in_month: number;
}

function Divider() {
  return <div className="w-px h-5 bg-gray-200 shrink-0" />;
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
    api.get("/dashboard/agent").then((r) => setStats(r.data)).catch(() => {});
  }, [agent]);

  if (!agent || !stats) return null;

  const { today, month, goals, show_rate, days_in_month } = stats;

  const dailyCallTarget = goals.outbound_goal
    ? Math.round(goals.outbound_goal / days_in_month)
    : null;
  const callsToGo = dailyCallTarget !== null
    ? Math.max(0, dailyCallTarget - today.outbound_calls)
    : null;

  const apptsToGoal = goals.appt_set_goal !== null
    ? Math.max(0, goals.appt_set_goal - month.agent_appts)
    : null;

  const resolved = show_rate.showed + show_rate.no_show;
  const showPct = resolved > 0 ? Math.round((show_rate.showed / resolved) * 100) : null;
  const showsToGoal = goals.appt_show_goal !== null
    ? Math.max(0, goals.appt_show_goal - show_rate.showed)
    : null;

  const callPacePct = dailyCallTarget ? (today.outbound_calls / dailyCallTarget) * 100 : 100;
  const stripColor =
    callPacePct >= 90 ? "bg-green-500" : callPacePct >= 60 ? "bg-yellow-400" : "bg-red-500";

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

        {/* Calls today */}
        <div className="flex items-center gap-1.5">
          <Phone size={13} className="text-blue-500 shrink-0" />
          <span className="text-sm font-bold text-gray-900">{today.outbound_calls}</span>
          <span className="text-xs text-gray-400">calls today</span>
        </div>

        {/* Min calls to go */}
        {callsToGo !== null && (
          <>
            <Divider />
            <div className="flex items-center gap-1.5">
              <span className={`text-sm font-bold ${callsToGo === 0 ? "text-green-600" : "text-orange-500"}`}>
                {callsToGo === 0 ? "✓" : callsToGo}
              </span>
              <span className="text-xs text-gray-400">
                {callsToGo === 0 ? "daily target hit" : "min calls to go"}
              </span>
            </div>
          </>
        )}

        <Divider />

        {/* Appts set */}
        <div className="flex items-center gap-1.5">
          <Calendar size={13} className="text-green-500 shrink-0" />
          <span className="text-sm font-bold text-gray-900">{month.agent_appts}</span>
          <span className="text-xs text-gray-400">appts set</span>
          {apptsToGoal !== null && (
            <span className={`text-xs font-medium ${apptsToGoal === 0 ? "text-green-600" : "text-gray-500"}`}>
              · {apptsToGoal === 0 ? "goal reached" : `${apptsToGoal} to goal`}
            </span>
          )}
        </div>

        <Divider />

        {/* Shows */}
        <div className="flex items-center gap-1.5">
          <CheckCircle size={13} className="text-purple-500 shrink-0" />
          <span className="text-sm font-bold text-gray-900">{show_rate.showed}</span>
          <span className="text-xs text-gray-400">shown</span>
          {showsToGoal !== null && (
            <span className={`text-xs font-medium ${showsToGoal === 0 ? "text-green-600" : "text-gray-500"}`}>
              · {showsToGoal === 0 ? "goal reached" : `${showsToGoal} to go`}
            </span>
          )}
          {showPct !== null && (
            <span className={`text-xs font-bold ml-0.5 ${showPct >= 70 ? "text-green-600" : showPct >= 50 ? "text-yellow-600" : "text-red-600"}`}>
              · {showPct}%
            </span>
          )}
        </div>

        {/* Collapse toggle */}
        <button onClick={toggle} className="ml-auto text-gray-300 hover:text-gray-500 shrink-0" title="Collapse">
          <ChevronUp size={15} />
        </button>

      </div>
    </div>
  );
}
