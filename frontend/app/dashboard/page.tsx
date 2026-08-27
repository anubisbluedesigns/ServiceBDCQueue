"use client";

import { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import api from "@/lib/api";
import toast from "react-hot-toast";
import {
  ArrowLeft, TrendingUp, Phone, Calendar, CheckCircle, Target, Clock,
  ChevronDown, ChevronUp, ChevronRight,
} from "lucide-react";
import InboundCallModal from "@/components/InboundCallModal";
import AgentStatusBar from "@/components/AgentStatusBar";
import StoreSwitcher from "@/components/StoreSwitcher";

// ── Types ──────────────────────────────────────────────────────────────────

interface Goals {
  outbound_goal: number | null;
  appt_set_goal: number | null;
  appt_show_goal: number | null;
}

interface ShowRate { showed: number; no_show: number; pending?: number; }

interface AgentData {
  today: { total_calls: number; appts_set: number; outbound_calls: number; inbound_calls: number; inbound_appts: number; team_avg_calls: number; team_avg_appts: number };
  week:  { agent_calls: number; agent_appts: number; team_calls: number; team_appts: number };
  month: { agent_calls: number; agent_appts: number; team_calls: number; team_appts: number };
  goals: Goals;
  pace_pct: number;
  days_elapsed: number;
  days_in_month: number;
  show_rate: ShowRate;
}

interface RepTotals {
  AGENT_ID: number; AGENT_NAME: string;
  TOTAL_CALLS: number; TOTAL_APPTS: number;
  OUTBOUND_CALLS: number; INBOUND_CALLS: number; CALLBACK_CALLS: number; INBOUND_APPTS: number;
  skewed: boolean; missing_lists: number[]; list_pcts: Record<string, number>;
}

interface RepDetail {
  agent_id: number;
  dispositions: { DISPOSITION: string; CNT: number }[];
  appts_by_type: { APPT_TYPE: string; TOTAL_SET: number; SHOWED: number; NO_SHOW: number; PENDING: number }[];
  hourly: { HOUR_OF_DAY: number; CALLS: number }[];
}

interface ManagerData {
  date_from: string;
  date_to: string;
  is_current_month: boolean;
  topline: { total_calls: number; total_appts: number; active_agents: number; avg_hrs_between: number | null; dnc_today: number };
  goals: Goals;
  show_rate: ShowRate;
  pace_pct: number | null;
  days_elapsed: number;
  days_in_month: number;
  trend: { MONTH: string; TOTAL_CALLS: number; APPTS_SET: number; APPTS_SHOWED: number }[];
  rep_totals: RepTotals[];
  by_list: { LIST_TYPE_ID: number; LIST_NAME: string; LIST_CODE: string; STORE_ID: number; STORE_NAME: string; TOTAL_RECORDS: number; CONTACTED_TODAY: number; CALLS_TODAY: number; APPTS_TODAY: number; completion_pct: number; alert: boolean }[];
  by_type: { APPT_TYPE: string; TOTAL_SET: number; SHOWED: number; NO_SHOW: number; PENDING: number }[];
  agent_goals: Record<number, { OUTBOUND_GOAL: number | null; APPT_SET_GOAL: number | null; APPT_SHOW_GOAL: number | null }>;
  all_agents: { AGENT_ID: number; AGENT_NAME: string; ROLE: string }[];
}

type DatePreset = "today" | "week" | "month" | "custom";

const STORES = [
  { id: null,  label: "All Stores" },
  { id: 1,     label: "Subaru" },
  { id: 2,     label: "Chevy" },
];

// ── Helpers ────────────────────────────────────────────────────────────────

function fmtHours(hrs: number | null | undefined): string {
  if (hrs == null) return "—";
  if (hrs < 1) return `${Math.round(hrs * 60)}m`;
  return `${Math.floor(hrs)}h ${Math.round((hrs % 1) * 60)}m`;
}

function PaceBar({ label, value, goal, pacePct, unit = "" }: {
  label: string; value: number; goal: number | null; pacePct: number | null; unit?: string;
}) {
  if (!goal || pacePct == null) return null;
  const pct      = Math.min(Math.round((value / goal) * 100), 100);
  const behind   = pct < pacePct - 5;
  const barColor = behind ? "bg-red-500" : pct >= 100 ? "bg-green-500" : "bg-blue-500";
  const fmt = (n: number) => unit === "$" ? `$${n.toLocaleString()}` : n.toLocaleString();

  return (
    <div className="flex flex-col gap-1">
      <div className="flex justify-between text-xs">
        <span className="font-medium text-gray-700">{label}</span>
        <span className="text-gray-500">{fmt(value)} / {fmt(goal)} <span className={`font-bold ${behind ? "text-red-600" : "text-blue-600"}`}>{pct}%</span></span>
      </div>
      <div className="relative h-5 bg-gray-200 rounded-full overflow-hidden">
        <div className={`h-full rounded-full transition-all ${barColor}`} style={{ width: `${pct}%` }} />
        <div className="absolute top-0 bottom-0 w-0.5 bg-gray-700 opacity-60" style={{ left: `${Math.min(pacePct, 99)}%` }} />
      </div>
      {behind && (
        <p className="text-xs text-red-500">Behind pace by {Math.round((pacePct / 100 * goal) - value).toLocaleString()}</p>
      )}
    </div>
  );
}

function StatCard({ label, value, sub, color = "text-gray-900" }: {
  label: string; value: string | number; sub?: string; color?: string;
}) {
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4">
      <p className="text-xs text-gray-500 uppercase tracking-wider mb-1">{label}</p>
      <p className={`text-2xl font-bold ${color}`}>{value}</p>
      {sub && <p className="text-xs text-gray-400 mt-0.5">{sub}</p>}
    </div>
  );
}

