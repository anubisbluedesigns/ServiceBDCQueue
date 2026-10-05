"use client";

import { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import api from "@/lib/api";
import toast from "react-hot-toast";
import { ArrowLeft, CheckCircle, XCircle, Clock, Phone } from "lucide-react";
import InboundCallModal from "@/components/InboundCallModal";
import AgentStatusBar from "@/components/AgentStatusBar";
import StoreSwitcher from "@/components/StoreSwitcher";

interface Appointment {
  appointment_id: number;
  log_id: number;
  record_id: number;
  appointment_dt: string;
  appt_type: "Express" | "Main Shop";
  show_status: "Pending" | "Showed" | "No-Show";
  notes: string | null;
  customer_first: string | null;
  customer_last: string | null;
  phone_primary: string | null;
  vin: string | null;
  vehicle_year: number | null;
  vehicle_make: string | null;
  vehicle_model: string | null;
  agent_name: string;
  marked_by_name: string | null;
  marked_at: string | null;
  list_name: string | null;
}

const STATUS_STYLES = {
  Pending:   "bg-yellow-100 text-yellow-800",
  Showed:    "bg-green-100  text-green-800",
  "No-Show": "bg-red-100    text-red-800",
};

function toLocalDateInput(dt: string) {
  return dt.slice(0, 10);
}

function formatDT(dt: string) {
  const d = new Date(dt);
  return d.toLocaleString("en-US", {
    month: "short", day: "numeric", year: "numeric",
    hour: "numeric", minute: "2-digit",
  });
}

export default function AppointmentsPage() {
  const { agent, isLoading } = useAuth();
  const router = useRouter();

  const today = new Date().toISOString().slice(0, 10);
  const startOfMonth = new Date(new Date().getFullYear(), new Date().getMonth(), 1).toISOString().slice(0, 10);
  const endOfNextMonth = new Date(new Date().getFullYear(), new Date().getMonth() + 2, 0).toISOString().slice(0, 10);

  const [dateFrom, setDateFrom] = useState(startOfMonth);
  const [dateTo, setDateTo]     = useState(endOfNextMonth);
  const [typeFilter, setTypeFilter]     = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [loading, setLoading]   = useState(false);
  const [marking, setMarking]   = useState<number | null>(null);
  const [showInbound, setShowInbound] = useState(false);
  const [rescheduling, setRescheduling] = useState<Appointment | null>(null);
  const [rescheduleDate, setRescheduleDate] = useState("");
  const [rescheduleTime, setRescheduleTime] = useState("");
  const [rescheduleType, setRescheduleType] = useState<"Main Shop" | "Express">("Main Shop");
  const [savingReschedule, setSavingReschedule] = useState(false);
  const [deleting, setDeleting] = useState<number | null>(null);
  const canDelete = agent && ["lead", "manager"].includes(agent.role);

  useEffect(() => {
    if (!isLoading && !agent) router.replace("/login");
  }, [agent, isLoading, router]);

  const fetchAppointments = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({ date_from: dateFrom, date_to: dateTo });
      if (typeFilter)   params.set("appt_type",   typeFilter);
      if (statusFilter) params.set("show_status",  statusFilter);
      const res = await api.get(`/appointments/?${params}`);
      setAppointments(res.data);
    } catch {
      toast.error("Failed to load appointments.");
    } finally {
      setLoading(false);
    }
  }, [dateFrom, dateTo, typeFilter, statusFilter]);

  useEffect(() => {
    if (agent) fetchAppointments();
  }, [agent, fetchAppointments]);

  const openReschedule = (a: Appointment) => {
    const dt = new Date(a.appointment_dt);
    setRescheduleDate(dt.toISOString().slice(0, 10));
    setRescheduleTime(dt.toTimeString().slice(0, 5));
    setRescheduleType(a.appt_type ?? "Main Shop");
    setRescheduling(a);
  };

  const saveReschedule = async () => {
    if (!rescheduling || !rescheduleDate || !rescheduleTime) return;
    setSavingReschedule(true);
    try {
      const dt = `${rescheduleDate}T${rescheduleTime}:00`;
      await api.patch(`/appointments/${rescheduling.appointment_id}/reschedule`, {
        appointment_dt: dt,
        appt_type: rescheduleType,
      });
      setAppointments((prev) =>
        prev.map((a) =>
          a.appointment_id === rescheduling.appointment_id
            ? { ...a, appointment_dt: dt, appt_type: rescheduleType, show_status: "Showed" }
            : a
        )
      );
      toast.success("Appointment updated.");
      setRescheduling(null);
    } catch {
      toast.error("Failed to reschedule.");
    } finally {
      setSavingReschedule(false);
    }
  };

  const markStatus = async (id: number, status: "Showed" | "No-Show" | "Pending") => {
    setMarking(id);
    try {
      await api.patch(`/appointments/${id}`, { show_status: status });
      setAppointments((prev) =>
        prev.map((a) => a.appointment_id === id ? { ...a, show_status: status } : a)
      );
      toast.success(status === "Pending" ? "Reset to pending." : `Marked ${status}.`);
    } catch {
      toast.error("Failed to update appointment.");
    } finally {
      setMarking(null);
    }
  };

  const deleteAppointment = async (id: number) => {
    if (!confirm("Delete this appointment? This cannot be undone.")) return;
    setDeleting(id);
    try {
      await api.delete(`/appointments/${id}`);
      setAppointments((prev) => prev.filter((a) => a.appointment_id !== id));
      toast.success("Appointment deleted.");
    } catch {
      toast.error("Failed to delete appointment.");
    } finally {
      setDeleting(null);
    }
  };

  if (isLoading || !agent) return null;

  const counts = {
    total:   appointments.length,
    pending: appointments.filter((a) => a.show_status === "Pending").length,
    showed:  appointments.filter((a) => a.show_status === "Showed").length,
    noshow:  appointments.filter((a) => a.show_status === "No-Show").length,
  };
  const showRate = (counts.showed + counts.noshow) > 0
    ? Math.round((counts.showed / (counts.showed + counts.noshow)) * 100)
    : null;

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b border-gray-200 px-4 py-3 flex items-center gap-3">
        <button onClick={() => router.back()} className="text-gray-400 hover:text-gray-700">
          <ArrowLeft size={20} />
        </button>
        <span className="font-bold text-gray-900">Appointments</span>
        <StoreSwitcher />
      </header>

      <AgentStatusBar />

      <div className="max-w-4xl mx-auto px-4 py-6 flex flex-col gap-5">

        {/* Filters */}
        <div className="bg-white rounded-xl border border-gray-200 p-4 flex flex-wrap gap-3 items-end">
          <div>
            <label className="text-xs text-gray-600 font-medium block mb-1">From</label>
            <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)}
              className="border border-gray-300 rounded-md px-2 py-1.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-blue-500" />
          </div>
          <div>
            <label className="text-xs text-gray-600 font-medium block mb-1">To</label>
            <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)}
              className="border border-gray-300 rounded-md px-2 py-1.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-blue-500" />
          </div>
          <div>
            <label className="text-xs text-gray-600 font-medium block mb-1">Type</label>
            <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}
              className="border border-gray-300 rounded-md px-2 py-1.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-blue-500">
              <option value="">All</option>
              <option value="Main Shop">Main Shop</option>
              <option value="Express">Express</option>
            </select>
          </div>
          <div>
            <label className="text-xs text-gray-600 font-medium block mb-1">Status</label>
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}
              className="border border-gray-300 rounded-md px-2 py-1.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-blue-500">
              <option value="">All</option>
              <option value="Pending">Pending</option>
              <option value="Showed">Showed</option>
              <option value="No-Show">No-Show</option>
            </select>
          </div>
        </div>

        {/* Summary stats */}
        {appointments.length > 0 && (
          <div className="grid grid-cols-4 gap-3">
            {[
              { label: "Total",    value: counts.total,   color: "text-gray-900" },
              { label: "Pending",  value: counts.pending, color: "text-yellow-600" },
              { label: "Showed",   value: counts.showed,  color: "text-green-600" },
              { label: "No-Show",  value: counts.noshow,  color: "text-red-600" },
            ].map((s) => (
              <div key={s.label} className="bg-white rounded-xl border border-gray-200 p-4 text-center">
                <p className={`text-2xl font-bold ${s.color}`}>{s.value}</p>
                <p className="text-xs text-gray-500 mt-0.5">{s.label}</p>
              </div>
            ))}
          </div>
        )}
        {showRate !== null && (
          <div className="bg-white rounded-xl border border-gray-200 p-4 flex items-center justify-between">
            <span className="text-sm font-medium text-gray-700">Show Rate</span>
            <span className={`text-2xl font-bold ${showRate >= 70 ? "text-green-600" : showRate >= 50 ? "text-yellow-600" : "text-red-600"}`}>
              {showRate}%
            </span>
          </div>
        )}

        {/* Appointment list */}
        {loading ? (
          <div className="bg-white rounded-xl border border-gray-200 p-8 text-center text-gray-400">
            Loading…
          </div>
        ) : appointments.length === 0 ? (
          <div className="bg-white rounded-xl border border-gray-200 p-8 text-center text-gray-400">
            No appointments found for this date range.
          </div>
        ) : (
          <div className="flex flex-col gap-3">
            {appointments.map((a) => (
              <div key={a.appointment_id} className="bg-white rounded-xl border border-gray-200 p-4">
                <div className="flex items-start justify-between gap-3 flex-wrap">
                  <div className="flex flex-col gap-0.5">
                    <p className="font-semibold text-gray-900">
                      {[a.customer_first, a.customer_last].filter(Boolean).join(" ") || "Unknown Customer"}
                    </p>
                    {a.phone_primary && (
                      <div className="flex items-center gap-2">
                        <a href={`tel:${a.phone_primary}`} className="text-blue-600 text-sm hover:underline">
                          {a.phone_primary}
                        </a>
                        <button
                          onClick={() => { navigator.clipboard.writeText(a.phone_primary ?? ""); toast.success("Copied!"); }}
                          className="text-xs text-gray-400 hover:text-gray-600 border border-gray-200 rounded px-1.5 py-0.5 hover:border-gray-400 transition-colors"
                        >copy</button>
                      </div>
                    )}
                    <p className="text-xs text-gray-400">
                      {a.vehicle_year} {a.vehicle_make} {a.vehicle_model} · {a.vin}
                    </p>
                  </div>
                  <div className="flex flex-col items-end gap-1">
                    <p className="text-sm font-medium text-gray-900">{formatDT(a.appointment_dt)}</p>
                    <span className={`text-xs font-medium px-2 py-0.5 rounded-full ${
                      a.appt_type === "Express" ? "bg-purple-100 text-purple-800" : "bg-blue-100 text-blue-800"
                    }`}>
                      {a.appt_type}
                    </span>
                  </div>
                </div>

                <div className="mt-3 flex items-center justify-between flex-wrap gap-2">
                  <div className="flex items-center gap-2 text-xs text-gray-400">
                    <span>Set by {a.agent_name}</span>
                    {a.list_name && <span>· {a.list_name}</span>}
                    {a.marked_by_name && (
                      <span>· Marked by {a.marked_by_name}</span>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    <span className={`text-xs font-semibold px-2 py-0.5 rounded-full ${STATUS_STYLES[a.show_status]}`}>
                      {a.show_status === "Pending" && <Clock size={10} className="inline mr-1" />}
                      {a.show_status === "Showed"  && <CheckCircle size={10} className="inline mr-1" />}
                      {a.show_status === "No-Show" && <XCircle size={10} className="inline mr-1" />}
                      {a.show_status}
                    </span>

                    <button
                      onClick={() => openReschedule(a)}
                      className="text-xs px-2 py-1 border border-blue-300 text-blue-600 rounded-md hover:bg-blue-50"
                    >
                      Edit
                    </button>

                    {a.show_status !== "No-Show" && (
                      <button
                        onClick={() => markStatus(a.appointment_id, "No-Show")}
                        disabled={marking === a.appointment_id}
                        className="text-xs px-2 py-1 bg-red-500 text-white rounded-md hover:bg-red-600 disabled:opacity-40"
                      >
                        No-Show
                      </button>
                    )}
                    {a.show_status === "No-Show" && (
                      <button
                        onClick={() => markStatus(a.appointment_id, "Showed")}
                        disabled={marking === a.appointment_id}
                        className="text-xs px-2 py-1 border border-gray-300 text-gray-600 rounded-md hover:bg-gray-50 disabled:opacity-40"
                      >
                        Undo
                      </button>
                    )}
                    {canDelete && (
                      <button
                        onClick={() => deleteAppointment(a.appointment_id)}
                        disabled={deleting === a.appointment_id}
                        className="text-xs px-2 py-1 border border-red-200 text-red-400 rounded-md hover:bg-red-50 hover:text-red-600 hover:border-red-400 disabled:opacity-40 transition-colors"
                      >
                        {deleting === a.appointment_id ? "…" : "Delete"}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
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

      {rescheduling && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="bg-white rounded-2xl shadow-xl w-full max-w-sm p-5 flex flex-col gap-4">
            <p className="font-semibold text-gray-900">Edit Appointment</p>
            <p className="text-sm text-gray-600">
              {[rescheduling.customer_first, rescheduling.customer_last].filter(Boolean).join(" ") || "Unknown Customer"}
            </p>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-gray-600 font-medium block mb-1">Date</label>
                <input
                  type="date"
                  value={rescheduleDate}
                  onChange={(e) => setRescheduleDate(e.target.value)}
                  className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              <div>
                <label className="text-xs text-gray-600 font-medium block mb-1">Time</label>
                <input
                  type="time"
                  value={rescheduleTime}
                  onChange={(e) => setRescheduleTime(e.target.value)}
                  className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            </div>
            <div className="flex gap-2">
              {(["Main Shop", "Express"] as const).map((t) => (
                <button
                  key={t}
                  onClick={() => setRescheduleType(t)}
                  className={`flex-1 py-1.5 rounded-lg text-sm font-medium border transition-colors ${
                    rescheduleType === t
                      ? "bg-blue-600 text-white border-blue-600"
                      : "bg-white text-gray-700 border-gray-300"
                  }`}
                >
                  {t}
                </button>
              ))}
            </div>
            <div className="flex gap-2 pt-1">
              <button
                onClick={() => setRescheduling(null)}
                className="flex-1 py-2 border border-gray-300 rounded-lg text-sm text-gray-600 hover:bg-gray-50"
              >
                Cancel
              </button>
              <button
                onClick={saveReschedule}
                disabled={savingReschedule || !rescheduleDate || !rescheduleTime}
                className="flex-1 py-2 bg-blue-600 text-white rounded-lg text-sm font-semibold hover:bg-blue-700 disabled:opacity-40"
              >
                {savingReschedule ? "Saving…" : "Save"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
