import React, { useEffect, useState } from "react";
import { CheckCircle2, Database, KeyRound, RefreshCw, ShieldCheck, X } from "lucide-react";
import { api } from "../api";
import type { ArtStatus } from "../types";

interface Props {
  onClose: () => void;
  onStatusChange: (status: ArtStatus) => void;
}

export const ArtIntegrationModal: React.FC<Props> = ({ onClose, onStatusChange }) => {
  const [status, setStatus] = useState<ArtStatus | null>(null);
  const [artApiKey, setArtApiKey] = useState("");
  const [artAgentRef, setArtAgentRef] = useState("");
  const [openaiKey, setOpenaiKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const load = async () => {
    const s = await api.getArtStatus();
    setStatus(s);
    onStatusChange(s);
  };

  useEffect(() => {
    load();
  }, []);

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      const s = await api.updateArtConfig({
        art_api_key: artApiKey || undefined,
        art_agent_ref: artAgentRef || undefined,
        openai_api_key: openaiKey || undefined,
      });
      setStatus(s);
      onStatusChange(s);
      setMessage("Configuration updated in running backend.");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Failed to save config");
    } finally {
      setBusy(false);
    }
  };

  const handleProvision = async () => {
    setBusy(true);
    setMessage("");
    try {
      const res = await api.provisionArtTables();
      setMessage(
        `${res.message} Created: ${res.tables_created.length ? res.tables_created.join(", ") : "0 new (already existed)"}`
      );
      await load();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Provisioning failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs">
      <div className="w-full max-w-2xl rounded-2xl bg-white shadow-2xl border border-slate-200 overflow-hidden max-h-[90vh] flex flex-col">
        <div className="flex items-center justify-between bg-slate-900 px-6 py-4 text-white">
          <div className="flex items-center gap-2.5">
            <Database className="h-5 w-5 text-teal-400" />
            <div>
              <h3 className="font-semibold text-base">ART Platform Integration</h3>
              <p className="text-xs text-slate-300">
                Tenant: {status?.tenant || "Shadow"} · Project: {status?.project || "MedicalArts"} · Env:{" "}
                {status?.environment || "Production"}
              </p>
            </div>
          </div>
          <button onClick={onClose} className="rounded-lg p-1 hover:bg-slate-800 cursor-pointer">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="p-6 overflow-y-auto space-y-5 text-sm">
          <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3.5 text-emerald-900 flex items-start gap-2.5">
            <ShieldCheck className="h-5 w-5 text-emerald-700 shrink-0 mt-0.5" />
            <div className="text-xs leading-relaxed">
              <strong>Read-Only Guarantee on Existing Data:</strong> Existing <code>clinic_*</code> Datalake tables and{" "}
              <code>Clinic Reception Agent</code> are never touched. Syncing only creates and writes to new{" "}
              <code>hospital_*</code> tables.
            </div>
          </div>

          {status && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="rounded-xl border border-slate-200 p-3 bg-slate-50">
                <div className="text-slate-500">API Key</div>
                <div className={`font-semibold mt-0.5 ${status.api_key_configured ? "text-emerald-700" : "text-amber-700"}`}>
                  {status.api_key_configured ? "Configured" : "Not Set"}
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 p-3 bg-slate-50">
                <div className="text-slate-500">Primary Storage</div>
                <div className={`font-semibold mt-0.5 ${status.datalake_reachable ? "text-emerald-700" : "text-amber-700"}`}>
                  {status.datalake_reachable ? "ART Datalake" : "SQLite Fallback"}
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 p-3 bg-slate-50">
                <div className="text-slate-500">hospital_* Tables</div>
                <div className="font-semibold mt-0.5 text-slate-800">
                  {status.hospital_tables_present.length} / {status.hospital_tables_total || 10} in ART
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 p-3 bg-slate-50">
                <div className="text-slate-500">Agent Lab WS</div>
                <div className={`font-semibold mt-0.5 ${status.playground_available ? "text-emerald-700" : "text-slate-600"}`}>
                  {status.playground_available ? "Available" : "Standby"}
                </div>
              </div>
            </div>
          )}

          <form onSubmit={handleSaveConfig} className="space-y-3 border-t border-slate-200 pt-4">
            <div className="flex items-center gap-2 font-semibold text-slate-800">
              <KeyRound className="h-4 w-4 text-teal-700" />
              <span>Connect Credentials (Runtime)</span>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">
                ART API Key (create in ART → Platform Settings → API Keys)
              </label>
              <input
                type="password"
                value={artApiKey}
                onChange={(e) => setArtApiKey(e.target.value)}
                placeholder="Paste ART Bearer / API Key..."
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-teal-600 focus:outline-none"
              />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  ART Agent Reference (optional ADK ID)
                </label>
                <input
                  value={artAgentRef}
                  onChange={(e) => setArtAgentRef(e.target.value)}
                  placeholder="artref_..."
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-teal-600 focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  OpenAI API Key (optional LLM enhancement)
                </label>
                <input
                  type="password"
                  value={openaiKey}
                  onChange={(e) => setOpenaiKey(e.target.value)}
                  placeholder="sk-..."
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-teal-600 focus:outline-none"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button
                type="submit"
                disabled={busy}
                className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
              >
                Save Credentials
              </button>
              <button
                type="button"
                onClick={handleProvision}
                disabled={busy || !status?.api_key_configured}
                className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2 text-xs font-medium text-white hover:bg-teal-800 disabled:opacity-40 cursor-pointer"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
                Provision & Sync new hospital_* Tables
              </button>
            </div>
          </form>

          {message && (
            <div className="rounded-lg bg-slate-100 border border-slate-200 px-3 py-2 text-xs text-slate-800 flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 text-teal-700 shrink-0" />
              <span>{message}</span>
            </div>
          )}

          {status && (
            <div className="text-xs text-slate-500 space-y-1 border-t border-slate-200 pt-3">
              <div>
                <strong>Project Key:</strong> <code>{status.project_key}</code>
              </div>
              <div>
                <strong>Datalake Endpoint:</strong>{" "}
                <code>{status.art_base_url}/api/{status.tenant}/datalake/v1/collections</code>
              </div>
              <div>
                <strong>New Schema Tables:</strong>{" "}
                {Object.keys({
                  ...(status.table_ids || {}),
                }).join(", ") || status.hospital_tables_missing.join(", ")}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
