import {
  AlertCircle,
  ArrowRight,
  Bookmark,
  Calendar,
  ChevronDown,
  ChevronRight,
  Clock,
  Edit3,
  History,
  Loader2,
  MapPin,
  MessageSquareText,
  PackageCheck,
  RefreshCw,
  RotateCcw,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../../api/client";
import { useI18n } from "../../i18n/I18nContext";
import { getLocalizedCropName } from "../../i18n/cropTranslations";
import type {
  BuyerType,
  CropGrade,
  EnrichedOrder,
  SellEventListItem,
} from "../../types/api";
import {
  buyerTypeBadgeClasses,
  buyerTypeLabel,
  formatCountdown,
  formatInr,
  formatKg,
  statusBadgeClasses,
} from "../../utils/format";

type OrdersSubTab = "live" | "today" | "history";

const SUCCESSFUL_STATUSES = "ACCEPTED,CONFIRMED,RENEGOTIATED_CONFIRMED";

interface FarmerOrdersViewProps {
  savedEventIds: string[];
  onOpenLotTracker: (eventId: string) => void;
  onOpenLotsCountChange?: (count: number) => void;
}

function computeNetPerKg(order: EnrichedOrder): number {
  const qty = Number(order.accepted_qty_kg);
  const total = Number(order.agreed_total_inr);
  if (!qty || Number.isNaN(qty) || Number.isNaN(total)) return 0;
  return total / qty;
}

function isWithinValidationWindow(order: EnrichedOrder, nowMs: number): boolean {
  return (
    (order.status === "ACCEPTED" || order.status === "RENEGOTIATED_CONFIRMED") &&
    new Date(order.validation_deadline).getTime() > nowMs
  );
}

interface OrderGroup {
  rootEventId: string;
  orders: EnrichedOrder[];
  latestCreatedAtMs: number;
  combinedQtyKg: number;
  combinedTotalInr: number;
  weightedAvgNetPerKg: number;
  earliestPickupDate: string;
  aggregatedStatus: string;
  buyerTypeCounts: { type: BuyerType; count: number }[];
}

function formatBuyerTypeCountLabel(type: BuyerType, count: number): string {
  const base = buyerTypeLabel(type);
  if (count <= 1) return base;
  if (type === "LOCAL_VENDOR") return `${count} Local Vendors`;
  if (type === "APMC") return `${count} APMCs`;
  if (type === "ENAM") return `${count} eNAMs`;
  return `${count} ${base}`;
}

function groupOrdersByRootEvent(orders: EnrichedOrder[]): OrderGroup[] {
  const buckets = new Map<string, EnrichedOrder[]>();
  for (const order of orders) {
    const key = order.root_event_id || order.event_id;
    const list = buckets.get(key);
    if (list) {
      list.push(order);
    } else {
      buckets.set(key, [order]);
    }
  }

  const groups: OrderGroup[] = [];
  for (const [rootEventId, rawList] of buckets.entries()) {
    const sortedOrders = [...rawList].sort(
      (a, b) =>
        new Date(a.created_at).getTime() - new Date(b.created_at).getTime()
    );
    const latestCreatedAtMs = Math.max(
      ...sortedOrders.map((o) => new Date(o.created_at).getTime())
    );
    const combinedQtyKg = sortedOrders.reduce(
      (sum, o) => sum + (Number(o.accepted_qty_kg) || 0),
      0
    );
    const combinedTotalInr = sortedOrders.reduce(
      (sum, o) => sum + (Number(o.agreed_total_inr) || 0),
      0
    );
    const weightedAvgNetPerKg =
      combinedQtyKg > 0 ? combinedTotalInr / combinedQtyKg : 0;

    const uniqueStatuses = new Set(sortedOrders.map((o) => o.status));
    const aggregatedStatus =
      uniqueStatuses.size === 1 ? sortedOrders[0].status : "MIXED";

    const typeCountMap = new Map<BuyerType, number>();
    for (const o of sortedOrders) {
      typeCountMap.set(o.buyer_type, (typeCountMap.get(o.buyer_type) ?? 0) + 1);
    }
    const buyerTypeCounts = Array.from(typeCountMap.entries()).map(
      ([type, count]) => ({ type, count })
    );

    groups.push({
      rootEventId,
      orders: sortedOrders,
      latestCreatedAtMs,
      combinedQtyKg,
      combinedTotalInr,
      weightedAvgNetPerKg,
      earliestPickupDate: sortedOrders[0].pickup_date,
      aggregatedStatus,
      buyerTypeCounts,
    });
  }

  groups.sort((a, b) => b.latestCreatedAtMs - a.latestCreatedAtMs);
  return groups;
}

function getEarliestActiveDeadline(
  orders: EnrichedOrder[],
  nowMs: number
): string | null {
  let best: string | null = null;
  let bestMs = Infinity;
  for (const o of orders) {
    if (isWithinValidationWindow(o, nowMs)) {
      const ms = new Date(o.validation_deadline).getTime();
      if (ms < bestMs) {
        bestMs = ms;
        best = o.validation_deadline;
      }
    }
  }
  return best;
}

interface OrderListResponsiveProps {
  groups: OrderGroup[];
  emptyMessage: string;
  nowMs: number;
  onSelectOrder: (order: EnrichedOrder) => void;
}

function OrderListResponsive({
  groups,
  emptyMessage,
  nowMs,
  onSelectOrder,
}: OrderListResponsiveProps) {
  const { t, lang } = useI18n();
  const [expandedRoots, setExpandedRoots] = useState<Record<string, boolean>>({});

  const toggleRoot = (rootEventId: string) => {
    setExpandedRoots((prev) => ({
      ...prev,
      [rootEventId]: !prev[rootEventId],
    }));
  };

  if (groups.length === 0) {
    return (
      <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
        {emptyMessage}
      </div>
    );
  }

  return (
    <>
      {/* Desktop table */}
      <div className="hidden overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm md:block">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-bold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Order / Event ID</th>
                <th className="px-4 py-3">Crop &amp; Grade</th>
                <th className="px-4 py-3">Buyer</th>
                <th className="px-4 py-3 text-right">Qty</th>
                <th className="px-4 py-3 text-right">Agreed Total</th>
                <th className="px-4 py-3">{t("pickupDateLabel")}</th>
                <th className="px-4 py-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {groups.map((group) => {
                if (group.orders.length === 1) {
                  const order = group.orders[0];
                  const localizedCrop = getLocalizedCropName(
                    order.commodity_name,
                    lang
                  );
                  const netKg = computeNetPerKg(order);
                  const inWindow = isWithinValidationWindow(order, nowMs);
                  return (
                    <tr
                      key={order.order_id}
                      onClick={() => onSelectOrder(order)}
                      className="cursor-pointer transition hover:bg-violet-50/50"
                    >
                      <td className="px-4 py-3 align-top">
                        <div className="font-mono font-bold text-slate-900">
                          #{order.order_id.slice(0, 8)}
                        </div>
                        <div className="mt-0.5 font-mono text-[11px] text-violet-700">
                          {order.event_id}
                        </div>
                      </td>
                      <td className="px-4 py-3 align-top">
                        <div className="font-bold text-slate-900">
                          {localizedCrop}
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-500">
                          {lang !== "en" ? `${order.commodity_name} · ` : ""}
                          Grade {order.grade} · PIN {order.pincode}
                        </div>
                      </td>
                      <td className="px-4 py-3 align-top">
                        <div className="font-semibold text-slate-900">
                          {order.buyer_name}
                        </div>
                        <span
                          className={`mt-1 inline-block rounded-full border px-2 py-0.5 text-[10px] font-bold ${buyerTypeBadgeClasses(
                            order.buyer_type
                          )}`}
                        >
                          {buyerTypeLabel(order.buyer_type)}
                        </span>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right align-top font-semibold text-slate-900">
                        {formatKg(order.accepted_qty_kg)}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right align-top">
                        <div className="font-extrabold text-emerald-700">
                          {formatInr(order.agreed_total_inr)}
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-500">
                          {formatInr(netKg)}/kg ({t("netPerKgLabel")})
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 align-top font-medium text-slate-700">
                        {order.pickup_date}
                      </td>
                      <td className="px-4 py-3 align-top">
                        <span
                          className={`inline-block rounded-full border px-2.5 py-0.5 text-[10px] font-bold ${statusBadgeClasses(
                            order.status
                          )}`}
                        >
                          {order.status}
                        </span>
                        {inWindow && (
                          <div className="mt-1 inline-flex items-center gap-1 text-[11px] font-semibold text-[#D97706]">
                            <Clock className="h-3 w-3" />
                            <span className="font-mono">
                              {formatCountdown(order.validation_deadline, nowMs)}
                            </span>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                }

                // Multi-buyer distributed parent lot row
                const lead = group.orders[0];
                const localizedCrop = getLocalizedCropName(
                  lead.commodity_name,
                  lang
                );
                const isExpanded = Boolean(expandedRoots[group.rootEventId]);
                const activeDeadline = getEarliestActiveDeadline(
                  group.orders,
                  nowMs
                );

                return (
                  <Fragment key={group.rootEventId}>
                    <tr
                      onClick={() => toggleRoot(group.rootEventId)}
                      className={`cursor-pointer transition ${
                        isExpanded
                          ? "bg-violet-50/70"
                          : "hover:bg-violet-50/50"
                      }`}
                    >
                      <td className="px-4 py-3 align-top">
                        <div className="flex items-center gap-1.5 font-mono font-bold text-slate-900">
                          {isExpanded ? (
                            <ChevronDown className="h-4 w-4 shrink-0 text-violet-700" />
                          ) : (
                            <ChevronRight className="h-4 w-4 shrink-0 text-violet-700" />
                          )}
                          <span>{group.rootEventId}</span>
                        </div>
                        <span className="mt-1 inline-block rounded-full border border-violet-300 bg-violet-100 px-2 py-0.5 text-[10px] font-bold text-violet-800">
                          {group.orders.length} {t("subOrdersLabel")}
                        </span>
                      </td>
                      <td className="px-4 py-3 align-top">
                        <div className="font-bold text-slate-900">
                          {localizedCrop}
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-500">
                          {lang !== "en" ? `${lead.commodity_name} · ` : ""}
                          Grade {lead.grade} · PIN {lead.pincode}
                        </div>
                      </td>
                      <td className="px-4 py-3 align-top">
                        <div className="font-semibold text-slate-900">
                          {group.orders.length} {t("buyersCountLabel")}
                        </div>
                        <div className="mt-1 flex flex-wrap gap-1">
                          {group.buyerTypeCounts.map(({ type, count }) => (
                            <span
                              key={type}
                              className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-bold ${buyerTypeBadgeClasses(
                                type
                              )}`}
                            >
                              {formatBuyerTypeCountLabel(type, count)}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right align-top font-bold text-slate-900">
                        {formatKg(group.combinedQtyKg)}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right align-top">
                        <div className="font-extrabold text-emerald-700">
                          {formatInr(group.combinedTotalInr)}
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-500">
                          {formatInr(group.weightedAvgNetPerKg)}/kg (
                          {t("avgNetLabel")})
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 align-top font-medium text-slate-700">
                        {group.earliestPickupDate}
                      </td>
                      <td className="px-4 py-3 align-top">
                        <span
                          className={`inline-block rounded-full border px-2.5 py-0.5 text-[10px] font-bold ${statusBadgeClasses(
                            group.aggregatedStatus
                          )}`}
                        >
                          {group.aggregatedStatus}
                        </span>
                        {activeDeadline && (
                          <div className="mt-1 inline-flex items-center gap-1 text-[11px] font-semibold text-[#D97706]">
                            <Clock className="h-3 w-3" />
                            <span className="font-mono">
                              {formatCountdown(activeDeadline, nowMs)}
                            </span>
                          </div>
                        )}
                      </td>
                    </tr>

                    {isExpanded && (
                      <tr>
                        <td colSpan={7} className="p-0">
                          <div className="border-l-4 border-violet-500 bg-violet-50/60 px-4 py-2.5">
                            <div className="divide-y divide-violet-200/70 rounded-xl border border-violet-200 bg-white">
                              {group.orders.map((sub) => {
                                const subNetKg = computeNetPerKg(sub);
                                const subInWindow = isWithinValidationWindow(
                                  sub,
                                  nowMs
                                );
                                return (
                                  <div
                                    key={sub.order_id}
                                    onClick={() => onSelectOrder(sub)}
                                    className="flex cursor-pointer flex-wrap items-center justify-between gap-3 px-3.5 py-2.5 text-xs transition hover:bg-violet-50/60"
                                  >
                                    <div className="min-w-[140px]">
                                      <div className="font-mono font-bold text-slate-900">
                                        #{sub.order_id.slice(0, 8)}
                                      </div>
                                      <div className="font-mono text-[11px] text-violet-700">
                                        {sub.event_id}
                                      </div>
                                    </div>

                                    <div className="min-w-[180px] flex-1">
                                      <div className="flex flex-wrap items-center gap-1.5">
                                        <span className="font-semibold text-slate-900">
                                          {sub.buyer_name}
                                        </span>
                                        <span
                                          className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${buyerTypeBadgeClasses(
                                            sub.buyer_type
                                          )}`}
                                        >
                                          {buyerTypeLabel(sub.buyer_type)}
                                        </span>
                                      </div>
                                    </div>

                                    <div className="text-right">
                                      <div className="font-semibold text-slate-900">
                                        {formatKg(sub.accepted_qty_kg)}
                                      </div>
                                      <div className="text-[11px] text-slate-500">
                                        {sub.pickup_date}
                                      </div>
                                    </div>

                                    <div className="min-w-[120px] text-right">
                                      <div className="font-extrabold text-emerald-700">
                                        {formatInr(sub.agreed_total_inr)}
                                      </div>
                                      <div className="text-[11px] text-slate-500">
                                        {formatInr(subNetKg)}/kg
                                      </div>
                                    </div>

                                    <div className="flex items-center gap-2">
                                      <div>
                                        <span
                                          className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-bold ${statusBadgeClasses(
                                            sub.status
                                          )}`}
                                        >
                                          {sub.status}
                                        </span>
                                        {subInWindow && (
                                          <div className="mt-0.5 flex items-center gap-1 text-[10px] font-semibold text-[#D97706]">
                                            <Clock className="h-3 w-3" />
                                            <span className="font-mono">
                                              {formatCountdown(
                                                sub.validation_deadline,
                                                nowMs
                                              )}
                                            </span>
                                          </div>
                                        )}
                                      </div>
                                      <button
                                        type="button"
                                        onClick={(e) => {
                                          e.stopPropagation();
                                          onSelectOrder(sub);
                                        }}
                                        className="cursor-pointer rounded-lg border border-violet-200 bg-violet-50 px-2.5 py-1 text-[11px] font-bold text-violet-700 transition hover:bg-violet-100"
                                      >
                                        Details →
                                      </button>
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Mobile stacked cards */}
      <div className="space-y-3 md:hidden">
        {groups.map((group) => {
          if (group.orders.length === 1) {
            const order = group.orders[0];
            const localizedCrop = getLocalizedCropName(
              order.commodity_name,
              lang
            );
            const netKg = computeNetPerKg(order);
            const inWindow = isWithinValidationWindow(order, nowMs);
            return (
              <button
                key={order.order_id}
                type="button"
                onClick={() => onSelectOrder(order)}
                className="w-full cursor-pointer rounded-2xl border border-slate-200 bg-white p-4 text-left shadow-sm transition-all hover:border-violet-300 hover:shadow-md"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
                      <span className="font-bold text-slate-700">
                        #{order.order_id.slice(0, 8)}
                      </span>
                      <span className="text-slate-400">·</span>
                      <span className="font-bold text-violet-700">
                        {order.event_id}
                      </span>
                    </div>
                    <h4 className="mt-1 text-sm font-extrabold text-slate-900">
                      {localizedCrop} · Grade {order.grade}
                    </h4>
                  </div>
                  <span
                    className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[10px] font-bold ${statusBadgeClasses(
                      order.status
                    )}`}
                  >
                    {order.status}
                  </span>
                </div>

                <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="font-semibold text-slate-800">
                    {order.buyer_name}
                  </span>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${buyerTypeBadgeClasses(
                      order.buyer_type
                    )}`}
                  >
                    {buyerTypeLabel(order.buyer_type)}
                  </span>
                </div>

                <div className="mt-3 grid grid-cols-3 gap-2 rounded-xl border border-slate-200/80 bg-slate-50 p-2.5 text-xs">
                  <div>
                    <div className="text-[10px] font-semibold text-slate-500">
                      Qty
                    </div>
                    <div className="font-bold text-slate-900">
                      {formatKg(order.accepted_qty_kg)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] font-semibold text-slate-500">
                      Agreed Total
                    </div>
                    <div className="font-extrabold text-emerald-700">
                      {formatInr(order.agreed_total_inr)}
                    </div>
                    <div className="text-[10px] text-slate-500">
                      {formatInr(netKg)}/kg
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] font-semibold text-slate-500">
                      {t("pickupDateLabel")}
                    </div>
                    <div className="font-semibold text-slate-900">
                      {order.pickup_date}
                    </div>
                  </div>
                </div>

                {inWindow && (
                  <div className="mt-2 flex items-center gap-1.5 text-xs font-semibold text-[#D97706]">
                    <Clock className="h-3.5 w-3.5" />
                    T-2m Validation:{" "}
                    <span className="font-mono">
                      {formatCountdown(order.validation_deadline, nowMs)}
                    </span>
                  </div>
                )}
              </button>
            );
          }

          // Multi-buyer distributed mobile card
          const lead = group.orders[0];
          const localizedCrop = getLocalizedCropName(lead.commodity_name, lang);
          const isExpanded = Boolean(expandedRoots[group.rootEventId]);
          const activeDeadline = getEarliestActiveDeadline(group.orders, nowMs);

          return (
            <div key={group.rootEventId} className="space-y-2">
              <button
                type="button"
                onClick={() => toggleRoot(group.rootEventId)}
                className={`w-full cursor-pointer rounded-2xl border bg-white p-4 text-left shadow-sm transition-all hover:border-violet-300 hover:shadow-md ${
                  isExpanded
                    ? "border-violet-400 ring-1 ring-violet-300"
                    : "border-slate-200"
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5 font-mono text-xs">
                      {isExpanded ? (
                        <ChevronDown className="h-4 w-4 shrink-0 text-violet-700" />
                      ) : (
                        <ChevronRight className="h-4 w-4 shrink-0 text-violet-700" />
                      )}
                      <span className="font-bold text-slate-900">
                        {group.rootEventId}
                      </span>
                      <span className="rounded-full border border-violet-300 bg-violet-100 px-2 py-0.5 font-sans text-[10px] font-bold text-violet-800">
                        {group.orders.length} {t("subOrdersLabel")}
                      </span>
                    </div>
                    <h4 className="mt-1 text-sm font-extrabold text-slate-900">
                      {localizedCrop} · Grade {lead.grade} · PIN {lead.pincode}
                    </h4>
                  </div>
                  <span
                    className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[10px] font-bold ${statusBadgeClasses(
                      group.aggregatedStatus
                    )}`}
                  >
                    {group.aggregatedStatus}
                  </span>
                </div>

                <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="font-semibold text-slate-800">
                    {group.orders.length} {t("buyersCountLabel")}
                  </span>
                  {group.buyerTypeCounts.map(({ type, count }) => (
                    <span
                      key={type}
                      className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${buyerTypeBadgeClasses(
                        type
                      )}`}
                    >
                      {formatBuyerTypeCountLabel(type, count)}
                    </span>
                  ))}
                </div>

                <div className="mt-3 grid grid-cols-3 gap-2 rounded-xl border border-slate-200/80 bg-slate-50 p-2.5 text-xs">
                  <div>
                    <div className="text-[10px] font-semibold text-slate-500">
                      Qty
                    </div>
                    <div className="font-bold text-slate-900">
                      {formatKg(group.combinedQtyKg)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] font-semibold text-slate-500">
                      Agreed Total
                    </div>
                    <div className="font-extrabold text-emerald-700">
                      {formatInr(group.combinedTotalInr)}
                    </div>
                    <div className="text-[10px] text-slate-500">
                      {formatInr(group.weightedAvgNetPerKg)}/kg{" "}
                      {t("avgNetLabel")}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] font-semibold text-slate-500">
                      {t("pickupDateLabel")}
                    </div>
                    <div className="font-semibold text-slate-900">
                      {group.earliestPickupDate}
                    </div>
                  </div>
                </div>

                {activeDeadline && (
                  <div className="mt-2 flex items-center gap-1.5 text-xs font-semibold text-[#D97706]">
                    <Clock className="h-3.5 w-3.5" />
                    T-2m Validation:{" "}
                    <span className="font-mono">
                      {formatCountdown(activeDeadline, nowMs)}
                    </span>
                  </div>
                )}
              </button>

              {isExpanded && (
                <div className="ml-2 space-y-2 rounded-xl border border-violet-200 border-l-4 border-l-violet-500 bg-violet-50/60 p-3">
                  {group.orders.map((sub) => {
                    const subNetKg = computeNetPerKg(sub);
                    const subInWindow = isWithinValidationWindow(sub, nowMs);
                    return (
                      <div
                        key={sub.order_id}
                        role="button"
                        tabIndex={0}
                        onClick={() => onSelectOrder(sub)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            onSelectOrder(sub);
                          }
                        }}
                        className="cursor-pointer rounded-xl border border-violet-200 bg-white p-3 text-xs shadow-sm transition hover:border-violet-400"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="font-mono">
                            <span className="font-bold text-slate-900">
                              #{sub.order_id.slice(0, 8)}
                            </span>
                            <span className="mx-1 text-slate-400">·</span>
                            <span className="font-bold text-violet-700">
                              {sub.event_id}
                            </span>
                          </div>
                          <span
                            className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${statusBadgeClasses(
                              sub.status
                            )}`}
                          >
                            {sub.status}
                          </span>
                        </div>

                        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                          <span className="font-semibold text-slate-900">
                            {sub.buyer_name}
                          </span>
                          <span
                            className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${buyerTypeBadgeClasses(
                              sub.buyer_type
                            )}`}
                          >
                            {buyerTypeLabel(sub.buyer_type)}
                          </span>
                        </div>

                        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2">
                          <div>
                            <span className="font-bold text-slate-900">
                              {formatKg(sub.accepted_qty_kg)}
                            </span>
                            <span className="mx-1.5 text-slate-400">·</span>
                            <span className="font-extrabold text-emerald-700">
                              {formatInr(sub.agreed_total_inr)}
                            </span>
                            <span className="ml-1 text-[11px] text-slate-500">
                              ({formatInr(subNetKg)}/kg)
                            </span>
                            <div className="mt-0.5 text-[11px] text-slate-500">
                              {sub.pickup_date}
                            </div>
                          </div>
                          <span className="font-bold text-violet-700">
                            Details →
                          </span>
                        </div>

                        {subInWindow && (
                          <div className="mt-1.5 flex items-center gap-1 text-[11px] font-semibold text-[#D97706]">
                            <Clock className="h-3 w-3" />
                            <span className="font-mono">
                              {formatCountdown(sub.validation_deadline, nowMs)}
                            </span>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </>
  );
}

interface OrderDetailsModalProps {
  order: EnrichedOrder;
  readOnly: boolean;
  nowMs: number;
  onClose: () => void;
  onActionCompleted: (message: string) => void;
}

function OrderDetailsModal({
  order,
  readOnly,
  nowMs,
  onClose,
  onActionCompleted,
}: OrderDetailsModalProps) {
  const { t, lang } = useI18n();
  const [showRenegForm, setShowRenegForm] = useState(false);
  const [renegTotal, setRenegTotal] = useState(order.agreed_total_inr);
  const [renegGrade, setRenegGrade] = useState<CropGrade | "">("");
  const [renegNotes, setRenegNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  const inWindow = !readOnly && isWithinValidationWindow(order, nowMs);
  const localizedCrop = getLocalizedCropName(order.commodity_name, lang);
  const netKg = computeNetPerKg(order);
  const createdDisplay = new Date(order.created_at).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short",
  });

  const handleRenegotiate = async () => {
    setBusy(true);
    setModalError(null);
    try {
      const payload: {
        agreed_total_inr?: number;
        grade?: CropGrade;
        notes?: string;
      } = {};
      if (renegTotal.trim()) payload.agreed_total_inr = Number(renegTotal);
      if (renegGrade) payload.grade = renegGrade;
      if (renegNotes.trim()) payload.notes = renegNotes.trim();
      await api.renegotiateOrder(order.order_id, payload);
      onActionCompleted(`Order #${order.order_id.slice(0, 8)} renegotiated and confirmed.`);
    } catch (err) {
      setModalError(err instanceof ApiError ? err.message : "Renegotiation failed");
    } finally {
      setBusy(false);
    }
  };

  const handleWithdraw = async () => {
    setBusy(true);
    setModalError(null);
    try {
      const res = await api.withdrawOrder(
        order.order_id,
        "Farmer withdrew within T-2m validation window"
      );
      onActionCompleted(
        res.republished_child_event_id
          ? `Order withdrawn. Freed ${formatKg(
              order.accepted_qty_kg
            )} re-published as child lot ${res.republished_child_event_id}.`
          : "Order withdrawn."
      );
    } catch (err) {
      setModalError(err instanceof ApiError ? err.message : "Withdraw failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/60 p-0 sm:items-center sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="order-detail-modal-title"
    >
      <div className="max-h-[92vh] w-full max-w-lg overflow-y-auto rounded-t-2xl bg-white p-5 shadow-2xl sm:rounded-2xl">
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 pb-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3
                id="order-detail-modal-title"
                className="text-base font-extrabold text-slate-900"
              >
                {t("orderDetailsTitle")} #{order.order_id.slice(0, 8)}
              </h3>
              <span
                className={`rounded-full border px-2.5 py-0.5 text-[10px] font-bold ${statusBadgeClasses(
                  order.status
                )}`}
              >
                {order.status}
              </span>
            </div>
            <p className="mt-0.5 font-mono text-xs text-slate-500">
              Event {order.event_id} · Root {order.root_event_id}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close order details"
            className="tap-target flex w-12 cursor-pointer items-center justify-center rounded-xl text-slate-500 hover:bg-slate-100"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-4 space-y-3 text-xs">
          {/* Commodity & Origin */}
          <div className="grid grid-cols-1 gap-2.5 rounded-xl border border-slate-200 bg-slate-50/70 p-3 sm:grid-cols-2">
            <div>
              <div className="text-[11px] font-semibold text-slate-500">
                Crop &amp; Quality
              </div>
              <div className="mt-0.5 text-sm font-bold text-slate-900">
                {localizedCrop} · Grade {order.grade}
              </div>
              <div className="text-[11px] text-slate-500">
                {lang !== "en" ? `${order.commodity_name} · ` : ""}
                {order.category}
              </div>
            </div>
            <div>
              <div className="text-[11px] font-semibold text-slate-500">
                Source Location
              </div>
              <div className="mt-0.5 flex items-center gap-1 text-sm font-bold text-slate-900">
                <MapPin className="h-3.5 w-3.5 shrink-0 text-violet-600" />
                PIN {order.pincode}
              </div>
              <div className="text-[11px] text-slate-500">
                {order.district || "Karnataka"}
              </div>
            </div>
          </div>

          {/* Buyer */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white p-3">
            <div>
              <div className="text-[11px] font-semibold text-slate-500">Buyer</div>
              <div className="mt-0.5 text-sm font-bold text-slate-900">
                {order.buyer_name}
              </div>
            </div>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${buyerTypeBadgeClasses(
                order.buyer_type
              )}`}
            >
              {buyerTypeLabel(order.buyer_type)}
            </span>
          </div>

          {/* Pricing & Logistics Breakdown */}
          <div className="space-y-1.5 rounded-xl border border-slate-200 bg-slate-50 p-3">
            <div className="flex items-center justify-between">
              <span className="text-slate-600">Accepted Quantity</span>
              <span className="font-bold text-slate-900">
                {formatKg(order.accepted_qty_kg)}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-600">Gross Price</span>
              <span className="font-semibold text-slate-900">
                {formatInr(order.gross_price_per_kg)}/kg
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-600">Logistics Cost</span>
              <span className="font-semibold text-[#E11D48]">
                -{formatInr(order.logistics_cost_inr)}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-600">Agreed Net Rate</span>
              <span className="font-semibold text-slate-900">
                {formatInr(netKg)}/kg
              </span>
            </div>
            <div className="my-1 border-t border-slate-200" />
            <div className="flex items-center justify-between">
              <span className="font-bold text-slate-900">Agreed Total</span>
              <span className="text-base font-extrabold text-emerald-700">
                {formatInr(order.agreed_total_inr)}
              </span>
            </div>
          </div>

          {/* Pickup & Timestamps */}
          <div className="grid grid-cols-2 gap-2.5 rounded-xl border border-slate-200 bg-white p-3">
            <div>
              <div className="text-[11px] font-semibold text-slate-500">
                {t("pickupDateLabel")} (IST)
              </div>
              <div className="mt-0.5 flex items-center gap-1 font-bold text-slate-900">
                <Calendar className="h-3.5 w-3.5 text-violet-600" />
                {order.pickup_date}
              </div>
            </div>
            <div>
              <div className="text-[11px] font-semibold text-slate-500">
                Order Created (IST)
              </div>
              <div className="mt-0.5 font-semibold text-slate-800">
                {createdDisplay}
              </div>
            </div>
          </div>

          {order.notes && (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-slate-700">
              <span className="font-bold text-slate-900">Notes:</span> {order.notes}
            </div>
          )}

          {modalError && (
            <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-rose-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{modalError}</span>
            </div>
          )}

          {inWindow && (
            <div className="space-y-3 rounded-xl border border-amber-200 bg-[#FFFBEB] p-3">
              <div className="flex items-center gap-1.5 font-semibold text-[#D97706]">
                <Clock className="h-4 w-4" />
                T-2m Validation Window Remaining:{" "}
                <span className="font-mono font-bold">
                  {formatCountdown(order.validation_deadline, nowMs)}
                </span>
              </div>

              {!showRenegForm ? (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setShowRenegForm(true)}
                    className="tap-target inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-violet-600 bg-white px-3 text-xs font-bold text-violet-700 transition hover:bg-violet-50 disabled:opacity-60"
                  >
                    <Edit3 className="h-4 w-4" />
                    Renegotiate
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleWithdraw()}
                    className="tap-target inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-rose-300 bg-rose-50 px-3 text-xs font-bold text-rose-800 transition hover:bg-rose-100 disabled:opacity-60"
                  >
                    <RotateCcw className="h-4 w-4" />
                    {busy ? "Withdrawing..." : "Withdraw"}
                  </button>
                </div>
              ) : (
                <div className="space-y-2.5 border-t border-amber-200 pt-2.5">
                  <div>
                    <label className="block text-[11px] font-semibold text-slate-700">
                      Updated Agreed Total (₹)
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      value={renegTotal}
                      onChange={(e) => setRenegTotal(e.target.value)}
                      className="tap-target mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm focus:border-violet-600 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold text-slate-700">
                      Revised Grade (Optional)
                    </label>
                    <select
                      value={renegGrade}
                      onChange={(e) => setRenegGrade(e.target.value as CropGrade | "")}
                      className="tap-target mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm focus:border-violet-600 focus:outline-none"
                    >
                      <option value="">Keep original grade</option>
                      <option value="A">Grade A (Premium)</option>
                      <option value="B">Grade B (Standard)</option>
                      <option value="C">Grade C (Fair)</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold text-slate-700">
                      Notes (Zero-PII)
                    </label>
                    <input
                      type="text"
                      value={renegNotes}
                      onChange={(e) => setRenegNotes(e.target.value)}
                      placeholder="e.g. Moisture adjustment agreed at weighbridge"
                      className="tap-target mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm focus:border-violet-600 focus:outline-none"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      onClick={() => setShowRenegForm(false)}
                      className="tap-target cursor-pointer rounded-xl border border-slate-300 bg-white text-xs font-bold text-slate-700 hover:bg-slate-50"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleRenegotiate()}
                      className="tap-target cursor-pointer rounded-xl bg-violet-600 text-xs font-bold text-white hover:bg-violet-700 disabled:opacity-60"
                    >
                      {busy ? "Saving..." : "Confirm"}
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={onClose}
          className="tap-target mt-4 w-full cursor-pointer rounded-xl border border-slate-300 bg-white text-xs font-bold text-slate-700 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition hover:border-violet-300 hover:bg-violet-50 hover:text-violet-700"
        >
          Close
        </button>
      </div>
    </div>
  );
}

export function FarmerOrdersView({
  savedEventIds,
  onOpenLotTracker,
  onOpenLotsCountChange,
}: FarmerOrdersViewProps) {
  const { t, lang } = useI18n();
  const [subTab, setSubTab] = useState<OrdersSubTab>("live");
  const [openLots, setOpenLots] = useState<SellEventListItem[]>([]);
  const [todayOrders, setTodayOrders] = useState<EnrichedOrder[]>([]);
  const [historyOrders, setHistoryOrders] = useState<EnrichedOrder[]>([]);
  const [historySearch, setHistorySearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [selectedOrder, setSelectedOrder] = useState<{
    order: EnrichedOrder;
    readOnly: boolean;
  } | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  const savedSet = useMemo(() => new Set(savedEventIds), [savedEventIds]);

  const loadLiveLots = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      try {
        const lots = await api.listSellEvents("OPEN");
        setOpenLots(lots);
        onOpenLotsCountChange?.(lots.length);
        setError(null);
      } catch (err) {
        if (!silent) {
          setError(err instanceof Error ? err.message : "Failed to load open lots");
        }
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [onOpenLotsCountChange]
  );

  const loadTodayOrders = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const rows = await api.listOrders({
        scope: "today",
        status: SUCCESSFUL_STATUSES,
      });
      setTodayOrders(rows);
      setError(null);
    } catch (err) {
      if (!silent) {
        setError(err instanceof Error ? err.message : "Failed to load today's orders");
      }
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  const loadHistoryOrders = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const rows = await api.listOrders({
        scope: "history",
        status: SUCCESSFUL_STATUSES,
      });
      setHistoryOrders(rows);
      setError(null);
    } catch (err) {
      if (!silent) {
        setError(err instanceof Error ? err.message : "Failed to load order history");
      }
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  const refreshActiveTab = useCallback(
    async (silent = false) => {
      if (subTab === "live") {
        await loadLiveLots(silent);
      } else if (subTab === "today") {
        await loadTodayOrders(silent);
      } else {
        await loadHistoryOrders(silent);
      }
    },
    [subTab, loadLiveLots, loadTodayOrders, loadHistoryOrders]
  );

  useEffect(() => {
    void refreshActiveTab(false);
  }, [refreshActiveTab]);

  // Auto-refresh Live Quotes tab every 5s
  useEffect(() => {
    if (subTab !== "live") return;
    const timer = setInterval(() => {
      void loadLiveLots(true);
    }, 5000);
    return () => clearInterval(timer);
  }, [subTab, loadLiveLots]);

  const todayGroups = useMemo(
    () => groupOrdersByRootEvent(todayOrders),
    [todayOrders]
  );

  const todayStats = useMemo(() => {
    let totalQty = 0;
    let totalValue = 0;
    for (const o of todayOrders) {
      totalQty += Number(o.accepted_qty_kg) || 0;
      totalValue += Number(o.agreed_total_inr) || 0;
    }
    return {
      lotsCount: todayGroups.length,
      subOrdersCount: todayOrders.length,
      totalQty,
      totalValue,
    };
  }, [todayOrders, todayGroups]);

  const historyGroups = useMemo(
    () => groupOrdersByRootEvent(historyOrders),
    [historyOrders]
  );

  const filteredHistoryGroups = useMemo(() => {
    const q = historySearch.trim().toLowerCase();
    if (!q) return historyGroups;
    return historyGroups.filter((group) => {
      const lead = group.orders[0];
      const localized = getLocalizedCropName(lead.commodity_name, lang).toLowerCase();
      const parentMatches =
        group.rootEventId.toLowerCase().includes(q) ||
        lead.commodity_name.toLowerCase().includes(q) ||
        localized.includes(q) ||
        lead.pincode.toLowerCase().includes(q);
      if (parentMatches) return true;
      return group.orders.some(
        (o) =>
          o.order_id.toLowerCase().includes(q) ||
          o.event_id.toLowerCase().includes(q) ||
          o.buyer_name.toLowerCase().includes(q) ||
          o.pincode.toLowerCase().includes(q)
      );
    });
  }, [historyGroups, historySearch, lang]);

  return (
    <div className="space-y-4">
      {/* Sub-navigation bar + Manual Refresh */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="grid flex-1 grid-cols-1 gap-1.5 rounded-xl border border-slate-200 bg-slate-100 p-1.5 sm:grid-cols-3">
          {(
            [
              {
                id: "live" as const,
                label: t("subTabLiveQuotes"),
                icon: Sparkles,
                badge: openLots.length > 0 ? openLots.length : null,
              },
              {
                id: "today" as const,
                label: t("subTabTodaysOrders"),
                icon: PackageCheck,
                badge: todayGroups.length > 0 ? todayGroups.length : null,
              },
              {
                id: "history" as const,
                label: t("subTabOrderHistory"),
                icon: History,
                badge: null,
              },
            ]
          ).map(({ id, label, icon: Icon, badge }) => {
            const active = subTab === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => setSubTab(id)}
                className={`tap-target flex cursor-pointer items-center justify-center gap-1.5 rounded-lg border px-2.5 py-2 text-xs transition-all ${
                  active
                    ? "border-violet-800 bg-violet-700 font-semibold text-white shadow-md ring-2 ring-violet-300/60"
                    : "border-violet-300 bg-violet-100/80 font-medium text-violet-900 hover:bg-violet-200/80"
                }`}
              >
                <Icon className="h-3.5 w-3.5 shrink-0" />
                <span className="truncate">{label}</span>
                {badge !== null && (
                  <span
                    className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold leading-none ${
                      active
                        ? "bg-white/20 text-white"
                        : "bg-violet-200 text-violet-900"
                    }`}
                  >
                    {badge}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <button
          type="button"
          onClick={() => void refreshActiveTab(false)}
          className="tap-target inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 text-xs font-semibold text-slate-700 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition-all hover:border-violet-300 hover:bg-violet-50 hover:text-violet-700"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          <span>{t("refresh")}</span>
        </button>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {actionMsg && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs font-medium text-emerald-900">
          {actionMsg}
        </div>
      )}

      {loading &&
      ((subTab === "live" && openLots.length === 0) ||
        (subTab === "today" && todayOrders.length === 0) ||
        (subTab === "history" && historyOrders.length === 0)) ? (
        <div className="flex items-center justify-center rounded-2xl border border-slate-200 bg-white py-14 text-sm text-slate-500">
          <Loader2 className="mr-2 h-5 w-5 animate-spin text-violet-600" />
          Loading...
        </div>
      ) : (
        <>
          {/* SUB-TAB A: Live Quotes (Active Open Lots) */}
          {subTab === "live" && (
            <div className="space-y-3">
              {openLots.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
                  {t("noLiveOpenLots")}
                </div>
              ) : (
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  {openLots.map((lot) => {
                    const isSaved = savedSet.has(lot.event_id);
                    const localizedCrop = getLocalizedCropName(lot.commodity_name, lang);
                    const quoteLabel =
                      lot.quote_count === 1
                        ? t("quotesBadgeSingular")
                        : t("quotesBadgePlural");
                    return (
                      <div
                        key={lot.event_id}
                        role="button"
                        tabIndex={0}
                        onClick={() => onOpenLotTracker(lot.event_id)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            onOpenLotTracker(lot.event_id);
                          }
                        }}
                        className={`flex cursor-pointer flex-col justify-between rounded-2xl border bg-white p-4 shadow-sm transition-all hover:border-violet-400 hover:shadow-md ${
                          isSaved
                            ? "border-violet-400 bg-violet-50/30 ring-1 ring-violet-300"
                            : "border-slate-200"
                        }`}
                      >
                        <div>
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="font-mono text-xs font-bold text-violet-700">
                                  {lot.event_id}
                                </span>
                                {isSaved && (
                                  <span className="inline-flex items-center gap-1 rounded-full border border-violet-200 bg-violet-100 px-2 py-0.5 text-[10px] font-bold text-violet-800">
                                    <Bookmark className="h-2.5 w-2.5" />
                                    {t("savedLotBadge")}
                                  </span>
                                )}
                              </div>
                              <h4 className="mt-1 text-base font-extrabold text-slate-900">
                                {localizedCrop}
                                {lang !== "en" && (
                                  <span className="ml-1.5 text-xs font-medium text-slate-500">
                                    ({lot.commodity_name})
                                  </span>
                                )}
                              </h4>
                            </div>

                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-bold text-slate-700">
                                Grade {lot.grade}
                              </span>
                              <span
                                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${
                                  lot.quote_count > 0
                                    ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                                    : "border-slate-200 bg-slate-100 text-slate-600"
                                }`}
                              >
                                <MessageSquareText className="h-3 w-3" />
                                {lot.quote_count} {quoteLabel}
                              </span>
                            </div>
                          </div>

                          <div className="mt-3 grid grid-cols-3 gap-2 rounded-xl border border-slate-200/80 bg-slate-50 p-2.5 text-xs">
                            <div>
                              <div className="text-[10px] font-semibold text-slate-500">
                                Pincode
                              </div>
                              <div className="mt-0.5 flex items-center gap-1 font-bold text-slate-900">
                                <MapPin className="h-3 w-3 shrink-0 text-violet-600" />
                                {lot.pincode}
                              </div>
                            </div>
                            <div>
                              <div className="text-[10px] font-semibold text-slate-500">
                                Rem / Total
                              </div>
                              <div className="mt-0.5 font-bold text-slate-900">
                                {formatKg(lot.remaining_qty_kg)} /{" "}
                                {formatKg(lot.quantity_kg)}
                              </div>
                            </div>
                            <div>
                              <div className="text-[10px] font-semibold text-slate-500">
                                Freeze (T-5m)
                              </div>
                              <div className="mt-0.5 flex items-center gap-1 font-mono font-bold text-[#D97706]">
                                <Clock className="h-3 w-3 shrink-0" />
                                {formatCountdown(lot.freeze_at, nowMs)}
                              </div>
                            </div>
                          </div>
                        </div>

                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onOpenLotTracker(lot.event_id);
                          }}
                          className="tap-target mt-3 flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-xl bg-violet-600 px-3 text-xs font-bold text-white shadow-sm transition hover:bg-violet-700"
                        >
                          <span>{t("viewLiveQuotesAccept")}</span>
                          <ArrowRight className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* SUB-TAB B: Today's Successful Orders */}
          {subTab === "today" && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm">
                  <div className="text-[11px] font-semibold text-slate-500">
                    {t("totalLotsToday")}
                  </div>
                  <div className="mt-1 flex items-baseline gap-2">
                    <span className="text-2xl font-extrabold text-slate-900">
                      {todayStats.lotsCount}
                    </span>
                    {todayStats.subOrdersCount > todayStats.lotsCount && (
                      <span className="text-xs font-semibold text-violet-700">
                        ({todayStats.subOrdersCount}{" "}
                        {t("subOrdersLabel").toLowerCase()})
                      </span>
                    )}
                  </div>
                </div>
                <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm">
                  <div className="text-[11px] font-semibold text-slate-500">
                    {t("totalQtySold")}
                  </div>
                  <div className="mt-1 text-2xl font-extrabold text-violet-700">
                    {formatKg(todayStats.totalQty)}
                  </div>
                </div>
                <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm">
                  <div className="text-[11px] font-semibold text-slate-500">
                    {t("totalAgreedValue")}
                  </div>
                  <div className="mt-1 text-2xl font-extrabold text-emerald-700">
                    {formatInr(todayStats.totalValue)}
                  </div>
                </div>
              </div>

              <OrderListResponsive
                groups={todayGroups}
                emptyMessage={t("noTodaysOrders")}
                nowMs={nowMs}
                onSelectOrder={(order) =>
                  setSelectedOrder({ order, readOnly: false })
                }
              />
            </div>
          )}

          {/* SUB-TAB C: Order History */}
          {subTab === "history" && (
            <div className="space-y-3">
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  value={historySearch}
                  onChange={(e) => setHistorySearch(e.target.value)}
                  placeholder={t("orderHistorySearchPlaceholder")}
                  className="tap-target w-full rounded-xl border border-slate-300 bg-white pl-9 pr-3 text-sm focus:border-violet-600 focus:outline-none"
                />
              </div>

              <OrderListResponsive
                groups={filteredHistoryGroups}
                emptyMessage={t("noOrderHistory")}
                nowMs={nowMs}
                onSelectOrder={(order) =>
                  setSelectedOrder({ order, readOnly: true })
                }
              />
            </div>
          )}
        </>
      )}

      {selectedOrder && (
        <OrderDetailsModal
          order={selectedOrder.order}
          readOnly={selectedOrder.readOnly}
          nowMs={nowMs}
          onClose={() => setSelectedOrder(null)}
          onActionCompleted={(msg) => {
            setSelectedOrder(null);
            setActionMsg(msg);
            void refreshActiveTab(true);
            void loadLiveLots(true);
          }}
        />
      )}
    </div>
  );
}
