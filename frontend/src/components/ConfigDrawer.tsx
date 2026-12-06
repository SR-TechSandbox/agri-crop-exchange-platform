import { Loader2, Lock, RefreshCw, X } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api/client";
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
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadConfig = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getSystemConfig();
      setItems(res.items);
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
              Active exchange rules from <code>/api/v1/config</code>
            </p>
          </div>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => void loadConfig()}
              aria-label="Reload configuration"
              className="tap-target flex w-12 cursor-pointer items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition-all hover:border-violet-300 hover:bg-violet-50 hover:text-violet-700"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close config drawer"
              className="tap-target flex w-12 cursor-pointer items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 transition-all hover:border-slate-300 hover:bg-slate-100"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        <div className="mx-5 mt-4 flex items-center gap-2 rounded-xl border border-violet-200 bg-violet-50 px-3 py-2 text-xs font-semibold text-violet-900">
          <Lock className="h-3.5 w-3.5 shrink-0 text-violet-700" />
          <span>Read-only · Managed via backend configuration</span>
        </div>

        {error && (
          <div className="mx-5 mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
            {error}
          </div>
        )}

        <div className="flex-1 space-y-2.5 overflow-y-auto p-5">
          {loading && items.length === 0 ? (
            <div className="flex items-center justify-center py-12 text-slate-500">
              <Loader2 className="mr-2 h-5 w-5 animate-spin text-violet-600" />
              Loading simulator parameters...
            </div>
          ) : (
            items.map((item) => (
              <div
                key={item.config_key}
                className="rounded-xl border border-slate-200 bg-slate-50/70 p-3"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-slate-800">
                      {FRIENDLY_LABELS[item.config_key] ?? item.config_key}
                    </div>
                    <div className="mt-0.5 font-mono text-[11px] text-slate-400">
                      {item.config_key}
                    </div>
                  </div>
                  <span className="shrink-0 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-mono text-sm font-bold text-violet-900 shadow-[0_1px_2px_rgba(0,0,0,0.04)]">
                    {item.config_value}
                  </span>
                </div>
                {item.description && (
                  <p className="mt-1.5 text-xs text-slate-500">
                    {item.description}
                  </p>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
