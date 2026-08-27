"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import api from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import toast from "react-hot-toast";

interface Store {
  store_id: number;
  store_name: string;
  store_code: string;
}

export default function StoreSwitcher() {
  const { agent, switchStore } = useAuth();
  const [stores, setStores] = useState<Store[]>([]);
  const [open, setOpen] = useState(false);
  const [switching, setSwitching] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  const isManager = agent && ["asst_manager", "manager"].includes(agent.role);

  useEffect(() => {
    if (!isManager) return;
    api.get("/auth/stores").then((res) => setStores(res.data));
  }, [isManager]);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  const currentStore = stores.find((s) => s.store_id === agent?.store_id);
  const storeName = currentStore?.store_name ?? (agent?.store_id === 1 ? "Subaru" : agent?.store_id === 2 ? "Chevy" : "");

  const handleSwitch = async (storeId: number) => {
    if (storeId === agent?.store_id) { setOpen(false); return; }
    setSwitching(true);
    try {
      await switchStore(storeId);
      setOpen(false);
      window.location.reload();
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || "Failed to switch store.");
    } finally {
      setSwitching(false);
    }
  };

  if (!isManager || stores.length <= 1) {
    return <span className="text-sm font-semibold text-gray-700">{storeName}</span>;
  }

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen((o) => !o)}
        disabled={switching}
        className="flex items-center gap-1 text-sm font-semibold text-gray-700 hover:text-blue-600 transition-colors"
      >
        {switching ? "Switching…" : storeName}
        <ChevronDown size={14} className={`transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
        <div className="absolute left-0 top-full mt-1 bg-white border border-gray-200 rounded-lg shadow-lg z-50 min-w-[140px]">
          {stores.map((s) => (
            <button
              key={s.store_id}
              onClick={() => handleSwitch(s.store_id)}
              className={`w-full text-left px-3 py-2 text-sm hover:bg-gray-50 first:rounded-t-lg last:rounded-b-lg transition-colors ${
                s.store_id === agent?.store_id ? "font-semibold text-blue-600" : "text-gray-700"
              }`}
            >
              {s.store_name}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
