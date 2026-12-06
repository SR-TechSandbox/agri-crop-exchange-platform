import {
  Activity,
  BarChart3,
  Clock,
  IndianRupee,
  Loader2,
  PackageCheck,
  RefreshCw,
  Scale,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../../api/client";
import { useI18n } from "../../i18n/I18nContext";
import { getCategoryTranslationKey } from "../../i18n/cropTranslations";
import type {
  BuyerGroupAnalyticsItem,
  BuyerType,
  CategoryAnalyticsItem,
  DashboardSummary,
} from "../../types/api";
import {
  buyerTypeBadgeClasses,
  buyerTypeLabel,
  formatInr,
  formatInrLakhs,
} from "../../utils/format";

const BUYER_COLORS: Record<BuyerType, string> = {
  APMC: "#4F46E5", // Indigo
  ENAM: "#0EA5E9", // Sky
  ONDC_SELLER_APP: "#10B981", // Emerald
  LOCAL_VENDOR: "#0D9488", // Teal
};

export function ExchangeDashboard() {
  const { t } = useI18n();
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [byCategory, setByCategory] = useState<CategoryAnalyticsItem[]>([]);
  const [byBuyerGroup, setByBuyerGroup] = useState<BuyerGroupAnalyticsItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAnalytics = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const [sum, cat, bg] = await Promise.all([
        api.getDashboardSummary(),
        api.getDashboardByCategory(),
        api.getDashboardByBuyerGroup(),
      ]);
      setSummary(sum);
      setByCategory(cat.items);
      setByBuyerGroup(bg.items);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAnalytics(false);
    const timer = setInterval(() => void loadAnalytics(true), 30000);
    return () => clearInterval(timer);
  }, [loadAnalytics]);

  const categoryChartData = byCategory.map((item) => ({
    category: t(getCategoryTranslationKey(item.category)),
    valueInr: Number(item.total_value_inr),
    volumeTonnes: Number(item.volume_tonnes),
    orders: item.order_count,
  }));

  const buyerPieData = byBuyerGroup.map((item) => ({
    name: buyerTypeLabel(item.buyer_type),
    buyerType: item.buyer_type,
    value: Number(item.total_value_inr),
    sharePct: Number(item.share_pct),
    orders: item.order_count,
    tonnes: Number(item.volume_tonnes),
  }));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-extrabold text-slate-900">
            {t("dashboardTitle")}
          </h2>
          <p className="text-xs text-slate-500">{t("dashboardSub")}</p>
        </div>
        <button
          type="button"
          onClick={() => void loadAnalytics(false)}
          className="tap-target inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-violet-600 bg-violet-600 px-4 text-xs font-bold text-white shadow-sm transition hover:bg-violet-700"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          {t("refresh")}
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
          {error}
        </div>
      )}

      {loading && !summary ? (
        <div className="flex items-center justify-center rounded-2xl border border-slate-200 bg-white py-16 text-slate-500">
          <Loader2 className="mr-2 h-5 w-5 animate-spin text-violet-600" />
          Loading exchange analytics...
        </div>
      ) : (
        summary && (
          <>
            {/* KPI Strip */}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm transition-all hover:border-violet-300 hover:shadow-md">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-500">
                  <PackageCheck className="h-3.5 w-3.5 text-violet-600" />
                  {t("ordersHandled")}
                </div>
                <div className="mt-1 text-2xl font-extrabold text-slate-900">
                  {summary.total_orders_handled.toLocaleString("en-IN")}
                </div>
              </div>

              <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm transition-all hover:border-violet-300 hover:shadow-md">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-500">
                  <IndianRupee className="h-3.5 w-3.5 text-violet-600" />
                  {t("totalTradeValue")}
                </div>
                <div className="mt-1 text-2xl font-extrabold text-violet-700">
                  {formatInrLakhs(summary.total_trade_value_inr)}
                </div>
              </div>

              <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm transition-all hover:border-violet-300 hover:shadow-md">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-500">
                  <Scale className="h-3.5 w-3.5 text-violet-600" />
                  {t("volumeTonnes")}
                </div>
                <div className="mt-1 text-2xl font-extrabold text-slate-900">
                  {Number(summary.total_volume_tonnes).toFixed(2)} T
                </div>
              </div>

              <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm transition-all hover:border-violet-300 hover:shadow-md">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-500">
                  <Activity className="h-3.5 w-3.5 text-[#10B981]" />
                  {t("activeOpenLots")}
                </div>
                <div className="mt-1 text-2xl font-extrabold text-[#10B981]">
                  {summary.active_open_lots}
                </div>
              </div>

              <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm transition-all hover:border-violet-300 hover:shadow-md">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-500">
                  <Clock className="h-3.5 w-3.5 text-indigo-600" />
                  {t("avgTimeToFill")}
                </div>
                <div className="mt-1 text-2xl font-extrabold text-slate-900">
                  {summary.avg_time_to_fill_secs.toFixed(1)}s
                </div>
              </div>

              <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm transition-all hover:border-violet-300 hover:shadow-md">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-500">
                  <BarChart3 className="h-3.5 w-3.5 text-violet-600" />
                  {t("singleDistSplit")}
                </div>
                <div className="mt-1 text-sm font-extrabold text-slate-900">
                  {summary.single_vs_distributed_split.single_count} (
                  {summary.single_vs_distributed_split.single_pct}%) /{" "}
                  {summary.single_vs_distributed_split.distributed_count} (
                  {summary.single_vs_distributed_split.distributed_pct}%)
                </div>
              </div>
            </div>

            {/* Charts Grid */}
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              {/* Trade Value by Crop Category */}
              <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition-all hover:border-violet-300 hover:shadow-md">
                <h3 className="text-sm font-bold text-slate-900">
                  {t("chartByCategory")}
                </h3>
                <div className="mt-3 h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={categoryChartData}
                      layout="vertical"
                      margin={{ top: 4, right: 16, left: 20, bottom: 4 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis
                        type="number"
                        tick={{ fontSize: 11 }}
                        tickFormatter={(v) => `₹${Math.round(v / 1000)}k`}
                      />
                      <YAxis
                        type="category"
                        dataKey="category"
                        width={120}
                        tick={{ fontSize: 11 }}
                      />
                      <Tooltip
                        formatter={(val: number, name: string) =>
                          name === "valueInr"
                            ? [formatInr(val, 0), "Trade Value"]
                            : [`${val} T`, "Volume"]
                        }
                      />
                      <Bar
                        dataKey="valueInr"
                        fill="#7C3AED"
                        radius={[0, 6, 6, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* Share of Trade by Participant Group */}
              <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition-all hover:border-violet-300 hover:shadow-md">
                <h3 className="text-sm font-bold text-slate-900">
                  {t("chartByBuyerGroup")}
                </h3>
                <div className="mt-2 grid grid-cols-1 items-center gap-3 sm:grid-cols-2">
                  <div className="h-56 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={
                            buyerPieData.some((d) => d.value > 0)
                              ? buyerPieData
                              : [{ name: "No Trades Yet", value: 1, buyerType: "APMC" as BuyerType }]
                          }
                          dataKey="value"
                          nameKey="name"
                          innerRadius={48}
                          outerRadius={80}
                          paddingAngle={3}
                        >
                          {(buyerPieData.some((d) => d.value > 0)
                            ? buyerPieData
                            : [{ name: "No Trades Yet", value: 1, buyerType: "APMC" as BuyerType }]
                          ).map((entry, idx) => (
                            <Cell
                              key={idx}
                              fill={
                                buyerPieData.some((d) => d.value > 0)
                                  ? BUYER_COLORS[entry.buyerType]
                                  : "#e2e8f0"
                              }
                            />
                          ))}
                        </Pie>
                        <Tooltip
                          formatter={(val: number) =>
                            buyerPieData.some((d) => d.value > 0)
                              ? formatInr(val, 0)
                              : "₹0"
                          }
                        />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>

                  <div className="space-y-2">
                    {byBuyerGroup.map((grp) => (
                      <div
                        key={grp.buyer_type}
                        className="flex items-center justify-between rounded-xl border border-slate-200/80 bg-slate-50 px-3 py-2 text-xs"
                      >
                        <div className="flex items-center gap-2">
                          <span
                            className="h-3 w-3 rounded-full"
                            style={{
                              backgroundColor: BUYER_COLORS[grp.buyer_type],
                            }}
                          />
                          <div>
                            <span
                              className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-bold ${buyerTypeBadgeClasses(
                                grp.buyer_type
                              )}`}
                            >
                              {buyerTypeLabel(grp.buyer_type)}
                            </span>
                            <div className="mt-0.5 text-[11px] text-slate-500">
                              {grp.order_count} orders ·{" "}
                              {Number(grp.volume_tonnes).toFixed(2)} T
                            </div>
                          </div>
                        </div>
                        <div className="text-right">
                          <div className="font-bold text-violet-700">
                            {grp.share_pct}%
                          </div>
                          <div className="text-[11px] text-slate-500">
                            {formatInrLakhs(grp.total_value_inr)}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </>
        )
      )}
    </div>
  );
}
