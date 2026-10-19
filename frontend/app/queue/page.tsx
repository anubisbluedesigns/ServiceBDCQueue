"use client";

import { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import api from "@/lib/api";
import toast from "react-hot-toast";
import { Phone, PhoneOff, Calendar, CalendarCheck, User, Car, ChevronDown, LogOut, LayoutDashboard, Upload } from "lucide-react";
import InboundCallModal from "@/components/InboundCallModal";
import AgentStatusBar from "@/components/AgentStatusBar";
import StoreSwitcher from "@/components/StoreSwitcher";

interface ListType {
  list_type_id: number;
  list_code: string;
  list_name: string;
  available_count: number;
  total_count: number;
}

interface ContactHistory {
  logged_at: string;
  disposition: string;
  notes: string;
  agent_name: string;
  list_name?: string;
}

interface QueueRecord {
  record_id: number;
  vin: string;
  customer_first: string;
  customer_last: string;
  phone_primary: string;
  phone_cell: string;
  vehicle_year: string;
  vehicle_make: string;
  vehicle_model: string;
  vehicle_mileage: number;
  is_spanish: boolean;
  active_lists: string[];
  has_sales_activity: boolean;
  contact_history: ContactHistory[];
  queue_position: number;
  queue_total: number;
  list_specific_data: Record<string, any>;
}

const RECOMMENDATIONS = [
  "Engine Air Filter Replacement",
  "Cabin Air Filter Replacement",
  "Oil Change",
  "Battery Check / Replacement",
  "Brake Inspection / Service (Pads, Rotors)",
  "Wiper Blade Replacement",
  "Brake Fluid Service",
  "Fuel Injection Service",
  "Fuel System Cleaner (Gas)",
  "Fuel System Cleaner (Diesel)",
  "Differential Service",
  "Transmission Service",
  "Cooling System Service",
  "Spark Plug Replacement",
  "Drive Belt Replacement",
  "Wheel Alignment",
  "Tire Rotation",
  "30,000 Mile Service",
  "60,000 Mile Service",
  "90,000 Mile Service",
  "120,000 Mile Service",
  "Recall(s)",
  "Seasonal Maintenance (e.g., A/C Check, Winterization)",
  "Deferred Services",
  "Declined All Recommendations",
  "Left Message - Did not speak with guest",
];

const DISPOSITIONS = [
  "Set Appointment",
  "Completed",
  "Appt Exists / Already Done",
  "Left Message",
  "No Answer",
  "No Mailbox",
  "Disconnected/Bad #",
  "Guest Hung Up",
  "Follow Up Promised",
  "Not Needed Yet",
  "Not Due",
  "Declined Appointment",
  "Elsewhere/Self",
  "ON DNC LIST",
  "Moved",
  "NO LONGER OWNS",
];

export default function QueuePage() {
  const { agent, logout, isLoading } = useAuth();
  const router = useRouter();

  const [lists, setLists] = useState<ListType[]>([]);
  const [selectedList, setSelectedList] = useState<number | null>(null);
  const [record, setRecord] = useState<QueueRecord | null>(null);
  const [fetching, setFetching] = useState(false);
  const [disposition, setDisposition] = useState("");
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [apptDate, setApptDate] = useState("");
  const [apptTime, setApptTime] = useState("");
  const [apptType, setApptType] = useState<"Express" | "Main Shop">("Main Shop");
  const [callDirection, setCallDirection] = useState<"outbound" | "inbound">("outbound");
  const [followUpDate, setFollowUpDate] = useState("");
  const [isSpanish, setIsSpanish] = useState(false);
  const [showInbound, setShowInbound] = useState(false);
  const [selectedRecs, setSelectedRecs] = useState<string[]>([]);

  useEffect(() => {
    if (!isLoading && !agent) router.replace("/login");
  }, [agent, isLoading, router]);

  useEffect(() => {
    if (!agent) return;
    api.get("/queue/lists").then((res) => {
      setLists(res.data);
      if (res.data.length > 0) setSelectedList(res.data[0].list_type_id);
    });
  }, [agent]);

  const fetchNext = useCallback(async () => {
    if (!selectedList) return;
    setFetching(true);
    setRecord(null);
    setDisposition("");
    setNotes("");
    setShowHistory(false);
    setApptDate("");
    setApptTime("");
    setApptType("Main Shop");
    setCallDirection("outbound");
    setFollowUpDate("");
    setIsSpanish(false);
    setSelectedRecs([]);
    try {
      const res = await api.get(`/queue/next?list_type_id=${selectedList}`);
      setRecord(res.data);
    } catch (err: any) {
      if (err.response?.status === 404) {
        toast("No more records available on this list.", { icon: "✅" });
      } else if (err.response?.status === 409) {
        // Race condition: another agent claimed this record a split second faster. Retry once.
        try {
          const retry = await api.get(`/queue/next?list_type_id=${selectedList}`);
          setRecord(retry.data);
        } catch (retryErr: any) {
          if (retryErr.response?.status === 404) {
            toast("No more records available on this list.", { icon: "✅" });
          } else {
            toast("All available records are currently being worked. Try another list or check back shortly.", { icon: "⏳" });
          }
        }
      } else {
        toast.error("Failed to fetch next record.");
      }
    } finally {
      setFetching(false);
    }
  }, [selectedList]);

  useEffect(() => {
    if (selectedList) fetchNext();
  }, [selectedList]);

  const handleLog = async () => {
    if (!record || !disposition) {
      toast.error("Select a disposition before logging.");
      return;
    }
    if (disposition === "Set Appointment" && !apptDate) {
      toast.error("Enter an appointment date.");
      return;
    }
    if ((disposition === "Not Needed Yet" || disposition === "Not Due") && !followUpDate) {
      toast.error("Select a follow-up date.");
      return;
    }
    if (disposition === "Set Appointment" && selectedRecs.length === 0) {
      toast.error("Select at least one recommendation (use 'Deferred Services' if none approved).");
      return;
    }
    setSubmitting(true);

    const apptDt = disposition === "Set Appointment" && apptDate
      ? `${apptDate}T${apptTime || "08:00"}:00`
      : undefined;

    const recsLine = selectedRecs.length > 0 ? `Recommendations: ${selectedRecs.join(", ")}` : "";
    const combinedNotes = recsLine && notes.trim() ? `${recsLine}\n${notes.trim()}` : recsLine || notes.trim();

    try {
      await api.post("/queue/log", {
        record_id: record.record_id,
        list_type_id: selectedList,
        disposition,
        notes: combinedNotes,
        is_spanish: isSpanish,
        appointment_dt: apptDt,
        appt_type: disposition === "Set Appointment" ? apptType : undefined,
        call_direction: callDirection,
        follow_up_date: (disposition === "Not Needed Yet" || disposition === "Not Due") ? followUpDate : undefined,
      });
      toast.success("Call logged.");
      fetchNext();
    } catch {
      toast.error("Failed to log call.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSkip = async () => {
    if (!record || !selectedList) { fetchNext(); return; }
    try {
      await api.post("/queue/log", {
        record_id: record.record_id,
        list_type_id: selectedList,
        disposition: "Skipped",
        notes: null,
      });
    } catch {
      // skip silently — don't block queue advancement on a skip log failure
    }
    fetchNext();
  };

  if (isLoading || !agent) return null;

  return (
    <div className="min-h-screen bg-gray-50 flex items-center justify-center">
      <div className="bg-white rounded-2xl border border-gray-200 shadow-sm p-10 max-w-md w-full text-center flex flex-col gap-4">
        <div className="text-4xl">🔒</div>
        <h1 className="text-xl font-bold text-gray-900">Queue Offline</h1>
        <p className="text-gray-500 text-sm leading-relaxed">
          The Service BDC call queue has been temporarily taken offline.<br />
          Contact your manager for more information.
        </p>
      </div>
    </div>
  );

  const activeList = lists.find((l) => l.list_type_id === selectedList);

  return (
    <div className="min-h-screen bg-gray-50">
      {/* Header */}
      <header className="bg-white border-b border-gray-200 px-4 py-3 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <span className="font-bold text-gray-900">Service BDC</span>
          <StoreSwitcher />
          {agent.role !== "agent" && (
            <button
              onClick={() => router.push("/dashboard")}
              className="flex items-center gap-1 text-sm text-blue-600 hover:text-blue-800"
            >
              <LayoutDashboard size={15} /> Dashboard
            </button>
          )}

          {["lead", "manager", "asst_manager"].includes(agent.role) && (
            <button
              onClick={() => router.push("/upload")}
              className="flex items-center gap-1 text-sm text-blue-600 hover:text-blue-800"
            >
              <Upload size={15} /> Upload List
            </button>
          )}

          <button
            onClick={() => router.push("/appointments")}
            className="flex items-center gap-1 text-sm text-blue-600 hover:text-blue-800"
          >
            <CalendarCheck size={15} /> Appointments
          </button>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-sm text-gray-500">{agent.email}</span>
          <button onClick={logout} className="text-gray-400 hover:text-gray-700">
            <LogOut size={18} />
          </button>
        </div>
      </header>

      <AgentStatusBar />

      <div className="max-w-2xl mx-auto px-4 py-6 flex flex-col gap-4">

        {/* List selector */}
        <div className="bg-white rounded-xl border border-gray-200 p-4">
          <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">Active Lists</p>
          <div className="flex flex-wrap gap-2">
            {lists.map((l) => (
              <button
                key={l.list_type_id}
                onClick={() => setSelectedList(l.list_type_id)}
                className={`px-3 py-1.5 rounded-full text-sm font-medium transition-colors ${
                  selectedList === l.list_type_id
                    ? "bg-blue-600 text-white"
                    : "bg-gray-100 text-gray-700 hover:bg-gray-200"
                }`}
              >
                {l.list_name}
                {l.total_count > 0 && (
                  <span className="ml-1.5 opacity-70 text-xs">
                    {l.available_count}/{l.total_count}
                  </span>
                )}
              </button>
            ))}
          </div>
        </div>

        {/* Record card */}
        {fetching && (
          <div className="bg-white rounded-xl border border-gray-200 p-8 text-center text-gray-400">
            Loading next record…
          </div>
        )}

        {!fetching && record && (
          <div className="bg-white rounded-xl border border-gray-200 overflow-hidden">

            {/* List membership bar */}
            <div className="flex items-center gap-1.5 px-4 pt-4 flex-wrap">
              {record.active_lists?.map((l: any) => {
                const name: string = l.list_name ?? l.list_code ?? "";
                const n = name.toLowerCase();
                const isWorking = l.list_type_id === selectedList;
                // Color keyed to list type
                const color =
                  n.includes("overdue")      ? "bg-red-600 text-white" :
                  n.includes("at risk")      ? "bg-orange-500 text-white" :
                  n.includes("service due")  ? "bg-yellow-400 text-gray-900" :
                  l.list_code === "RECALL"   ? "bg-amber-500 text-white" :
                  n.includes("fmc")          ? "bg-blue-600 text-white" :
                                               "bg-gray-500 text-white";
                return (
                  <span
                    key={l.list_type_id}
                    className={`px-2.5 py-1 rounded text-xs font-semibold ${color} ${
                      isWorking ? "ring-2 ring-offset-1 ring-gray-700" : "opacity-80"
                    }`}
                  >
                    {name}{isWorking ? " ✓" : ""}
                  </span>
                );
              })}
              {/* Status badges */}
              {record.is_spanish && (
                <span className="bg-yellow-100 text-yellow-800 text-xs font-semibold px-2 py-1 rounded">
                  🇲🇽 Spanish
                </span>
              )}
              {record.has_sales_activity && (
                <span className="bg-green-100 text-green-800 text-xs font-semibold px-2 py-1 rounded">
                  Recent Purchase
                </span>
              )}
              <span className="ml-auto text-xs text-gray-400">
                {record.queue_position} of {record.queue_total}
              </span>
            </div>

            <div className="px-4 py-4 flex flex-col gap-4">
              {/* Customer */}
              <div className="flex items-start gap-3">
                <div className="bg-gray-100 rounded-full p-2">
                  <User size={20} className="text-gray-500" />
                </div>
                <div>
                  <p className="font-semibold text-gray-900 text-lg">
                    {record.customer_first} {record.customer_last}
                  </p>
                  {record.phone_primary && (
                    <div className="flex items-center gap-2">
                      <a href={`tel:${record.phone_primary}`} className="text-blue-600 text-sm hover:underline flex items-center gap-1">
                        <Phone size={13} /> {record.phone_primary}
                      </a>
                      <button
                        onClick={() => { navigator.clipboard.writeText(record.phone_primary); toast.success("Copied!"); }}
                        className="text-xs text-gray-400 hover:text-gray-600 border border-gray-200 rounded px-1.5 py-0.5 hover:border-gray-400 transition-colors"
                      >copy</button>
                    </div>
                  )}
                  {record.phone_cell && record.phone_cell !== record.phone_primary && (
                    <div className="flex items-center gap-2 mt-0.5">
                      <a href={`tel:${record.phone_cell}`} className="text-blue-600 text-sm hover:underline flex items-center gap-1">
                        <Phone size={13} /> {record.phone_cell} <span className="text-gray-400">(cell)</span>
                      </a>
                      <button
                        onClick={() => { navigator.clipboard.writeText(record.phone_cell); toast.success("Copied!"); }}
                        className="text-xs text-gray-400 hover:text-gray-600 border border-gray-200 rounded px-1.5 py-0.5 hover:border-gray-400 transition-colors"
                      >copy</button>
                    </div>
                  )}
                </div>
              </div>

              {/* Vehicle */}
              <div className="flex items-start gap-3">
                <div className="bg-gray-100 rounded-full p-2">
                  <Car size={20} className="text-gray-500" />
                </div>
                <div>
                  <p className="font-medium text-gray-900">
                    {record.vehicle_year} {record.vehicle_make} {record.vehicle_model}
                  </p>
                  <p className="text-sm text-gray-500">VIN: {record.vin}</p>
                  {record.vehicle_mileage && (
                    <p className="text-sm text-gray-500">{record.vehicle_mileage.toLocaleString()} miles</p>
                  )}
                </div>
              </div>

              {/* Recall details */}
              {record.active_lists?.some((l: any) => l.list_code === "RECALL") && (
                <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 flex flex-col gap-2">
                  <p className="text-xs font-semibold text-amber-700 uppercase tracking-wide">Open Recalls</p>
                  {record.active_lists
                    .filter((l: any) => l.list_code === "RECALL")
                    .flatMap((l: any) => l.recalls ?? [])
                    .map((rc: any, i: number) => (
                      <div key={i} className="text-sm text-gray-800 border-t border-amber-200 pt-2 first:border-0 first:pt-0">
                        {rc.description && <p className="font-medium">{rc.description}</p>}
                        <div className="flex flex-wrap gap-3 text-xs text-gray-500 mt-0.5">
                          <span>Campaign: <span className="font-medium text-gray-700">{rc.campaign_code}</span></span>
                          {rc.procedure_code && <span>Procedure: <span className="font-medium text-gray-700">{rc.procedure_code}</span></span>}
                          {rc.recall_type    && <span>Type: {rc.recall_type}</span>}
                          {rc.recall_status  && <span>Status: {rc.recall_status}</span>}
                        </div>
                      </div>
                    ))
                  }
                  {record.active_lists.filter((l: any) => l.list_code === "RECALL").every((l: any) => !l.recalls?.length) && (
                    record.active_lists.some((l: any) => l.list_code === "RECALL" && l.recalls_unspecified)
                      ? <p className="text-sm text-amber-700">Recall on file — confirm specific campaigns with service advisor.</p>
                      : <p className="text-sm text-gray-500">No recall details on file.</p>
                  )}
                </div>
              )}

              {/* Contact history — most recent always visible, rest expandable */}
              {record.contact_history?.length > 0 && (
                <div className="flex flex-col gap-1.5">
                  <p className="text-xs font-semibold text-gray-400 uppercase tracking-wider">
                    Contact History ({record.contact_history.length})
                  </p>
                  {/* Always show most recent */}
                  {record.contact_history.slice(0, 1).map((h, i) => (
                    <div key={i} className="text-sm bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
                      <div className="flex justify-between text-xs text-amber-600 mb-0.5">
                        <span>{h.agent_name}</span>
                        <span>{new Date(h.logged_at).toLocaleDateString()}</span>
                      </div>
                      <span className="font-medium text-gray-800">{h.disposition}</span>
                      {h.list_name && <span className="ml-2 text-xs text-gray-400">({h.list_name})</span>}
                      {h.notes && <p className="text-gray-500 mt-0.5">{h.notes}</p>}
                    </div>
                  ))}
                  {/* Remaining contacts behind toggle */}
                  {record.contact_history.length > 1 && (
                    <>
                      <button
                        onClick={() => setShowHistory(!showHistory)}
                        className="flex items-center gap-1 text-xs text-gray-400 hover:text-gray-700 self-start"
                      >
                        <ChevronDown size={13} className={`transition-transform ${showHistory ? "rotate-180" : ""}`} />
                        {showHistory ? "Hide" : `Show ${record.contact_history.length - 1} more`}
                      </button>
                      {showHistory && (
                        <div className="flex flex-col gap-1.5">
                          {record.contact_history.slice(1).map((h, i) => (
                            <div key={i} className="text-sm bg-gray-50 rounded-lg px-3 py-2">
                              <div className="flex justify-between text-xs text-gray-400 mb-0.5">
                                <span>{h.agent_name}</span>
                                <span>{new Date(h.logged_at).toLocaleDateString()}</span>
                              </div>
                              <span className="font-medium text-gray-700">{h.disposition}</span>
                              {h.list_name && <span className="ml-2 text-xs text-gray-400">({h.list_name})</span>}
                              {h.notes && <p className="text-gray-500 mt-0.5">{h.notes}</p>}
                            </div>
                          ))}
                        </div>
                      )}
                    </>
                  )}
                </div>
              )}

              {/* Inbound / Outbound / Spanish toggle */}
              <div className="flex gap-2 flex-wrap">
                {(["outbound", "inbound"] as const).map((dir) => (
                  <button
                    key={dir}
                    onClick={() => setCallDirection(dir)}
                    className={`px-3 py-1.5 rounded-full text-sm font-medium border transition-colors capitalize ${
                      callDirection === dir
                        ? dir === "inbound"
                          ? "bg-purple-600 text-white border-purple-600"
                          : "bg-gray-700 text-white border-gray-700"
                        : "bg-white text-gray-500 border-gray-300 hover:border-gray-400"
                    }`}
                  >
                    {dir === "inbound" ? "📞 Inbound" : "📤 Outbound"}
                  </button>
                ))}
                <button
                  onClick={() => setIsSpanish((v) => !v)}
                  className={`px-3 py-1.5 rounded-full text-sm font-medium border transition-colors ${
                    isSpanish
                      ? "bg-green-600 text-white border-green-600"
                      : "bg-white text-gray-500 border-gray-300 hover:border-gray-400"
                  }`}
                >
                  🇲🇽 Spanish
                </button>
              </div>

              {/* Disposition */}
              <div>
                <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">Disposition</p>
                <div className="flex flex-wrap gap-2">
                  {DISPOSITIONS.map((d) => (
                    <button
                      key={d}
                      onClick={() => setDisposition(d)}
                      className={`px-3 py-1.5 rounded-full text-sm border transition-colors ${
                        disposition === d
                          ? "bg-blue-600 text-white border-blue-600"
                          : "bg-white text-gray-700 border-gray-300 hover:border-blue-400"
                      }`}
                    >
                      {d === "Set Appointment" && <Calendar size={13} className="inline mr-1" />}
                      {d === "ON DNC LIST" && <PhoneOff size={13} className="inline mr-1" />}
                      {d}
                    </button>
                  ))}
                </div>
              </div>

              {/* Set Appointment inline expansion */}
              {disposition === "Set Appointment" && (
                <div className="bg-blue-50 border border-blue-200 rounded-lg p-3 flex flex-col gap-3">
                  <p className="text-xs font-semibold text-blue-700 uppercase tracking-wider">Appointment Details</p>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="text-xs text-gray-500 mb-1 block">Date *</label>
                      <input
                        type="date"
                        value={apptDate}
                        onChange={(e) => setApptDate(e.target.value)}
                        className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                    <div>
                      <label className="text-xs text-gray-500 mb-1 block">Time</label>
                      <input
                        type="time"
                        value={apptTime}
                        onChange={(e) => setApptTime(e.target.value)}
                        className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="text-xs text-gray-500 mb-1 block">Type</label>
                    <div className="flex gap-2">
                      {(["Main Shop", "Express"] as const).map((t) => (
                        <button
                          key={t}
                          onClick={() => setApptType(t)}
                          className={`flex-1 py-1.5 rounded-md text-sm font-medium border transition-colors ${
                            apptType === t
                              ? "bg-blue-600 text-white border-blue-600"
                              : "bg-white text-gray-700 border-gray-300 hover:border-blue-400"
                          }`}
                        >
                          {t}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              )}

              {/* Follow-up date for Not Needed Yet / Not Due */}
              {(disposition === "Not Needed Yet" || disposition === "Not Due") && (
                <div className="bg-orange-50 border border-orange-200 rounded-lg p-3 flex flex-col gap-2">
                  <p className="text-xs font-semibold text-orange-700 uppercase tracking-wider">When should we follow up?</p>
                  <input
                    type="date"
                    value={followUpDate}
                    onChange={(e) => setFollowUpDate(e.target.value)}
                    min={new Date().toISOString().split("T")[0]}
                    className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
                  />
                </div>
              )}

              {/* Recommendations - only when Set Appointment is selected */}
              {disposition === "Set Appointment" && <div>
                <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">
                  Recommendations Approved By Guest <span className="text-red-500">*</span>
                </p>
                <div className="grid grid-cols-2 gap-x-4 gap-y-1.5">
                  {RECOMMENDATIONS.map((rec) => {
                    const checked = selectedRecs.includes(rec);
                    return (
                      <label
                        key={rec}
                        className={`flex items-start gap-2 cursor-pointer rounded-md px-2 py-1.5 text-sm transition-colors ${
                          checked ? "bg-blue-50 text-blue-800" : "text-gray-700 hover:bg-gray-50"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() =>
                            setSelectedRecs((prev) =>
                              checked ? prev.filter((r) => r !== rec) : [...prev, rec]
                            )
                          }
                          className="mt-0.5 accent-blue-600 shrink-0"
                        />
                        <span className="leading-snug">{rec}</span>
                      </label>
                    );
                  })}
                </div>
              </div>}

              {/* Notes */}
              <textarea
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Notes (optional)"
                rows={2}
                className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 resize-none"
              />

              {/* Actions */}
              <div className="flex gap-3">
                <button
                  onClick={handleLog}
                  disabled={!disposition || submitting}
                  className="flex-1 bg-blue-600 text-white rounded-lg py-2.5 font-semibold text-sm hover:bg-blue-700 disabled:opacity-40 transition-colors"
                >
                  {submitting ? "Logging…" : "Log & Next"}
                </button>
              </div>
            </div>
          </div>
        )}

        {!fetching && !record && activeList && (
          <div className="bg-white rounded-xl border border-gray-200 p-8 text-center text-gray-400">
            <p className="font-medium">No records available on {activeList.list_name}</p>
            <p className="text-sm mt-1">All contacts are either suppressed or at their call interval.</p>
            <button
              onClick={fetchNext}
              className="mt-4 px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700 transition-colors"
            >
              Try Again
            </button>
          </div>
        )}
      </div>

      {/* Floating inbound call button */}
      <button
        onClick={() => setShowInbound(true)}
        className="fixed bottom-6 right-6 flex items-center gap-2 bg-purple-600 text-white px-4 py-2.5 rounded-full shadow-lg hover:bg-purple-700 transition-colors text-sm font-medium z-40"
      >
        <Phone size={15} />
        Log Inbound Call
      </button>

      {showInbound && <InboundCallModal onClose={() => setShowInbound(false)} />}
    </div>
  );
}