function TrendChart({ trend }: { trend: ManagerData["trend"] }) {
  if (!trend?.length) return null;
  const maxCalls = Math.max(...trend.map((t) => t.total_calls), 1);

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4">
      <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-4">Rolling 12 Months</p>
      <div className="flex items-end gap-1 h-32">
        {trend.map((t) => {
          const callH = Math.round((t.total_calls / maxCalls) * 100);
          const apptH = Math.round((t.appts_set   / maxCalls) * 100);
          const mon   = new Date(t.month).toLocaleString("en-US", { month: "short" });
          return (
            <div key={t.month} className="flex-1 flex flex-col items-center gap-1">
              <div className="w-full flex items-end gap-0.5 h-24">
                <div className="flex-1 bg-blue-200 rounded-t" style={{ height: `${callH}%` }} title={`Calls: ${t.total_calls}`} />
                <div className="flex-1 bg-green-400 rounded-t" style={{ height: `${apptH}%` }} title={`Appts: ${t.appts_set}`} />
              </div>
              <p className="text-xs text-gray-400">{mon}</p>
            </div>
          );
        })}
      </div>
      <div className="flex gap-4 mt-2">
        <span className="flex items-center gap-1 text-xs text-gray-500"><span className="w-3 h-3 bg-blue-200 rounded-sm inline-block" /> Calls</span>
        <span className="flex items-center gap-1 text-xs text-gray-500"><span className="w-3 h-3 bg-green-400 rounded-sm inline-block" /> Appts Set</span>
      </div>
    </div>
  );
}

// ── Goal setter ────────────────────────────────────────────────────────────

