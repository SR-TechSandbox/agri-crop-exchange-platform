import {
  AlertCircle,
  Calendar,
  Clock,
  Edit3,
  Loader2,
  MapPin,
  RefreshCw,
  RotateCcw,
  Sprout,
  X,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../../api/client";
import { useI18n } from "../../i18n/I18nContext";
import { getLocalizedCropName } from "../../i18n/cropTranslations";
import type { CropGrade, EnrichedOrder } from "../../types/api";
import {
  formatCountdown,
  formatInr,
  formatKg,
  statusBadgeClasses,
} from "../../utils/format";

type OrderScopeFilter = "all" | "today";

interface BuyerOrdersTableProps {
  buyerId: number | null;
  nowMs: number;
  refreshSignal?: number;
  onOrderCountChange?: (count: number) => void;
  onOrderUpdated?: () => void;
}

interface BuyerOrderDetailsModalProps {
  order: EnrichedOrder;
  nowMs: number;
  onClose: () => void;
  onActionSuccess: (message: string) => void;
}

function BuyerOrderDetailsModal({
  order,
  nowMs,
  onClose,
  onActionSuccess,
}: BuyerOrderDetailsModalProps) {
  const { t, lang } = useI18n();
  const [showReneg, setShowReneg] = useState(false);
  const [renegTotal, setRenegTotal] = useState(order.agreed_total_inr);
  const [renegGrade, setRenegGrade] = useState<CropGrade | "">("");
  const [renegNotes, setRenegNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  const deadlineMs = new Date(order.validation_deadline).getTime();
  const canValidate = order.status === "ACCEPTED" && deadlineMs > nowMs;
  const localizedCrop = getLocalizedCropName(order.commodity_name, lang);
  const isSplit = order.root_event_id !== order.event_id;

  const handleRenegotiate = async () => {
    setBusy(true);
    setModalError(null);
    try {
      await api.renegotiateOrder(order.order_id, {
        ...(renegTotal.trim() ? { agreed_total_inr: Number(renegTotal) } : {}),
        ...(renegGrade ? { grade: renegGrade } : {}),
        ...(renegNotes.trim() ? { notes: renegNotes.trim() } : {}),
      });
      onActionSuccess(
        `Order #${order.order_id.slice(0, 8)} renegotiated and confirmed.`
      );
    } catch (err) {
      setModalError(
        err instanceof ApiError ? err.message : "Renegotiation failed"
      );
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
        "Buyer withdrew within validation window"
      );
      onActionSuccess(
        res.republished_child_event_id
          ? `Order withdrawn; lot re-published as ${res.republished_child_event_id}.`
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
      aria-labelledby="buyer-order-modal-title"
    >
      <div className="max-h-[92vh] w-full max-w-lg overflow-y-auto rounded-t-2xl bg-white p-5 shadow-2xl sm:rounded-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 pb-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h4
                id="buyer-order-modal-title"
                className="text-base font-extrabold text-slate-900"
              >
                {t("buyerOrderDetailsTitle")} #{order.order_id.slice(0, 8)}
              </h4>
              <span
                className={`rounded-full border px-2.5 py-0.5 text-[10px] font-bold ${statusBadgeClasses(
                  order.status
                )}`}
              >
                {order.status}
              </span>
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 font-mono text-xs text-slate-500">
              <span className="font-bold text-violet-700">{order.event_id}</span>
              {isSplit && (
                <span>· Root: {order.root_event_id}</span>
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close order details"
            className="tap-target flex w-12 shrink-0 cursor-pointer items-center justify-center rounded-xl text-slate-500 hover:bg-slate-100"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-4 space-y-3 text-xs">
          {/* Pickup & Origin Details */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3">
            <div className="text-[11px] font-bold uppercase tracking-wide text-slate-500">
              {t("sourcePincodeLabel")} &amp; {t("pickupDayLabel")}
            </div>
            <div className="mt-2 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              <div className="flex items-start gap-2">
                <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-violet-600" />
                <div>
                  <div className="font-bold text-slate-900">
                    PIN {order.pincode}
                  </div>
                  <div className="text-[11px] text-slate-600">
                    {order.district || "Karnataka"}
                  </div>
                </div>
              </div>
              <div className="flex items-start gap-2">
                <Calendar className="mt-0.5 h-4 w-4 shrink-0 text-violet-600" />
                <div>
                  <div className="font-bold text-slate-900">
                    {order.pickup_date}
                  </div>
                  <div className="text-[11px] text-slate-600">
                    {t("pickupDayLabel")} (IST)
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Produce Details */}
          <div className="rounded-xl border border-slate-200 bg-white p-3">
            <div className="text-[11px] font-bold uppercase tracking-wide text-slate-500">
              {t("produceDetailsLabel")}
            </div>
            <div className="mt-2 flex flex-wrap items-start justify-between gap-2">
              <div className="flex items-start gap-2">
                <Sprout className="mt-0.5 h-4 w-4 shrink-0 text-violet-600" />
                <div>
                  <div className="text-sm font-extrabold text-slate-900">
                    {localizedCrop}
                  </div>
                  {lang !== "en" && (
                    <div className="text-[11px] text-slate-500">
                      {order.commodity_name}
                    </div>
                  )}
                  <div className="mt-0.5 text-[11px] text-slate-600">
                    {order.category} · Grade <strong>{order.grade}</strong>
                  </div>
                </div>
              </div>
              <div className="rounded-xl border border-violet-200 bg-violet-50 px-3 py-1.5 text-right">
                <div className="text-[10px] font-semibold text-violet-700">
                  Quantity
                </div>
                <div className="text-sm font-extrabold text-violet-900">
                  {formatKg(order.accepted_qty_kg)}
                </div>
              </div>
            </div>
          </div>

          {/* Financial Breakdown */}
          <div className="space-y-1.5 rounded-xl border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] font-bold uppercase tracking-wide text-slate-500">
              {t("financialBreakdownLabel")}
            </div>
            <div className="flex items-center justify-between pt-1">
              <span className="text-slate-600">Gross Price</span>
              <span className="font-semibold text-slate-900">
                {formatInr(order.gross_price_per_kg)}/kg
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-600">Logistics Cost</span>
              <span className="font-semibold text-[#E11D48]">
                {formatInr(order.logistics_cost_inr)}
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

          {order.notes && (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-slate-700">
              <span className="font-bold text-slate-900">Notes:</span>{" "}
              {order.notes}
            </div>
          )}

          {modalError && (
            <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-rose-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{modalError}</span>
            </div>
          )}

          {/* Validation Window (T-2m) Actions */}
          {canValidate && (
            <div className="space-y-3 rounded-xl border border-amber-200 bg-[#FFFBEB] p-3">
              <div className="flex items-center gap-1.5 font-semibold text-[#D97706]">
                <Clock className="h-4 w-4" />
                T-2m Validation Window:{" "}
                <span className="font-mono font-bold">
                  {formatCountdown(order.validation_deadline, nowMs)}
                </span>
              </div>

              {!showReneg ? (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setShowReneg(true)}
                    className="tap-target inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-violet-600 bg-white px-3 text-xs font-bold text-violet-700 transition hover:bg-violet-50 disabled:opacity-60"
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                    {t("renegotiatePriceGradeBtn")}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleWithdraw()}
                    className="tap-target inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-rose-300 bg-rose-50 px-3 text-xs font-bold text-rose-800 transition hover:bg-rose-100 disabled:opacity-60"
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    {busy ? "Withdrawing..." : t("withdrawOrderBtn")}
                  </button>
                </div>
              ) : (
                <div className="space-y-2.5 border-t border-amber-200 pt-2.5">
                  <div>
                    <label className="block text-[11px] font-semibold text-slate-700">
                      Agreed Total (₹)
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
                      Inspected Grade
                    </label>
                    <select
                      value={renegGrade}
                      onChange={(e) =>
                        setRenegGrade(e.target.value as CropGrade | "")
                      }
                      className="tap-target mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm focus:border-violet-600 focus:outline-none"
                    >
                      <option value="">No grade change</option>
                      <option value="A">Grade A</option>
                      <option value="B">Grade B</option>
                      <option value="C">Grade C</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold text-slate-700">
                      Inspection Note (Zero-PII)
                    </label>
                    <input
                      type="text"
                      value={renegNotes}
                      onChange={(e) => setRenegNotes(e.target.value)}
                      placeholder="Quality verified at pickup"
                      className="tap-target mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm focus:border-violet-600 focus:outline-none"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      onClick={() => setShowReneg(false)}
                      className="tap-target cursor-pointer rounded-xl border border-slate-300 bg-white text-xs font-bold text-slate-700 hover:bg-slate-50"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleRenegotiate()}
                      className="tap-target cursor-pointer rounded-xl bg-violet-600 text-xs font-bold text-white shadow-sm transition hover:bg-violet-700 disabled:opacity-60"
                    >
                      {busy ? "Updating..." : "Confirm Order"}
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

export function BuyerOrdersTable({
  buyerId,
  nowMs,
  refreshSignal = 0,
  onOrderCountChange,
  onOrderUpdated,
}: BuyerOrdersTableProps) {
  const { t, lang } = useI18n();
  const [scope, setScope] = useState<OrderScopeFilter>("all");
  const [orders, setOrders] = useState<EnrichedOrder[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [selectedOrder, setSelectedOrder] = useState<EnrichedOrder | null>(null);

  const fetchOrders = useCallback(
    async (silent = false) => {
      if (!buyerId) {
        setOrders([]);
        onOrderCountChange?.(0);
        return;
      }
      if (!silent) setLoading(true);
      try {
        const rows = await api.listOrders({ buyer_id: buyerId, scope });
        setOrders(rows);
        onOrderCountChange?.(rows.length);
        setError(null);
      } catch (err) {
        if (!silent) {
          setError(
            err instanceof Error ? err.message : "Failed to load buyer orders"
          );
        }
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [buyerId, scope, onOrderCountChange]
  );

  useEffect(() => {
    void fetchOrders(false);
  }, [fetchOrders, refreshSignal]);

  return (
    <div className="space-y-3">
      {/* Filter Pills + Refresh */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-100 p-1">
          {(
            [
              { id: "today" as const, label: t("filterToday") },
              { id: "all" as const, label: t("filterAllOrders") },
            ]
          ).map(({ id, label }) => {
            const active = scope === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => setScope(id)}
                className={`min-h-[38px] cursor-pointer rounded-lg border px-3 text-xs transition-all ${
                  active
                    ? "border-violet-800 bg-violet-700 font-semibold text-white shadow-md ring-2 ring-violet-300/60"
                    : "border-violet-300 bg-violet-100/80 font-medium text-violet-900 hover:bg-violet-200/80"
                }`}
              >
                {label}
              </button>
            );
          })}
        </div>

        <button
          type="button"
          onClick={() => void fetchOrders(false)}
          className="tap-target inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 text-xs font-semibold text-slate-700 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition hover:border-violet-300 hover:bg-violet-50 hover:text-violet-700"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          {t("refresh")}
        </button>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {feedback && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs font-medium text-emerald-900">
          {feedback}
        </div>
      )}

      {loading && orders.length === 0 ? (
        <div className="flex items-center justify-center rounded-2xl border border-slate-200 bg-white py-12 text-xs text-slate-500">
          <Loader2 className="mr-2 h-4 w-4 animate-spin text-violet-600" />
          Loading buyer orders...
        </div>
      ) : orders.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-6 text-center text-xs text-slate-500">
          {t("noOrdersYet")}
        </div>
      ) : (
        <>
          {/* Desktop Table */}
          <div className="hidden overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm md:block">
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-bold uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Order / Event ID</th>
                    <th className="px-4 py-3">Crop &amp; Grade</th>
                    <th className="px-4 py-3">{t("sourcePincodeLabel")}</th>
                    <th className="px-4 py-3 text-right">Quantity</th>
                    <th className="px-4 py-3">{t("pickupDayLabel")}</th>
                    <th className="px-4 py-3 text-right">Agreed Total</th>
                    <th className="px-4 py-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {orders.map((order) => {
                    const localizedCrop = getLocalizedCropName(
                      order.commodity_name,
                      lang
                    );
                    const inWindow =
                      order.status === "ACCEPTED" &&
                      new Date(order.validation_deadline).getTime() > nowMs;
                    return (
                      <tr
                        key={order.order_id}
                        onClick={() => setSelectedOrder(order)}
                        className="cursor-pointer transition hover:bg-violet-50/50"
                      >
                        <td className="px-4 py-3 align-top">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setSelectedOrder(order);
                            }}
                            className="cursor-pointer text-left font-mono font-bold text-violet-700 hover:underline"
                          >
                            {order.event_id}
                          </button>
                          <div className="mt-0.5 font-mono text-[11px] text-slate-500">
                            #{order.order_id.slice(0, 8)}
                          </div>
                        </td>
                        <td className="px-4 py-3 align-top">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-bold text-slate-900">
                              {localizedCrop}
                            </span>
                            <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] font-bold text-slate-700">
                              Grade {order.grade}
                            </span>
                          </div>
                          {lang !== "en" && (
                            <div className="mt-0.5 text-[11px] text-slate-500">
                              {order.commodity_name}
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-3 align-top">
                          <div className="font-semibold text-slate-900">
                            {order.pincode}
                          </div>
                          <div className="text-[11px] text-slate-500">
                            {order.district}
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-4 py-3 text-right align-top font-semibold text-slate-900">
                          {formatKg(order.accepted_qty_kg)}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3 align-top font-medium text-slate-700">
                          {order.pickup_date}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3 text-right align-top font-extrabold text-emerald-700">
                          {formatInr(order.agreed_total_inr)}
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
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Mobile Stacked Cards (< md) */}
          <div className="space-y-3 md:hidden">
            {orders.map((order) => {
              const localizedCrop = getLocalizedCropName(
                order.commodity_name,
                lang
              );
              const inWindow =
                order.status === "ACCEPTED" &&
                new Date(order.validation_deadline).getTime() > nowMs;
              return (
                <button
                  key={order.order_id}
                  type="button"
                  onClick={() => setSelectedOrder(order)}
                  className="w-full cursor-pointer rounded-2xl border border-slate-200 bg-white p-4 text-left shadow-sm transition-all hover:border-violet-300 hover:shadow-md"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5 font-mono text-xs">
                        <span className="font-bold text-violet-700 underline-offset-2 hover:underline">
                          {order.event_id}
                        </span>
                        <span className="text-slate-400">·</span>
                        <span className="text-[11px] text-slate-500">
                          #{order.order_id.slice(0, 8)}
                        </span>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-1.5">
                        <span className="text-sm font-extrabold text-slate-900">
                          {localizedCrop}
                        </span>
                        <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] font-bold text-slate-700">
                          Grade {order.grade}
                        </span>
                      </div>
                    </div>
                    <span
                      className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[10px] font-bold ${statusBadgeClasses(
                        order.status
                      )}`}
                    >
                      {order.status}
                    </span>
                  </div>

                  <div className="mt-2 flex items-center gap-1.5 text-xs text-slate-600">
                    <MapPin className="h-3.5 w-3.5 shrink-0 text-violet-600" />
                    <span>
                      {order.pincode} · {order.district}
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
                        {t("pickupDayLabel")}
                      </div>
                      <div className="font-semibold text-slate-900">
                        {order.pickup_date}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] font-semibold text-slate-500">
                        Agreed Total
                      </div>
                      <div className="font-extrabold text-emerald-700">
                        {formatInr(order.agreed_total_inr)}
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
            })}
          </div>
        </>
      )}

      {selectedOrder && (
        <BuyerOrderDetailsModal
          order={selectedOrder}
          nowMs={nowMs}
          onClose={() => setSelectedOrder(null)}
          onActionSuccess={(msg) => {
            setSelectedOrder(null);
            setFeedback(msg);
            void fetchOrders(true);
            onOrderUpdated?.();
          }}
        />
      )}
    </div>
  );
}
