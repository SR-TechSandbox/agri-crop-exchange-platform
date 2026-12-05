import { Check, Loader2, RefreshCw, X } from "lucide-react";
import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { SystemConfigItem } from "../types/api";

interface ConfigDrawerProps {
  open: boolean;
  onClose: () => void;
}

const FRIENDLY_LABELS: Record<string, string> = {
  logistics_base_handling_per_quintal: "Base Handling (₹ / quintal)",
  logistics_rate_per_km_per_tonne: "Transport Rate (₹ / km / tonne)",
  min_intra_town_distance_km: "Intra-Town Distance Floor (km)",
  sim_publish_window_mins: "Publish Window (mins)",
  sim_freeze_window_mins: "Freeze Window (mins)",
  sim_validation_window_mins: "Validation Window T-2m (mins)",
  surplus_discount_min_pct: "Surplus Discount Min (%)",
  surplus_discount_max_pct: "Surplus Discount Max (%)",
  single_sell_threshold_kg: "Single vs Distributed Threshold (kg)",
  default_apmc_radius_km: "Default APMC Radius (km)",
  default_apmc_max_buyers: "Default APMC Max Buyers",
  default_local_radius_km: "Default Local/ONDC Radius (km)",
  default_local_max_buyers: "Default Local/ONDC Max Buyers",
};

export function ConfigDrawer({ open, onClose }: ConfigDrawerProps) {
  const [items, setItems] = useState<SystemConfigItem[]>([]);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [savedKey, setSavedKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadConfig = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getSystemConfig();
      setItems(res.items);
      const nextDrafts: Record<string, string> = {};
      res.items.forEach((item) => {
        nextDrafts[item.config_key] = item.config_value;
      });
      setDrafts(nextDrafts);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load config");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open) {
      void loadConfig();
    }
  }, [open]);

  if (!open) return null;

  const handleSave = async (key: string) => {
    const raw = drafts[key];
    const num = Number(raw);
    if (Number.isNaN(num)) {
      setError(`Invalid numeric value for ${key}`);
      return;
    }
    setSavingKey(key);
    setError(null);
    try {
      const updated = await api.updateSystemConfig(key, num);
      setItems((prev) =>
        prev.map((item) => (item.config_key === key ? updated : item))
      );
      setDrafts((prev) => ({ ...prev, [key]: updated.config_value }));
      setSavedKey(key);
      setTimeout(() => setSavedKey(null), 1800);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to update parameter"
      );
    } finally {
      setSavingKey(null);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-slate-900/50"
      role="dialog"
      aria-modal="true"
      aria-labelledby="config-drawer-title"
    >
      <div className="flex h-full w-full max-w-md flex-col bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div>
            <h2
              id="config-drawer-title"
              className="text-lg font-bold text-slate-900"
            >
              Simulator Parameters
            </h2>
            <p className="text-xs text-slate-500">
              Live tuning backed by <code>/api/v1/config</code>
            </p>
          </div>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => void loadConfig()}
              aria-label="Reload configuration"
              className="tap-target flex w-12 items-center justify-center rounded-xl text-slate-500 hover:bg-slate-100"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close config drawer"
              className="tap-target flex w-12 items-center justify-center rounded-xl text-slate-500 hover:bg-slate-100"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {error && (
          <div className="mx-5 mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
            {error}
          </div>
        )}

        <div className="flex-1 space-y-3 overflow-y-auto p-5">
          {loading && items.length === 0 ? (
            <div className="flex items-center justify-center py-12 text-slate-500">
              <Loader2 className="mr-2 h-5 w-5 animate-spin" />
              Loading simulator parameters...
            </div>
          ) : (
            items.map((item) => {
              const changed = drafts[item.config_key] !== item.config_value;
              const isSaving = savingKey === item.config_key;
              const isSaved = savedKey === item.config_key;
              return (
                <div
                  key={item.config_key}
                  className="rounded-xl border border-slate-200 bg-slate-50/70 p-3"
                >
                  <label
                    htmlFor={`cfg-${item.config_key}`}
                    className="block text-sm font-semibold text-slate-800"
                  >
                    {FRIENDLY_LABELS[item.config_key] ?? item.config_key}
                  </label>
                  {item.description && (
                    <p className="mt-0.5 text-xs text-slate-500">
                      {item.description}
                    </p>
                  )}
                  <div className="mt-2 flex items-center gap-2">
                    <input
                      id={`cfg-${item.config_key}`}
                      type="number"
                      step="any"
                      value={drafts[item.config_key] ?? item.config_value}
                      onChange={(e) =>
                        setDrafts((prev) => ({
                          ...prev,
                          [item.config_key]: e.target.value,
                        }))
                      }
                      className="tap-target w-full rounded-xl border border-slate-300 bg-white px-3 text-sm font-medium text-slate-900 focus:border-emerald-600 focus:outline-none"
                    />
                    <button
                      type="button"
                      disabled={isSaving || !changed}
                      onClick={() => void handleSave(item.config_key)}
                      className={`tap-target shrink-0 rounded-xl px-4 text-xs font-semibold transition ${
                        isSaved
                          ? "bg-emerald-600 text-white"
                          : changed
                            ? "bg-emerald-600 text-white hover:bg-emerald-700"
                            : "bg-slate-200 text-slate-500"
                      }`}
                    >
                      {isSaving ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : isSaved ? (
                        <Check className="h-4 w-4" />
                      ) : (
                        "Save"
                      )}
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