function AgentGoalRow({ agentId, agentName, current, onSaved }: {
  agentId: number; agentName: string;
  current: { OUTBOUND_GOAL: number | null; APPT_SET_GOAL: number | null; APPT_SHOW_GOAL: number | null } | undefined;
  onSaved: () => void;
}) {
  const thisMonth = new Date().toISOString().slice(0, 7) + "-01";
  const [outbound, setOutbound] = useState(String(current?.outbound_goal ?? ""));
  const [apptSet,  setApptSet]  = useState(String(current?.appt_set_goal ?? ""));
  const [apptShow, setApptShow] = useState(String(current?.appt_show_goal ?? ""));
  const [saving, setSaving] = useState(false);

  const save = async () => {
    setSaving(true);
    try {
      await api.post("/appointments/goals", {
        goal_month:     thisMonth,
        agent_id:       agentId,
        outbound_goal:  outbound ? Number(outbound) : null,
        appt_set_goal:  apptSet  ? Number(apptSet)  : null,
        appt_show_goal: apptShow ? Number(apptShow) : null,
      });
      toast.success(`Goals saved for ${agentName}.`);
      onSaved();
    } catch {
      toast.error("Failed to save goals.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="grid grid-cols-5 gap-2 items-center py-2 border-t border-gray-100 first:border-0">
      <p className="text-sm font-medium text-gray-800">{agentName}</p>
      {[
        { val: outbound, set: setOutbound, placeholder: "Calls" },
        { val: apptSet,  set: setApptSet,  placeholder: "Appts Set" },
        { val: apptShow, set: setApptShow, placeholder: "Appts Show" },
      ].map(({ val, set, placeholder }) => (
        <input
          key={placeholder}
          type="number"
          value={val}
          onChange={(e) => set(e.target.value)}
          disabled={saving}
          placeholder={placeholder}
          className="border border-gray-300 rounded-md px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 w-full"
        />
      ))}
      <button
        onClick={save}
        disabled={saving}
        className="text-xs bg-blue-600 text-white rounded-md px-3 py-1.5 hover:bg-blue-700 disabled:opacity-50"
      >
        {saving ? "…" : "Save"}
      </button>
    </div>
  );
}

function GoalSetter({ storeId, current, agentGoals, allAgents, onSaved }: {
  storeId: number; current: Goals;
  agentGoals: ManagerData["agent_goals"];
  allAgents: ManagerData["all_agents"];
  onSaved: () => void;
}) {
  const bdcAgents = allAgents.filter((a) => ["agent", "lead"].includes(a.role));
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4">
      <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3 flex items-center gap-1">
        <Target size={13} /> Monthly Goals — {new Date().toLocaleString("en-US", { month: "long", year: "numeric" })}
      </p>
      <div className="grid grid-cols-5 gap-2 mb-1">
        <p className="text-xs text-gray-400">Agent</p>
        <p className="text-xs text-gray-400">Outbound Calls</p>
        <p className="text-xs text-gray-400">Appts Set</p>
        <p className="text-xs text-gray-400">Appts Show</p>
        <p className="text-xs text-gray-400"></p>
      </div>
      {bdcAgents.map((a) => (
        <AgentGoalRow
          key={a.agent_id}
          agentId={a.agent_id}
          agentName={a.agent_name}
          current={agentGoals[a.agent_id]}
          onSaved={onSaved}
        />
      ))}
      {bdcAgents.length === 0 && (
        <p className="text-sm text-gray-400 py-2">No active agents found.</p>
      )}
    </div>
  );
}

// ── Rep card with drill-down ───────────────────────────────────────────────

function RepCard({ rep, dateFrom, dateTo }: { rep: RepTotals; dateFrom: string; dateTo: string }) {
  const [expanded, setExpanded] = useState(false);
  const [detail, setDetail]     = useState<RepDetail | null>(null);
  const [loading, setLoading]   = useState(false);

  const toggle = async () => {
    const next = !expanded;
    setExpanded(next);
    if (next && !detail) {
      setLoading(true);
      try {
        const r = await api.get(`/dashboard/rep/${rep.agent_id}`, {
          params: { date_from: dateFrom, date_to: dateTo },
        });
        setDetail(r.data);
      } catch {
        toast.error("Failed to load rep detail.");
      } finally {
        setLoading(false);
      }
    }
  };

  return (
    <div className={`bg-white rounded-xl border p-4 ${rep.skewed ? "border-amber-300" : "border-gray-200"}`}>
      {/* Header row — clickable */}
      <button
        onClick={toggle}
        className="w-full flex items-center justify-between gap-2 text-left"
      >
        <div className="flex items-center gap-2 flex-wrap">
          <p className="font-semibold text-gray-900">{rep.agent_name}</p>
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-sm text-gray-600 font-medium">📤 {rep.outbound_calls ?? 0}</span>
            <span className="text-sm text-purple-600 font-medium">📞 {rep.inbound_calls ?? 0}</span>
            {(rep.callback_calls ?? 0) > 0 && (
              <span className="text-sm text-blue-600 font-medium">🔄 {rep.callback_calls}</span>
            )}
            <span className="text-sm text-green-600 font-medium">{rep.total_appts} appts</span>
            {(rep.inbound_appts ?? 0) > 0 && (
              <span className="text-xs bg-purple-100 text-purple-700 px-2 py-0.5 rounded-full">{rep.inbound_appts} inbound appts</span>
            )}
            {rep.skewed && <span className="text-xs bg-amber-100 text-amber-700 px-2 py-0.5 rounded-full">Skewed</span>}
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {rep.list_pcts && Object.keys(rep.list_pcts).length > 0 && (
            <div className="hidden sm:flex gap-1 flex-wrap">
              {Object.entries(rep.list_pcts).map(([code, pct]) => (
                <span key={code} className="text-xs bg-gray-100 text-gray-600 px-2 py-0.5 rounded-full">
                  {code} {pct}%
                </span>
              ))}
            </div>
          )}
          {expanded ? <ChevronUp size={16} className="text-gray-400" /> : <ChevronDown size={16} className="text-gray-400" />}
        </div>
      </button>

      {/* Expanded detail */}
      {expanded && (
        <div className="mt-4 pt-4 border-t border-gray-100">
          {loading && <p className="text-sm text-gray-400">Loading…</p>}
          {detail && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {/* Disposition breakdown */}
              {detail.dispositions.length > 0 && (
                <div>
                  <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">Dispositions</p>
                  <div className="flex flex-col gap-1">
                    {detail.dispositions.map((d) => (
                      <div key={d.disposition} className="flex justify-between text-sm">
                        <span className="text-gray-700">{d.disposition}</span>
                        <span className="font-medium text-gray-900">{d.cnt}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Appts by type */}
              {detail.appts_by_type.length > 0 && (
                <div>
                  <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">Appointments by Type</p>
                  <div className="grid grid-cols-4 gap-1 mb-1">
                    {["Type","Set","Showed","Rate"].map(h => (
                      <p key={h} className="text-xs text-gray-400">{h}</p>
                    ))}
                  </div>
                  {detail.appts_by_type.map((t) => {
                    const res = t.showed + t.no_show;
                    const rate = res > 0 ? Math.round(t.showed / res * 100) : null;
                    return (
                      <div key={t.appt_type} className="grid grid-cols-4 gap-1 py-1 border-t border-gray-50 text-sm">
                        <span className="text-gray-700">{t.appt_type}</span>
                        <span className="text-gray-900">{t.total_set}</span>
                        <span className="text-green-600">{t.showed}</span>
                        <span className={rate !== null ? (rate >= 70 ? "text-green-600 font-bold" : rate >= 50 ? "text-yellow-600 font-bold" : "text-red-600 font-bold") : "text-gray-400"}>
                          {rate !== null ? `${rate}%` : "—"}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function ListProgressCard({ l }: { l: ManagerData["by_list"][0] }) {
  return (
    <div className={`bg-white rounded-xl border p-4 ${l.alert ? "border-amber-300" : "border-gray-200"}`}>
      <div className="flex justify-between items-center mb-2">
        <p className="font-medium text-gray-900">{l.list_name}</p>
        <div className="flex items-center gap-3 text-sm">
          <span className="text-gray-500">{l.contacted_today}/{l.total_records} contacted</span>
          <span className="text-green-600 font-medium">{l.appts_today} appts</span>
          {l.alert && <span className="text-xs bg-amber-100 text-amber-700 px-2 py-0.5 rounded-full">Behind</span>}
        </div>
      </div>
      <div className="h-2 bg-gray-100 rounded-full overflow-hidden">
        <div
          className={`h-full rounded-full ${l.alert ? "bg-amber-400" : "bg-blue-500"}`}
          style={{ width: `${Math.min(l.completion_pct, 100)}%` }}
        />
      </div>
      <p className="text-xs text-gray-400 mt-1">{l.completion_pct}% contacted</p>
    </div>
  );
}

// ── Date range picker ──────────────────────────────────────────────────────

function DateRangePicker({ preset, onPreset, customFrom, customTo, onCustomFrom, onCustomTo }: {
  preset: DatePreset;
  onPreset: (p: DatePreset) => void;
  customFrom: string;
  customTo: string;
  onCustomFrom: (v: string) => void;
  onCustomTo: (v: string) => void;
}) {
  const presets: { key: DatePreset; label: string }[] = [
    { key: "today", label: "Today" },
    { key: "week",  label: "This Week" },
    { key: "month", label: "This Month" },
    { key: "custom",label: "Custom" },
  ];

  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="flex rounded-lg border border-gray-200 overflow-hidden">
        {presets.map(({ key, label }) => (
          <button
            key={key}
            onClick={() => onPreset(key)}
            className={`px-3 py-1.5 text-xs font-medium transition-colors ${
              preset === key
                ? "bg-blue-600 text-white"
                : "bg-white text-gray-600 hover:bg-gray-50"
            }`}
          >
            {label}
          </button>
        ))}
      </div>
      {preset === "custom" && (
        <div className="flex items-center gap-2">
          <input
            type="date"
            value={customFrom}
            onChange={(e) => onCustomFrom(e.target.value)}
            className="border border-gray-300 rounded-md px-2 py-1 text-xs"
          />
          <span className="text-xs text-gray-400">to</span>
          <input
            type="date"
            value={customTo}
            onChange={(e) => onCustomTo(e.target.value)}
            className="border border-gray-300 rounded-md px-2 py-1 text-xs"
          />
        </div>
      )}
    </div>
  );
}

// ── Main page ──────────────────────────────────────────────────────────────

export default function DashboardPage() {
  const { agent, isLoading } = useAuth();
  const router = useRouter();

  const isManager   = agent && ["manager", "asst_manager", "lead"].includes(agent.role);
  const canSetGoals = agent && ["manager", "asst_manager"].includes(agent.role);
  const canSeeAllStores = agent && ["manager", "asst_manager"].includes(agent.role);

  const [agentData,   setAgentData]   = useState<AgentData | null>(null);
  const [managerData, setManagerData] = useState<ManagerData | null>(null);
  const [loading, setLoading]         = useState(true);
  const [refreshing, setRefreshing]   = useState(false);
  const [showInbound, setShowInbound] = useState(false);

  // Date range state
  const todayStr     = new Date().toISOString().slice(0, 10);
  const monthStart   = todayStr.slice(0, 7) + "-01";
  const weekStartDate = (() => {
    const d = new Date();
    const day = d.getDay();
    const diff = day === 0 ? -6 : 1 - day;
    d.setDate(d.getDate() + diff);
    return d.toISOString().slice(0, 10);
  })();

  const [preset,     setPreset]     = useState<DatePreset>("month");
  const [customFrom, setCustomFrom] = useState(monthStart);
  const [customTo,   setCustomTo]   = useState(todayStr);
  const [storeFilter, setStoreFilter] = useState<number | null>(
    canSeeAllStores ? null : (agent?.store_id ?? null)
  );

  const activeDateFrom =
    preset === "today"  ? todayStr :
    preset === "week"   ? weekStartDate :
    preset === "month"  ? monthStart :
    customFrom;

  const activeDateTo =
    preset === "custom" ? customTo : todayStr;

  const fetchData = useCallback(async () => {
    const isInitial = !agentData;
    if (isInitial) setLoading(true); else setRefreshing(true);
    try {
      const agRes = await api.get("/dashboard/agent");
      setAgentData(agRes.data);
    } catch {
      toast.error("Failed to load agent stats.");
    }
    if (isManager) {
      try {
        const params: Record<string, string | number> = {
          date_from: activeDateFrom,
          date_to:   activeDateTo,
        };
        if (storeFilter !== null) params.store_id = storeFilter;
        const mgRes = await api.get("/dashboard/manager", { params });
        setManagerData(mgRes.data);
      } catch {
        toast.error("Failed to load manager stats.");
      }
    }
    setLoading(false);
    setRefreshing(false);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agent, activeDateFrom, activeDateTo, storeFilter]);

  useEffect(() => {
    if (!isLoading && !agent) router.replace("/login");
  }, [agent, isLoading, router]);

  useEffect(() => {
    if (agent) fetchData();
  }, [agent, fetchData]);

  if (isLoading || !agent || (loading && !agentData)) return (
    <div className="min-h-screen bg-gray-50 flex items-center justify-center text-gray-400">Loading…</div>
  );

  if (!agentData) return null;

  const d = agentData!;
  const showRate = d.show_rate && (d.show_rate.showed + d.show_rate.no_show) > 0
    ? Math.round(d.show_rate.showed / (d.show_rate.showed + d.show_rate.no_show) * 100)
    : null;

  const rangeLabel = preset === "today" ? "Today"
    : preset === "week"  ? "This Week"
    : preset === "month" ? "Month-to-Date"
    : `${activeDateFrom} – ${activeDateTo}`;

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b border-gray-200 px-4 py-3 flex items-center gap-3">
        <button onClick={() => router.back()} className="text-gray-400 hover:text-gray-700">
          <ArrowLeft size={20} />
        </button>
        <span className="font-bold text-gray-900">Dashboard</span>
        {refreshing && <span className="text-xs text-gray-400 animate-pulse">Updating…</span>}
        <StoreSwitcher />
      </header>

      <AgentStatusBar />

      <div className="max-w-4xl mx-auto px-4 py-6 flex flex-col gap-6">

        {/* ── Agent — My Stats ── */}
        <div>
          <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">My Stats — Today</p>
          <div className="grid grid-cols-4 gap-3">
            <StatCard label="Outbound Calls" value={d.today.outbound_calls}
              sub={`Team avg: ${d.today.team_avg_calls ?? 0}`} color="text-blue-600" />
            <StatCard label="Inbound Calls" value={d.today.inbound_calls ?? 0}
              sub={`${d.today.inbound_appts ?? 0} inbound appts`} color="text-purple-600" />
            <StatCard label="Appts Set" value={d.today.appts_set}
              sub={`Team avg: ${d.today.team_avg_appts ?? 0}`} color="text-green-600" />
            <StatCard label="Show Rate MTD" value={showRate !== null ? `${showRate}%` : "—"}
              sub={`${d.show_rate.showed} showed · ${d.show_rate.no_show} no-show`}
              color={showRate !== null ? (showRate >= 70 ? "text-green-600" : showRate >= 50 ? "text-yellow-600" : "text-red-600") : "text-gray-400"} />
          </div>
        </div>

        {/* ── Weekly / Monthly ── */}
        <div className="grid grid-cols-2 gap-3">
          <div className="bg-white rounded-xl border border-gray-200 p-4">
            <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3 flex items-center gap-1">
              <Phone size={13} /> This Week
            </p>
            <div className="grid grid-cols-2 gap-3">
              <div><p className="text-2xl font-bold text-blue-600">{d.week.agent_calls}</p><p className="text-xs text-gray-400">My Calls</p></div>
              <div><p className="text-2xl font-bold text-gray-500">{d.week.team_calls}</p><p className="text-xs text-gray-400">Team Calls</p></div>
              <div><p className="text-2xl font-bold text-green-600">{d.week.agent_appts}</p><p className="text-xs text-gray-400">My Appts</p></div>
              <div><p className="text-2xl font-bold text-gray-500">{d.week.team_appts}</p><p className="text-xs text-gray-400">Team Appts</p></div>
            </div>
          </div>
          <div className="bg-white rounded-xl border border-gray-200 p-4">
            <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3 flex items-center gap-1">
              <Calendar size={13} /> This Month
            </p>
            <div className="grid grid-cols-2 gap-3">
              <div><p className="text-2xl font-bold text-blue-600">{d.month.agent_calls}</p><p className="text-xs text-gray-400">My Calls</p></div>
              <div><p className="text-2xl font-bold text-gray-500">{d.month.team_calls}</p><p className="text-xs text-gray-400">Team Calls</p></div>
              <div><p className="text-2xl font-bold text-green-600">{d.month.agent_appts}</p><p className="text-xs text-gray-400">My Appts</p></div>
              <div><p className="text-2xl font-bold text-gray-500">{d.month.team_appts}</p><p className="text-xs text-gray-400">Team Appts</p></div>
            </div>
          </div>
        </div>

        {/* ── Pace bars ── */}
        {(d.goals.outbound_goal || d.goals.appt_set_goal || d.goals.appt_show_goal) && (
          <div className="bg-white rounded-xl border border-gray-200 p-4 flex flex-col gap-4">
            <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider flex items-center gap-1">
              <TrendingUp size={13} /> Month-to-Date Pace · {d.days_elapsed}/{d.days_in_month} days ({d.pace_pct}% of month)
            </p>
            <PaceBar label="Outbound Calls" value={d.month.team_calls} goal={d.goals.outbound_goal} pacePct={d.pace_pct} />
            <PaceBar label="Appointments Set" value={d.month.team_appts} goal={d.goals.appt_set_goal} pacePct={d.pace_pct} />
            <PaceBar label="Appointments Showed" value={d.show_rate.showed} goal={d.goals.appt_show_goal} pacePct={d.pace_pct} />
          </div>
        )}

        {/* ── Manager section ── */}
        {isManager && (
          <>
            {/* Controls: store tabs + date range */}
            <div className="flex flex-col gap-3">
              {/* Store tabs — only for managers who can see all stores */}
              {canSeeAllStores && (
                <div className="flex rounded-lg border border-gray-200 overflow-hidden w-fit">
                  {STORES.map(({ id, label }) => (
                    <button
                      key={String(id)}
                      onClick={() => setStoreFilter(id)}
                      className={`px-4 py-1.5 text-xs font-medium transition-colors ${
                        storeFilter === id
                          ? "bg-blue-600 text-white"
                          : "bg-white text-gray-600 hover:bg-gray-50"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              )}
              <DateRangePicker
                preset={preset}
                onPreset={setPreset}
                customFrom={customFrom}
                customTo={customTo}
                onCustomFrom={setCustomFrom}
                onCustomTo={setCustomTo}
              />
            </div>

            {managerData && (
              <>
                {/* Goal setter — managers/asst_managers only */}
                {canSetGoals && (
                  <GoalSetter
                    storeId={agent.store_id}
                    current={managerData.goals}
                    agentGoals={managerData.agent_goals ?? {}}
                    allAgents={managerData.all_agents ?? []}
                    onSaved={fetchData}
                  />
                )}

                {/* Top-line */}
                <div>
                  <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">
                    Team — {rangeLabel}
                  </p>
                  <div className="grid grid-cols-4 gap-3">
                    <StatCard label="Total Calls"   value={managerData.topline.total_calls}  color="text-blue-600" />
                    <StatCard label="Appts Set"     value={managerData.topline.total_appts}  color="text-green-600" />
                    <StatCard label="Active Agents" value={managerData.topline.active_agents} />
                    <StatCard
                      label="Avg Time Between Calls"
                      value={fmtHours(managerData.topline.avg_hrs_between)}
                      sub="per vehicle worked"
                      color="text-indigo-600"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-3 mt-3">
                    <StatCard
                      label="Show Rate"
                      value={
                        managerData.show_rate.showed + managerData.show_rate.no_show > 0
                          ? `${Math.round(managerData.show_rate.showed / (managerData.show_rate.showed + managerData.show_rate.no_show) * 100)}%`
                          : "—"
                      }
                      sub={`${managerData.show_rate.showed} showed · ${managerData.show_rate.no_show} no-show · ${managerData.show_rate.pending ?? 0} pending`}
                      color="text-purple-600"
                    />
                    <StatCard label="DNC Added" value={managerData.topline.dnc_today} sub="in selected range" color="text-red-500" />
                  </div>
                </div>

                {/* Pace bars — only meaningful for current month */}
                {managerData.is_current_month && managerData.pace_pct != null &&
                  (managerData.goals.outbound_goal || managerData.goals.appt_set_goal || managerData.goals.appt_show_goal) && (
                  <div className="bg-white rounded-xl border border-gray-200 p-4 flex flex-col gap-4">
                    <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider flex items-center gap-1">
                      <TrendingUp size={13} /> Team Pace · {managerData.days_elapsed}/{managerData.days_in_month} days ({managerData.pace_pct}% of month)
                    </p>
                    <PaceBar label="Outbound Calls" value={managerData.topline.total_calls} goal={managerData.goals.outbound_goal} pacePct={managerData.pace_pct} />
                    <PaceBar label="Appointments Set" value={managerData.topline.total_appts} goal={managerData.goals.appt_set_goal} pacePct={managerData.pace_pct} />
                    <PaceBar label="Appointments Showed" value={managerData.show_rate.showed} goal={managerData.goals.appt_show_goal} pacePct={managerData.pace_pct} />
                  </div>
                )}

                {/* Appt type breakdown */}
                {managerData.by_type?.length > 0 && (
                  <div className="bg-white rounded-xl border border-gray-200 p-4">
                    <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3 flex items-center gap-1">
                      <CheckCircle size={13} /> Appointments by Type
                    </p>
                    <div className="grid grid-cols-5 gap-2 mb-1">
                      {["Type", "Set", "Showed", "No-Show", "Show Rate"].map((h) => (
                        <p key={h} className="text-xs text-gray-400 font-medium">{h}</p>
                      ))}
                    </div>
                    {managerData.by_type.map((row) => {
                      const resolved = row.showed + row.no_show;
                      const rate = resolved > 0 ? Math.round(row.showed / resolved * 100) : null;
                      const rateColor = rate === null ? "text-gray-400" : rate >= 70 ? "text-green-600" : rate >= 50 ? "text-yellow-600" : "text-red-600";
                      return (
                        <div key={row.appt_type} className="grid grid-cols-5 gap-2 py-1.5 border-t border-gray-100 items-center">
                          <p className="text-sm font-medium text-gray-800">{row.appt_type}</p>
                          <p className="text-sm text-gray-700">{row.total_set}</p>
                          <p className="text-sm text-green-600 font-medium">{row.showed}</p>
                          <p className="text-sm text-red-500">{row.no_show}</p>
                          <p className={`text-sm font-bold ${rateColor}`}>{rate !== null ? `${rate}%` : "—"}</p>
                        </div>
                      );
                    })}
                  </div>
                )}

                {/* Per-rep cards — click to expand */}
                {managerData.rep_totals.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3 flex items-center gap-1">
                      Rep Performance <ChevronRight size={13} className="opacity-50" /> click to expand
                    </p>
                    <div className="grid grid-cols-1 gap-3">
                      {managerData.rep_totals.map((rep) => (
                        <RepCard
                          key={rep.agent_id}
                          rep={rep}
                          dateFrom={activeDateFrom}
                          dateTo={activeDateTo}
                        />
                      ))}
                    </div>
                  </div>
                )}

                {/* Per-list progress */}
                {managerData.by_list.length > 0 && (() => {
                  const activeLists = managerData.by_list.filter(l => l.total_records > 0);
                  // Group by store when viewing all stores
                  const grouped: Record<string, typeof activeLists> = {};
                  activeLists.forEach(l => {
                    const key = l.store_name ?? "Unknown";
                    if (!grouped[key]) grouped[key] = [];
                    grouped[key].push(l);
                  });
                  const storeGroups = Object.entries(grouped);
                  const showStoreHeaders = storeGroups.length > 1;

                  return (
                    <div>
                      <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">List Progress</p>
                      {showStoreHeaders ? (
                        <div className="grid grid-cols-2 gap-4">
                          {storeGroups.map(([storeName, lists]) => (
                            <div key={storeName}>
                              <p className="text-xs font-bold text-gray-700 uppercase tracking-wider mb-2">{storeName}</p>
                              <div className="flex flex-col gap-3">
                                {lists.map((l) => (
                                  <ListProgressCard key={l.list_type_id} l={l} />
                                ))}
                              </div>
                            </div>
                          ))}
                        </div>
                      ) : (
                        <div className="flex flex-col gap-3">
                          {activeLists.map((l) => (
                            <ListProgressCard key={l.list_type_id} l={l} />
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })()}

                {/* Trend chart — always 12 months */}
                {managerData.trend?.length > 0 && <TrendChart trend={managerData.trend} />}
              </>
            )}
          </>
        )}
      </div>

      <button
        onClick={() => setShowInbound(true)}
        className="fixed bottom-6 right-6 flex items-center gap-2 bg-purple-600 text-white px-4 py-2.5 rounded-full shadow-lg hover:bg-purple-700 transition-colors text-sm font-medium z-40"
      >
        <Phone size={15} />
        Log Call
      </button>

      {showInbound && <InboundCallModal onClose={() => setShowInbound(false)} />}
    </div>
  );
}
