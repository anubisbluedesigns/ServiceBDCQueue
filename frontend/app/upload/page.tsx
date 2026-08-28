"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import api from "@/lib/api";
import toast from "react-hot-toast";
import { Upload, ArrowLeft, CheckCircle } from "lucide-react";

interface ListType {
  list_type_id: number;
  list_name: string;
  list_code: string;
  is_append_only: boolean;
}

interface PreviewResult {
  filename: string;
  columns: string[];
  auto_mapping: Record<string, string>;
  fingerprint: string;
  matched_list: { list_type_id: number; list_name: string; list_code: string } | null;
  preview_rows: Record<string, any>[];
  unmapped_columns: string[];
}

const STANDARD_FIELDS = [
  "vin", "customer_first", "customer_last", "phone_primary",
  "phone_cell", "email", "vehicle_year", "vehicle_make",
  "vehicle_model", "vehicle_mileage",
];

const FIELD_LABELS: Record<string, string> = {
  vin: "VIN *",
  customer_first: "First Name",
  customer_last: "Last Name",
  phone_primary: "Primary Phone",
  phone_cell: "Cell Phone",
  email: "Email",
  vehicle_year: "Vehicle Year",
  vehicle_make: "Vehicle Make",
  vehicle_model: "Vehicle Model",
  vehicle_mileage: "Mileage",
};

