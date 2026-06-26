"use client";

import { useState } from "react";
import { X, Phone } from "lucide-react";
import api from "@/lib/api";
import toast from "react-hot-toast";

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

interface Props {
  onClose: () => void;
}

export default function InboundCallModal({ onClose }: Props) {
  const [customerName, setCustomerName] = useState("");
  const [phone, setPhone]               = useState("");
  const [email, setEmail]               = useState("");
  const [disposition, setDisposition]   = useState("");
  const [notes, setNotes]               = useState("");
  const [apptDate, setApptDate]         = useState("");
  const [apptTime, setApptTime]         = useState("");
  const [apptType, setApptType]         = useState<"Express" | "Main Shop">("Main Shop");
  const [saving, setSaving]             = useState(false);

  const needsAppt = disposition === "Set Appointment";

  const handleSave = async () => {
    if (!customerName.trim()) { toast.error("Enter customer name."); return; }
    if (!phone.trim()) { toast.error("Enter phone number."); return; }
    if (!disposition) { toast.error("Select a disposition."); return; }
    if (needsAppt && (!apptDate || !apptTime)) {
      toast.error("Enter appointment date and time.");
      return;
    }
    setSaving(true);
    try {
      const apptDt = needsAppt ? `${apptDate}T${apptTime}:00` : undefined;
      await api.post("/queue/log-inbound", {
        customer_name:  customerName.trim(),
        phone:          phone.trim(),
        email:          email.trim() || null,
        disposition,
        notes:          notes || null,
        appointment_dt: apptDt,
        appt_type:      needsAppt ? apptType : undefined,
      });
      toast.success("Inbound call logged.");
      onClose();
    } catch {
      toast.error("Failed to log call.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/40 p-4">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-md flex flex-col gap-4 p-5">

        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-full bg-purple-100 flex items-center justify-center">
              <Phone size={15} className="text-purple-600" />
            </div>
            <p className="font-semibold text-gray-900">Log Inbound Call</p>
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600">
            <X size={18} />
          </button>
        </div>

        {/* Customer info */}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="text-xs text-gray-500 block mb-1">Customer Name <span className="text-red-500">*</span></label>
            <input
              type="text"
              value={customerName}
              onChange={(e) => setCustomerName(e.target.value)}
              placeholder="First Last"
              className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-purple-500"
            />
          </div>
          <div>
            <label className="text-xs text-gray-500 block mb-1">Phone <span className="text-red-500">*</span></label>
            <input
              type="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="208-555-0100"
              className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-purple-500"
            />
          </div>
        </div>
        <div>
          <label className="text-xs text-gray-500 block mb-1">Email</label>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="customer@email.com"
            className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-purple-500"
          />
        </div>

        {/* Disposition */}
        <div>
          <label className="text-xs text-gray-500 block mb-2">Disposition</label>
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
                <label className="text-xs text-gray-500 block mb-1">Date</label>
                <input
                  type="date"
                  value={apptDate}
                  onChange={(e) => setApptDate(e.target.value)}
                  className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-purple-500"
                />
              </div>
              <div>
                <label className="text-xs text-gray-500 block mb-1">Time</label>
                <input
                  type="time"
                  value={apptTime}
                  onChange={(e) => setApptTime(e.target.value)}
                  className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-purple-500"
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

        {/* Notes */}
        <div>
          <label className="text-xs text-gray-500 block mb-1">Notes</label>
          <textarea
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            rows={2}
            placeholder="Optional"
            className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-purple-500 resize-none"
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
