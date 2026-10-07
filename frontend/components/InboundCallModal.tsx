"use client";

import { useState, useEffect, useRef } from "react";
import { X, Phone, Link2, PhoneIncoming, PhoneOutgoing } from "lucide-react";
import api from "@/lib/api";
import toast from "react-hot-toast";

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
  "Spoke to Customer",
  "Left Message",
  "No Answer",
  "No Mailbox",
  "Disconnected/Bad #",
  "Guest Hung Up",
  "ON DNC LIST",
  "Moved",
  "NO LONGER OWNS",
];

interface MatchedRecord {
  record_id: number;
  customer_first: string | null;
  customer_last: string | null;
  phone_primary: string | null;
  vehicle_year: number | null;
  vehicle_make: string | null;
  vehicle_model: string | null;
  vin: string | null;
  active_lists: string | null;
  has_prior_outbound: boolean;
  prior_outbound_agent: string | null;
  prior_outbound_at: string | null;
}

interface Props {
  onClose: () => void;
}

type Direction = "inbound" | "outbound";

export default function InboundCallModal({ onClose }: Props) {
  const [direction, setDirection]        = useState<Direction>("inbound");
  const [customerName, setCustomerName]  = useState("");
  const [phone, setPhone]                = useState("");
  const [email, setEmail]                = useState("");
  const [disposition, setDisposition]    = useState("");
  const [notes, setNotes]                = useState("");
  const [apptDate, setApptDate]          = useState("");
  const [apptTime, setApptTime]          = useState("");
  const [apptType, setApptType]          = useState<"Express" | "Main Shop">("Main Shop");
  const [selectedRecs, setSelectedRecs]  = useState<string[]>([]);
  const [isSpanish, setIsSpanish]        = useState(false);
  const [saving, setSaving]              = useState(false);
  const [matched, setMatched]            = useState<MatchedRecord | null>(null);
  const [linkedRecord, setLinkedRecord]  = useState<MatchedRecord | null>(null);
  const [searching, setSearching]        = useState(false);
  const debounceRef                      = useRef<NodeJS.Timeout | null>(null);

  const needsAppt = disposition === "Set Appointment";

  // Debounce phone lookup — runs for both directions
  useEffect(() => {
    if (linkedRecord) return;
    if (debounceRef.current) clearTimeout(debounceRef.current);
    const digits = phone.replace(/\D/g, "");
    if (digits.length < 7) { setMatched(null); return; }

    debounceRef.current = setTimeout(async () => {
      setSearching(true);
      try {
        const res = await api.get("/queue/lookup-phone", { params: { phone: digits } });
        setMatched(res.data.record ?? null);
      } catch {
        setMatched(null);
      } finally {
        setSearching(false);
      }
    }, 500);
  }, [phone, linkedRecord]);

  const handleLink = (rec: MatchedRecord) => {
    setLinkedRecord(rec);
    setMatched(null);
    if (!customerName.trim()) {
      setCustomerName(`${rec.customer_first ?? ""} ${rec.customer_last ?? ""}`.trim());
    }
  };

  const handleUnlink = () => setLinkedRecord(null);

  // When switching to outbound, clear the callback attribution badge (direction is explicit)
  const handleDirectionChange = (d: Direction) => {
    setDirection(d);
    setMatched(null);
    setLinkedRecord(null);
  };

  const handleSave = async () => {
    if (!customerName.trim()) { toast.error("Enter customer name."); return; }
    if (!phone.trim()) { toast.error("Enter phone number."); return; }
    if (!disposition) { toast.error("Select a disposition."); return; }
    if (needsAppt && (!apptDate || !apptTime)) {
      toast.error("Enter appointment date and time.");
      return;
    }
    if (needsAppt && selectedRecs.length === 0) {
      toast.error("Select at least one recommendation (use 'Deferred Services' if none approved).");
      return;
    }
    setSaving(true);
    try {
      const apptDt = needsAppt ? `${apptDate}T${apptTime}:00` : undefined;
      const recsLine = selectedRecs.length > 0 ? `Recommendations: ${selectedRecs.join(", ")}` : "";
      const combinedNotes = recsLine && notes.trim() ? `${recsLine}\n${notes.trim()}` : recsLine || notes.trim();
      await api.post("/queue/log-inbound", {
        customer_name:  customerName.trim(),
        phone:          phone.trim(),
        email:          email.trim() || null,
        disposition,
        notes:          combinedNotes || null,
        appointment_dt: apptDt,
        appt_type:      needsAppt ? apptType : undefined,
        record_id:      linkedRecord?.record_id ?? null,
        direction,
        is_spanish:     isSpanish,
      });
      toast.success("Call logged.");
      onClose();
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      toast.error(detail ? `Error: ${detail}` : "Failed to log call.");
    } finally {
      setSaving(false);
    }
  };

  const isOutbound = direction === "outbound";

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/40 p-4">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-md flex flex-col gap-4 p-5 max-h-[90vh] overflow-y-auto">

        {/* Header */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-full bg-purple-100 flex items-center justify-center">
              <Phone size={15} className="text-purple-600" />
            </div>
            <p className="font-semibold text-gray-900">Log Call</p>
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600">
            <X size={18} />
          </button>
        </div>

        {/* Direction toggle */}
        <div className="flex rounded-lg border border-gray-200 overflow-hidden">
          <button
            onClick={() => handleDirectionChange("inbound")}
            className={`flex-1 flex items-center justify-center gap-1.5 py-2 text-sm font-medium transition-colors ${
              !isOutbound
                ? "bg-purple-600 text-white"
                : "bg-white text-gray-500 hover:bg-gray-50"
            }`}
          >
            <PhoneIncoming size={14} />
            Inbound
          </button>
          <button
            onClick={() => handleDirectionChange("outbound")}
            className={`flex-1 flex items-center justify-center gap-1.5 py-2 text-sm font-medium transition-colors ${
              isOutbound
                ? "bg-purple-600 text-white"
                : "bg-white text-gray-500 hover:bg-gray-50"
            }`}
          >
            <PhoneOutgoing size={14} />
            Outbound
          </button>
        </div>

        {/* Spanish toggle */}
        <button
          onClick={() => setIsSpanish((v) => !v)}
          className={`w-full py-2 rounded-lg text-sm font-medium border transition-colors ${
            isSpanish
              ? "bg-green-600 text-white border-green-600"
              : "bg-white text-gray-500 border-gray-300 hover:border-gray-400"
          }`}
        >
          🇲🇽 Spanish Speaker
        </button>

        {/* Customer info */}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="text-xs text-gray-600 font-medium block mb-1">Customer Name <span className="text-red-500">*</span></label>
            <input
              type="text"
              value={customerName}
              onChange={(e) => setCustomerName(e.target.value)}
              placeholder="First Last"
              className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-purple-500"
            />
          </div>
          <div>
            <label className="text-xs text-gray-600 font-medium block mb-1">Phone <span className="text-red-500">*</span></label>
            <input
              type="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="208-555-0100"
              className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-purple-500"
            />
          </div>
        </div>

        {/* Record match / linked banner — inbound only shows attribution label */}
        {linkedRecord ? (
          <div className="bg-purple-50 border border-purple-200 rounded-xl px-3 py-2.5 flex items-start justify-between gap-2">
            <div className="flex items-start gap-2">
              <Link2 size={14} className="text-purple-600 mt-0.5 shrink-0" />
              <div>
                <p className="text-xs font-semibold text-purple-800">
                  Linked: {linkedRecord.customer_first} {linkedRecord.customer_last}
                </p>
                <p className="text-xs text-purple-600">
                  {linkedRecord.vehicle_year} {linkedRecord.vehicle_make} {linkedRecord.vehicle_model}
                </p>
                {linkedRecord.active_lists && (
                  <p className="text-xs text-purple-500 mt-0.5">{linkedRecord.active_lists}</p>
                )}
                {!isOutbound && (
                  <span className={`inline-block mt-1 text-xs font-semibold px-2 py-0.5 rounded-full ${
                    linkedRecord.has_prior_outbound
                      ? "bg-green-100 text-green-800"
                      : "bg-gray-100 text-gray-600"
                  }`}>
                    {linkedRecord.has_prior_outbound
                      ? `Outbound callback — credit to ${linkedRecord.prior_outbound_agent}`
                      : "Inbound — no prior contact attempt"}
                  </span>
                )}
              </div>
            </div>
            <button onClick={handleUnlink} className="text-xs text-purple-400 hover:text-purple-700 shrink-0">unlink</button>
          </div>
        ) : matched ? (
          <div className="bg-blue-50 border border-blue-200 rounded-xl px-3 py-2.5">
            <p className="text-xs font-semibold text-blue-800 mb-1">
              {searching ? "Searching…" : "Match found in your lists"}
            </p>
            <div className="flex items-center justify-between gap-2">
              <div>
                <p className="text-sm font-medium text-gray-800">
                  {matched.customer_first} {matched.customer_last}
                </p>
                <p className="text-xs text-gray-500">
                  {matched.vehicle_year} {matched.vehicle_make} {matched.vehicle_model}
                </p>
                {matched.active_lists && (
                  <p className="text-xs text-blue-600 mt-0.5">{matched.active_lists}</p>
                )}
                {!isOutbound && (
                  <span className={`inline-block mt-1 text-xs font-medium px-2 py-0.5 rounded-full ${
                    matched.has_prior_outbound
                      ? "bg-green-100 text-green-700"
                      : "bg-gray-100 text-gray-500"
                  }`}>
                    {matched.has_prior_outbound
                      ? `Callback — will credit ${matched.prior_outbound_agent}`
                      : "Inbound — no prior contact attempt"}
                  </span>
                )}
              </div>
              <div className="flex gap-2 shrink-0">
                <button
                  onClick={() => handleLink(matched)}
                  className="px-3 py-1.5 bg-blue-600 text-white rounded-lg text-xs font-medium hover:bg-blue-700"
                >
                  Link
                </button>
                <button
                  onClick={() => setMatched(null)}
                  className="px-3 py-1.5 border border-gray-300 text-gray-600 rounded-lg text-xs hover:bg-gray-50"
                >
                  Ignore
                </button>
              </div>
            </div>
          </div>
        ) : searching ? (
          <p className="text-xs text-gray-400 text-center">Looking up phone…</p>
        ) : null}

        <div>
          <label className="text-xs text-gray-600 font-medium block mb-1">Email</label>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="customer@email.com"
            className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-purple-500"
          />
        </div>

        {/* Disposition */}
        <div>
          <label className="text-xs text-gray-600 font-medium block mb-2">Disposition</label>
          <div className="flex flex-wrap gap-2">
            {DISPOSITIONS.map((d) => (
              <button
                key={d}
                onClick={() => setDisposition(d)}
                className={`px-3 py-1.5 rounded-full text-sm border transition-colors ${
                  disposition === d
                    ? "bg-purple-600 text-white border-purple-600"
                    : "bg-white text-gray-700 border-gray-300 hover:border-purple-400"
                }`}
              >
                {d}
              </button>
            ))}
          </div>
        </div>

        {/* Appointment fields */}
        {needsAppt && (
          <div className="bg-purple-50 rounded-xl p-3 flex flex-col gap-3">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-gray-600 font-medium block mb-1">Date</label>
                <input
                  type="date"
                  value={apptDate}
                  onChange={(e) => setApptDate(e.target.value)}
                  className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-purple-500"
                />
              </div>
              <div>
                <label className="text-xs text-gray-600 font-medium block mb-1">Time</label>
                <input
                  type="time"
                  value={apptTime}
                  onChange={(e) => setApptTime(e.target.value)}
                  className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-purple-500"
                />
              </div>
            </div>
            <div className="flex gap-2">
              {(["Main Shop", "Express"] as const).map((t) => (
                <button
                  key={t}
                  onClick={() => setApptType(t)}
                  className={`flex-1 py-1.5 rounded-lg text-sm font-medium border transition-colors ${
                    apptType === t
                      ? "bg-purple-600 text-white border-purple-600"
                      : "bg-white text-gray-700 border-gray-300"
                  }`}
                >
                  {t}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Recommendations - only when Set Appointment is selected */}
        {needsAppt && (
          <div>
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
                      checked ? "bg-purple-50 text-purple-800" : "text-gray-700 hover:bg-gray-50"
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
                      className="mt-0.5 accent-purple-600 shrink-0"
                    />
                    <span className="leading-snug">{rec}</span>
                  </label>
                );
              })}
            </div>
          </div>
        )}

        {/* Notes */}
        <div>
          <label className="text-xs text-gray-600 font-medium block mb-1">Notes</label>
          <textarea
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            rows={2}
            placeholder="Optional"
            className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-purple-500 resize-none"
          />
        </div>

        <button
          onClick={handleSave}
          disabled={saving || !disposition}
          className="w-full py-2.5 bg-purple-600 text-white rounded-xl text-sm font-semibold hover:bg-purple-700 disabled:opacity-40 transition-colors"
        >
          {saving ? "Saving…" : "Log Call"}
        </button>
      </div>
    </div>
  );
}