export default function UploadPage() {
  const { agent, isLoading } = useAuth();
  const router = useRouter();

  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<PreviewResult | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [selectedListId, setSelectedListId] = useState<number | null>(null);
  const [lists, setLists] = useState<ListType[]>([]);
  const [previewing, setPreviewing] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [replaceMode, setReplaceMode] = useState(false);
  const [headerRow, setHeaderRow] = useState(1);
  const [done, setDone] = useState<{ inserted: number; skipped: number } | null>(null);
  const [showNewList, setShowNewList] = useState(false);
  const [newListName, setNewListName] = useState("");
  const [newListCode, setNewListCode] = useState("");
  const [newListDays, setNewListDays] = useState(0);
  const [newListAppend, setNewListAppend] = useState(false);
  const [creatingList, setCreatingList] = useState(false);

  useEffect(() => {
    if (!isLoading && (!agent || !["lead", "manager", "asst_manager"].includes(agent.role))) {
      router.replace("/queue");
    }
  }, [agent, isLoading, router]);

  useEffect(() => {
    if (!agent) return;
    api.get("/lists/").then((res) => setLists(res.data));
  }, [agent]);

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (!f) return;
    setFile(f);
    setDone(null);
    setPreview(null);
    setMapping({});
    setPreviewing(true);

    const form = new FormData();
    form.append("file", f);
    form.append("header_row", String(headerRow));
    try {
      const res = await api.post("/lists/upload/preview", form);
      setPreview(res.data);
      setMapping(res.data.auto_mapping || {});
      setSelectedListId((prev) => res.data.matched_list?.list_type_id ?? prev ?? null);
    } catch {
      toast.error("Could not read CSV. Make sure it's a valid CSV file.");
    } finally {
      setPreviewing(false);
    }
  };

  const handleConfirm = async () => {
    if (!file || !selectedListId) {
      toast.error("Select a list type before uploading.");
      return;
    }
    if (!mapping["vin"]) {
      toast.error("VIN column mapping is required.");
      return;
    }
    setUploading(true);
    const form = new FormData();
    form.append("file", file);
    form.append("list_type_id", String(selectedListId));
    form.append("column_mapping", JSON.stringify(mapping));
    form.append("replace_mode", String(replaceMode));
    form.append("header_row", String(headerRow));
    try {
      const res = await api.post("/lists/upload/confirm", form);
      setDone({ inserted: res.data.inserted, skipped: res.data.skipped });
      toast.success("Upload complete!");
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleCreateList = async () => {
    if (!newListName.trim() || !newListCode.trim()) {
      toast.error("List name and code are required.");
      return;
    }
    setCreatingList(true);
    try {
      const res = await api.post("/lists/create-list-type", {
        list_name: newListName.trim(),
        list_code: newListCode.trim(),
        min_days_between_calls: newListDays,
        is_append_only: newListAppend,
      });
      const newList = { list_type_id: res.data.list_type_id, list_name: res.data.list_name, list_code: res.data.list_code, is_append_only: newListAppend };
      setLists((prev) => [...prev, newList]);
      setSelectedListId(res.data.list_type_id);
      setShowNewList(false);
      setNewListName(""); setNewListCode(""); setNewListDays(0); setNewListAppend(false);
      toast.success(`List "${res.data.list_name}" created.`);
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || "Failed to create list type.");
    } finally {
      setCreatingList(false);
    }
  };

  if (isLoading || !agent) return null;

  const selectedList = lists.find((l) => l.list_type_id === selectedListId);
  const isAppendOnly = selectedList?.is_append_only ?? false;

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b border-gray-200 px-4 py-3 flex items-center gap-3">
        <button onClick={() => router.back()} className="text-gray-400 hover:text-gray-700">
          <ArrowLeft size={20} />
        </button>
        <span className="font-bold text-gray-900">Upload List</span>
      </header>

      <div className="max-w-2xl mx-auto px-4 py-6 flex flex-col gap-5">

        {/* Header row selector */}
        <div className="bg-white rounded-xl border border-gray-200 p-4">
          <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">Header Row</p>
          <p className="text-xs text-gray-400 mb-3">If the file has a disclaimer or notes row above the column headers, select row 2.</p>
          <div className="flex gap-2">
            {[1, 2, 3].map((n) => (
              <button
                key={n}
                onClick={async () => {
                  setHeaderRow(n);
                  if (!file) return;
                  setPreview(null);
                  setMapping({});
                  setPreviewing(true);
                  const form = new FormData();
                  form.append("file", file);
                  form.append("header_row", String(n));
                  try {
                    const res = await api.post("/lists/upload/preview", form);
                    setPreview(res.data);
                    setMapping(res.data.auto_mapping || {});
                    setSelectedListId((prev) => res.data.matched_list?.list_type_id ?? prev ?? null);
                  } catch {
                    toast.error("Could not re-read CSV with that header row.");
                  } finally {
                    setPreviewing(false);
                  }
                }}
                className={`px-4 py-1.5 rounded-full text-sm font-medium border transition-colors ${
                  headerRow === n ? "bg-blue-600 text-white border-blue-600" : "bg-white text-gray-600 border-gray-300 hover:border-blue-400"
                }`}
              >
                Row {n}
              </button>
            ))}
          </div>
        </div>

        {/* File picker */}
        <div
          onClick={() => fileRef.current?.click()}
          className="bg-white border-2 border-dashed border-gray-300 rounded-xl p-8 text-center cursor-pointer hover:border-blue-400 transition-colors"
        >
          <Upload size={32} className="mx-auto text-gray-400 mb-2" />
          <p className="font-medium text-gray-700">
            {previewing ? "Reading file…" : file ? file.name : "Click to select a CSV file"}
          </p>
          <p className="text-sm text-gray-400 mt-1">CSV files only</p>
          <input ref={fileRef} type="file" accept=".csv" className="hidden" onChange={handleFileChange} onClick={(e) => { (e.target as HTMLInputElement).value = ""; }} />
        </div>

        {preview && !done && (
          <>
            {/* List type selector */}
            <div className="bg-white rounded-xl border border-gray-200 p-4 flex flex-col gap-3">
              <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider">
                Assign to List
              </p>
              {preview.matched_list && (
                <p className="text-sm text-green-600">
                  ✓ Auto-matched to <strong>{preview.matched_list.list_name}</strong> based on column headers
                </p>
              )}
              <div className="flex gap-2">
                <select
                  value={selectedListId ?? ""}
                  onChange={(e) => {
                    const id = Number(e.target.value);
                    setSelectedListId(id);
                    const picked = lists.find((l) => l.list_type_id === id);
                    if (picked?.is_append_only) setReplaceMode(false);
                    setShowNewList(false);
                  }}
                  className="flex-1 border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  <option value="">— Select list type —</option>
                  {lists.map((l) => (
                    <option key={l.list_type_id} value={l.list_type_id}>
                      {l.list_name}
                    </option>
                  ))}
                </select>
                <button
                  onClick={() => { setShowNewList((v) => { if (!v) setSelectedListId(null); return !v; }); }}
                  className="px-3 py-2 text-sm font-medium border border-blue-300 text-blue-600 rounded-lg hover:bg-blue-50 transition-colors whitespace-nowrap"
                >
                  + New List
                </button>
              </div>

              {showNewList && (
                <div className="border border-blue-200 bg-blue-50 rounded-lg p-4 flex flex-col gap-3">
                  <p className="text-xs font-semibold text-blue-700 uppercase tracking-wider">Create New List Type</p>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="text-xs text-gray-500 mb-1 block">List Name *</label>
                      <input
                        type="text"
                        value={newListName}
                        onChange={(e) => setNewListName(e.target.value)}
                        placeholder="e.g. K Service Candidates"
                        className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                    <div>
                      <label className="text-xs text-gray-500 mb-1 block">List Code * (short, no spaces)</label>
                      <input
                        type="text"
                        value={newListCode}
                        onChange={(e) => setNewListCode(e.target.value.toUpperCase().replace(/\s/g, "_"))}
                        placeholder="e.g. K_SERVICE"
                        className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                    <div>
                      <label className="text-xs text-gray-500 mb-1 block">Min Days Between Calls</label>
                      <input
                        type="number"
                        min={0}
                        value={newListDays}
                        onChange={(e) => setNewListDays(Number(e.target.value))}
                        className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                    <div className="flex items-end pb-1">
                      <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={newListAppend}
                          onChange={(e) => setNewListAppend(e.target.checked)}
                          className="h-4 w-4 rounded border-gray-300 text-blue-600"
                        />
                        Append-only list
                      </label>
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={handleCreateList}
                      disabled={creatingList}
                      className="px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700 disabled:opacity-40 transition-colors"
                    >
                      {creatingList ? "Creating…" : "Create & Select"}
                    </button>
                    <button
                      onClick={() => setShowNewList(false)}
                      className="px-4 py-2 border border-gray-300 rounded-lg text-sm hover:bg-gray-50 transition-colors"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Column mapping */}
            <div className="bg-white rounded-xl border border-gray-200 p-4">
              <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">
                Column Mapping
              </p>
              <div className="grid grid-cols-2 gap-3">
                {STANDARD_FIELDS.map((field) => (
                  <div key={field}>
                    <label className="text-xs text-gray-500 mb-1 block">{FIELD_LABELS[field]}</label>
                    <select
                      value={mapping[field] ?? ""}
                      onChange={(e) =>
                        setMapping((m) => ({ ...m, [field]: e.target.value }))
                      }
                      className="w-full border border-gray-300 rounded-md px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                    >
                      <option value="">— skip —</option>
                      {preview.columns.map((col) => (
                        <option key={col} value={col}>{col}</option>
                      ))}
                    </select>
                  </div>
                ))}
              </div>
            </div>

            {/* Preview rows */}
            <div className="bg-white rounded-xl border border-gray-200 p-4 overflow-x-auto">
              <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">
                Preview (first 5 rows)
              </p>
              <table className="text-xs w-full">
                <thead>
                  <tr>
                    {preview.columns.map((c) => (
                      <th key={c} className="text-left text-gray-400 font-medium pb-1 pr-4 whitespace-nowrap">{c}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {preview.preview_rows.map((row, i) => (
                    <tr key={i} className="border-t border-gray-100">
                      {preview.columns.map((c) => (
                        <td key={c} className="py-1 pr-4 text-gray-700 whitespace-nowrap">{String(row[c] ?? "")}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Replace mode toggle */}
            <div className={`bg-white rounded-xl border p-4 ${isAppendOnly ? "border-orange-200 bg-orange-50" : "border-gray-200"}`}>
              {isAppendOnly ? (
                <div>
                  <p className="text-sm font-semibold text-orange-800">Append-only list</p>
                  <p className="text-xs text-orange-700 mt-1">
                    This list is cumulative — new records are always added to the existing list. Replace mode is disabled to protect historical data.
                  </p>
                </div>
              ) : (
                <label className="flex items-start gap-3 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={replaceMode}
                    onChange={(e) => setReplaceMode(e.target.checked)}
                    className="mt-0.5 h-4 w-4 rounded border-gray-300 text-blue-600 focus:ring-blue-500"
                  />
                  <div>
                    <p className="text-sm font-medium text-gray-900">Replace existing list</p>
                    <p className="text-xs text-gray-500 mt-0.5">
                      Deactivates all current records on this list before uploading. Use for monthly refreshes where the new file is the complete current list (e.g. open recalls). Leave unchecked to add to the existing list.
                    </p>
                  </div>
                </label>
              )}
              {replaceMode && !isAppendOnly && (
                <p className="mt-2 text-xs text-amber-700 bg-amber-50 rounded-lg px-3 py-2">
                  Records not in this file will be removed from the queue. This cannot be undone.
                </p>
              )}
            </div>

            <button
              onClick={handleConfirm}
              disabled={uploading || !selectedListId}
              className="bg-blue-600 text-white rounded-lg py-3 font-semibold text-sm hover:bg-blue-700 disabled:opacity-40 transition-colors"
            >
              {uploading ? "Uploading…" : `Upload to ${lists.find(l => l.list_type_id === selectedListId)?.list_name ?? "selected list"}`}
            </button>
          </>
        )}

        {done && (
          <div className="bg-white rounded-xl border border-gray-200 p-8 text-center flex flex-col items-center gap-3">
            <CheckCircle size={40} className="text-green-500" />
            <p className="font-semibold text-gray-900 text-lg">Upload Complete</p>
            <p className="text-gray-500 text-sm">
              {done.inserted} records added · {done.skipped} skipped (invalid VIN)
            </p>
            <div className="flex gap-3 mt-2">
              <button
                onClick={() => { setFile(null); setPreview(null); setDone(null); }}
                className="px-4 py-2 border border-gray-300 rounded-lg text-sm hover:bg-gray-50"
              >
                Upload Another
              </button>
              <button
                onClick={() => router.push("/queue")}
                className="px-4 py-2 bg-blue-600 text-white rounded-lg text-sm hover:bg-blue-700"
              >
                Go to Queue
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
