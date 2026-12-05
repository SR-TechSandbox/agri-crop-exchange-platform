import {
  AlertCircle,
  ArrowRight,
  Ban,
  Check,
  ChevronDown,
  ChevronUp,
  Clock,
  Copy,
  Edit3,
  GitBranch,
  Layers,
  Loader2,
  RefreshCw,
  RotateCcw,
  Sparkles,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../../api/client";
import { useI18n } from "../../i18n/I18nContext";
import { getLocalizedCropName } from "../../i18n/cropTranslations";
import type {
  AcceptBulkResponse,
  Commodity,
  CropGrade,
  EnrichedBuyQuote,
  Order,
  SellEventDetailResponse,
} from "../../types/api";
import {
  formatCountdown,
  formatInr,
  formatKg,
  statusBadgeClasses,
} from "../../utils/format";
import { QuoteCard } from "./QuoteCard";

interface LotTrackerProps {
  eventId: string;
  commoditiesById?: Record<number, Commodity>;
  onSelectEventId: (eventId: string) => void;
  onPublishAnother: () => void;
}

export function LotTracker({
  eventId,
  commoditiesById,
  onSelectEventId,
  onPublishAnother,
}: LotTrackerProps) {
  const { t, lang } = useI18n();
  const [detail, setDetail] = useState<SellEventDetailResponse | null>(null);
  const [quotes, setQuotes] = useState<EnrichedBuyQuote[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [showLineage, setShowLineage] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const [acceptingQuoteId, setAcceptingQuoteId] = useState<string | null>(null);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkSummary, setBulkSummary] = useState<AcceptBulkResponse | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [cancelBusy, setCancelBusy] = useState(false);

  // Renegotiation modal state
  const [renegOrder, setRenegOrder] = useState<Order | null>(null);
  const [renegTotal, setRenegTotal] = useState("");
  const [renegGrade, setRenegGrade] = useState<CropGrade | "">("");
  const [renegNotes, setRenegNotes] = useState("");
  const [renegBusy, setRenegBusy] = useState(false);
  const [renegError, setRenegError] = useState<string | null>(null);

  const loadData = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      try {
        const [evDetail, enrichedQuotes] = await Promise.all([
          api.getSellEvent(eventId),
          api.getEnrichedQuotes(eventId),
        ]);
        setDetail(evDetail);
        setQuotes(enrichedQuotes);

        const rootOrders = await api.listOrdersByRoot(evDetail.event.root_event_id);
        setOrders(rootOrders);
        setError(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load sell event");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [eventId]
  );

  useEffect(() => {
    setBulkSummary(null);
    setActionMsg(null);
    void loadData(false);
  }, [loadData]);

  useEffect(() => {
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    const evStatus = detail?.event.status;
    const hasActiveValidation = orders.some(
      (o) =>
        (o.status === "ACCEPTED" || o.status === "RENEGOTIATED_CONFIRMED") &&
        new Date(o.validation_deadline).getTime() > Date.now()
    );
    const shouldPoll =
      evStatus === "OPEN" || evStatus === "FROZEN" || hasActiveValidation;
    if (!shouldPoll) return;

    const timer = setInterval(() => {
      void loadData(true);
    }, 2500);
    return () => clearInterval(timer);
  }, [detail?.event.status, orders, loadData]);

  const rootOriginalQty = useMemo(() => {
    if (!detail) return 0;
    const rootEv =
      detail.lineage.find((e) => e.event_id === detail.event.root_event_id) ??
      detail.event;
    return Number(rootEv.original_qty_kg);
  }, [detail]);

  const acceptedTotalQty = useMemo(() => {
    return orders
      .filter((o) => o.status !== "CANCELLED")
      .reduce((acc, o) => acc + Number(o.accepted_qty_kg), 0);
  }, [orders]);

  const progressPct =
    rootOriginalQty > 0
      ? Math.min(100, Math.round((acceptedTotalQty / rootOriginalQty) * 100))
      : 0;

  const handleCopyId = async () => {
    if (!detail) return;
    try {
      await navigator.clipboard.writeText(detail.event.event_id);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Ignore clipboard restriction
    }
  };

  const handleAcceptSingle = async (quoteId: string) => {
    setAcceptingQuoteId(quoteId);
    setError(null);
    setActionMsg(null);
    try {
      const res = await api.acceptSingleQuote(eventId, quoteId);
      setActionMsg(
        res.child_event_id
          ? `Quote accepted! Remaining ${formatKg(
              res.event.remaining_qty_kg
            )} re-broadcast as child lot ${res.child_event_id}.`
          : `Quote accepted! Order ${res.order.order_id.slice(0, 8)} created.`
      );
      await loadData(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to accept quote");
    } finally {
      setAcceptingQuoteId(null);
    }
  };

  const handleBulkAccept = async () => {
    setBulkBusy(true);
    setError(null);
    setActionMsg(null);
    try {
      const res = await api.acceptBulkQuotes(eventId);
      setBulkSummary(res);
      await loadData(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Bulk accept failed");
    } finally {
      setBulkBusy(false);
    }
  };

  const handleWithdrawOrder = async (order: Order) => {
    setError(null);
    setActionMsg(null);
    try {
      const res = await api.withdrawOrder(
        order.order_id,
        "Farmer withdrew within T-2m validation window"
      );
      setActionMsg(
        res.republished_child_event_id
          ? `Order withdrawn. Freed ${formatKg(
              order.accepted_qty_kg
            )} re-published as child lot ${res.republished_child_event_id}.`
          : "Order withdrawn."
      );
      await loadData(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Withdraw failed");
    }
  };

  const handleSubmitRenegotiate = async () => {
    if (!renegOrder) return;
    setRenegBusy(true);
    setRenegError(null);
    try {
      const payload: {
        agreed_total_inr?: number;
        grade?: CropGrade;
        notes?: string;
      } = {};
      if (renegTotal.trim()) payload.agreed_total_inr = Number(renegTotal);
      if (renegGrade) payload.grade = renegGrade;
      if (renegNotes.trim()) payload.notes = renegNotes.trim();
      await api.renegotiateOrder(renegOrder.order_id, payload);
      setRenegOrder(null);
      setRenegTotal("");
      setRenegGrade("");
      setRenegNotes("");
      setActionMsg("Order renegotiated and confirmed.");
      await loadData(true);
    } catch (err) {
      setRenegError(
        err instanceof ApiError ? err.message : "Renegotiation failed"
      );
    } finally {
      setRenegBusy(false);
    }
  };

  const handleCancelRoot = async () => {
    if (!detail) return;
    setCancelBusy(true);
    setError(null);
    try {
      const res = await api.cancelRootSellEvent(detail.event.root_event_id);
      setActionMsg(
        `Root lot ${res.root_event_id} cancelled (${res.cancelled_event_ids.length} event(s) closed, ${res.rejected_quote_count} pending quote(s) rejected).`
      );
      await loadData(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to cancel lot");
    } finally {
      setCancelBusy(false);
    }
  };

  if (loading && !detail) {
    return (
      <div className="flex items-center justify-center rounded-2xl border border-slate-200 bg-white py-16 text-slate-500">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-emerald-600" />
        Loading lot {eventId}...
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="rounded-2xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-800">
        {error ?? `Sell event ${eventId} not found.`}
      </div>
    );
  }

  const ev = detail.event;
  const canonicalCropName = commoditiesById?.[ev.commodity_id]?.name;
  const localizedCrop = canonicalCropName
    ? getLocalizedCropName(canonicalCropName, lang)
    : `Commodity #${ev.commodity_id}`;

  const pendingQuotes = quotes.filter((q) => q.status === "PENDING");
  const canAcceptQuotes =
    ev.status === "OPEN" && new Date(ev.expires_at).getTime() > nowMs;
  const openChild = detail.lineage.find(
    (item) => item.event_id !== ev.event_id && item.status === "OPEN"
  );

  return (
    <div className="space-y-4">
      {/* Save Event ID Banner */}
      <div className="rounded-2xl border border-slate-800/40 bg-[#0F172A] p-4 text-white shadow-md">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
              {t("saveEventId")} · {localizedCrop}
              {canonicalCropName && lang !== "en" && (
                <span className="ml-1.5 text-slate-300">
                  ({canonicalCropName})
                </span>
              )}
            </div>
            <div className="mt-0.5 flex items-center gap-2">
              <span className="font-mono text-xl font-extrabold tracking-wide">
                {ev.event_id}
              </span>
              <span
                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${statusBadgeClasses(
                  ev.status
                )}`}
              >
                {ev.status}
              </span>
            </div>
            <div className="mt-1 text-xs text-slate-300">
              Root: <span className="font-mono">{ev.root_event_id}</span> · Mode:{" "}
              <strong>{ev.sell_mode}</strong> · Grade{" "}
              <strong>{ev.grade}</strong> · PIN {ev.pincode}
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void handleCopyId()}
              className="tap-target inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 text-xs font-bold text-white hover:bg-emerald-700"
            >
              {copied ? (
                <>
                  <Check className="h-4 w-4" /> {t("copied")}
                </>
              ) : (
                <>
                  <Copy className="h-4 w-4" /> {t("copyId")}
                </>
              )}
            </button>
            <button
              type="button"
              onClick={() => void loadData(false)}
              aria-label="Refresh lot"
              className="tap-target flex w-12 items-center justify-center rounded-xl bg-slate-800 text-slate-200 hover:bg-slate-700"
            >
              <RefreshCw className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Countdown badges */}
        <div className="mt-3 flex flex-wrap gap-2">
          <div className="inline-flex items-center gap-1.5 rounded-xl bg-slate-800/90 px-3 py-1.5 text-xs">
            <Clock className="h-3.5 w-3.5 text-amber-400" />
            <span className="text-slate-300">{t("freezeCutoff")}</span>
            <strong className="font-mono text-amber-300">
              {formatCountdown(ev.freeze_at, nowMs)}
            </strong>
          </div>
          <div className="inline-flex items-center gap-1.5 rounded-xl bg-slate-800/90 px-3 py-1.5 text-xs">
            <Clock className="h-3.5 w-3.5 text-emerald-400" />
            <span className="text-slate-300">{t("lotExpires")}</span>
            <strong className="font-mono text-emerald-300">
              {formatCountdown(ev.expires_at, nowMs)}
            </strong>
          </div>
        </div>
      </div>

      {/* Unified Root Lot Progress & Lineage */}
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition-all hover:border-emerald-300 hover:shadow-md">
        <div className="flex items-center justify-between text-sm">
          <span className="font-bold text-slate-900">{t("rootProgress")}</span>
          <span className="font-semibold text-emerald-700">
            {formatKg(acceptedTotalQty)} / {formatKg(rootOriginalQty)} ({progressPct}%)
          </span>
        </div>
        <div className="mt-2 h-3 w-full overflow-hidden rounded-full bg-slate-100">
          <div
            className="h-full rounded-full bg-emerald-600 transition-all duration-500"
            style={{ width: `${progressPct}%` }}
          />
        </div>
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
          <span>
            This Event Remaining: <strong>{formatKg(ev.remaining_qty_kg)}</strong>
          </span>
          {detail.lineage.length > 1 && (
            <button
              type="button"
              onClick={() => setShowLineage((s) => !s)}
              className="inline-flex items-center gap-1 font-semibold text-emerald-700 hover:underline"
            >
              <GitBranch className="h-3.5 w-3.5" />
              {detail.lineage.length} linked lots in lineage
              {showLineage ? (
                <ChevronUp className="h-3.5 w-3.5" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5" />
              )}
            </button>
          )}
        </div>

        {showLineage && (
          <div className="mt-3 space-y-2 border-t border-slate-100 pt-3">
            {detail.lineage.map((node) => (
              <button
                key={node.event_id}
                type="button"
                onClick={() => onSelectEventId(node.event_id)}
                className={`tap-target flex w-full items-center justify-between rounded-xl border px-3 py-2 text-left text-xs ${
                  node.event_id === ev.event_id
                    ? "border-emerald-600 bg-emerald-50/50"
                    : "border-slate-200 hover:bg-slate-50"
                }`}
              >
                <div>
                  <span className="font-mono font-bold text-slate-900">
                    {node.event_id}
                  </span>
                  {node.parent_event_id && (
                    <span className="ml-2 text-slate-500">
                      from {node.parent_event_id}
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <span>{formatKg(node.original_qty_kg)}</span>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${statusBadgeClasses(
                      node.status
                    )}`}
                  >
                    {node.status}
                  </span>
                </div>
              </button>
            ))}
          </div>
        )}

        {openChild && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sky-200 bg-sky-50 p-3 text-xs text-sky-900">
            <span>
              Remaining quantity moved to active child lot{" "}
              <strong className="font-mono">{openChild.event_id}</strong>.
            </span>
            <button
              type="button"
              onClick={() => onSelectEventId(openChild.event_id)}
              className="tap-target inline-flex items-center gap-1 rounded-xl bg-sky-700 px-3 font-bold text-white hover:bg-sky-800"
            >
              Switch to Child Lot <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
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

      {bulkSummary && (
        <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4 text-xs text-slate-900">
          <div className="flex items-center gap-1.5 text-sm font-bold text-emerald-800">
            <Sparkles className="h-4 w-4" />
            Bulk Select-All &amp; Accept Summary
          </div>
          <ul className="mt-2 space-y-1">
            <li>
              Accepted Orders: <strong>{bulkSummary.accepted_orders.length}</strong>
            </li>
            <li>
              Skipped Quotes (Insufficient Lot):{" "}
              <strong>{bulkSummary.skipped_quote_ids.length}</strong>
            </li>
            {bulkSummary.child_event_id && (
              <li className="flex flex-wrap items-center gap-2 pt-1">
                <span>
                  Remaining {formatKg(bulkSummary.event.remaining_qty_kg)}{" "}
                  re-broadcast as:
                </span>
                <button
                  type="button"
                  onClick={() => onSelectEventId(bulkSummary.child_event_id!)}
                  className="rounded-lg bg-emerald-600 px-2.5 py-1 font-mono font-bold text-white hover:bg-emerald-700"
                >
                  {bulkSummary.child_event_id} →
                </button>
              </li>
            )}
          </ul>
        </div>
      )}

      {/* Bulk Accept CTA for Distributed Sells */}
      {ev.sell_mode === "DISTRIBUTED" &&
        canAcceptQuotes &&
        pendingQuotes.length > 1 && (
          <button
            type="button"
            disabled={bulkBusy}
            onClick={() => void handleBulkAccept()}
            className="tap-target flex w-full items-center justify-center gap-2 rounded-2xl bg-emerald-600 px-4 text-sm font-bold text-white shadow-md hover:bg-emerald-700 disabled:opacity-60"
          >
            {bulkBusy ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Processing Price-Time Priority...
              </>
            ) : (
              <>
                <Layers className="h-4 w-4" />
                {t("selectAllAccept")} ({pendingQuotes.length})
              </>
            )}
          </button>
        )}

      {/* Live Incoming Quotes */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-slate-900">
            {t("buyerQuotes")} ({quotes.length})
          </h3>
          {ev.status === "OPEN" && (
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-700">
              <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" />
              {t("livePolling")}
            </span>
          )}
        </div>

        {quotes.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-6 text-center text-sm text-slate-500">
            {t("waitingQuotes")}
          </div>
        ) : (
          <div className="space-y-3">
            {quotes.map((q) => (
              <QuoteCard
                key={q.quote_id}
                quote={q}
                sellMode={ev.sell_mode}
                canAccept={canAcceptQuotes}
                acceptingQuoteId={acceptingQuoteId}
                onAccept={(id) => void handleAcceptSingle(id)}
              />
            ))}
          </div>
        )}
      </div>

      {/* Accepted Orders & T-2m Validation Window */}
      {orders.length > 0 && (
        <div className="space-y-3 pt-2">
          <h3 className="text-sm font-bold text-slate-900">
            Orders under Root Lot ({orders.length})
          </h3>
          {orders.map((order) => {
            const deadlineMs = new Date(order.validation_deadline).getTime();
            const withinWindow =
              (order.status === "ACCEPTED" ||
                order.status === "RENEGOTIATED_CONFIRMED") &&
              deadlineMs > nowMs;

            return (
              <div
                key={order.order_id}
                className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="font-mono text-xs text-slate-500">
                      Order #{order.order_id.slice(0, 8)} · Lot {order.event_id}
                    </div>
                    <div className="mt-1 text-base font-bold text-slate-900">
                      {formatKg(order.accepted_qty_kg)} ·{" "}
                      {formatInr(order.agreed_total_inr)}
                    </div>
                    {order.notes && (
                      <p className="mt-1 text-xs text-slate-600">{order.notes}</p>
                    )}
                  </div>

                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${statusBadgeClasses(
                      order.status
                    )}`}
                  >
                    {order.status}
                  </span>
                </div>

                {withinWindow && (
                  <div className="mt-3 space-y-2 border-t border-slate-100 pt-3">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-[#D97706]">
                      <Clock className="h-3.5 w-3.5" />
                      T-2m Validation Window:{" "}
                      <span className="font-mono">
                        {formatCountdown(order.validation_deadline, nowMs)}
                      </span>
                    </div>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      <button
                        type="button"
                        onClick={() => {
                          setRenegOrder(order);
                          setRenegTotal(order.agreed_total_inr);
                          setRenegGrade("");
                          setRenegNotes("");
                          setRenegError(null);
                        }}
                        className="tap-target inline-flex items-center justify-center gap-1.5 rounded-xl border border-emerald-600 bg-white px-3 text-xs font-bold text-emerald-700 hover:bg-emerald-50"
                      >
                        <Edit3 className="h-4 w-4" />
                        Renegotiate Price / Grade
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleWithdrawOrder(order)}
                        className="tap-target inline-flex items-center justify-center gap-1.5 rounded-xl border border-rose-300 bg-rose-50 px-3 text-xs font-bold text-rose-800 hover:bg-rose-100"
                      >
                        <RotateCcw className="h-4 w-4" />
                        Withdraw (Re-publish Freed kg)
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Footer Actions */}
      <div className="flex flex-col gap-2 pt-2 sm:flex-row">
        {ev.status !== "CANCELLED" && ev.status !== "FILLED" && (
          <button
            type="button"
            disabled={cancelBusy}
            onClick={() => void handleCancelRoot()}
            className="tap-target flex flex-1 items-center justify-center gap-2 rounded-xl border border-rose-300 bg-white px-4 text-xs font-bold text-rose-700 hover:bg-rose-50 disabled:opacity-60"
          >
            <Ban className="h-4 w-4" />
            {cancelBusy ? "Cancelling..." : t("cancelEntireEvent")}
          </button>
        )}
        <button
          type="button"
          onClick={onPublishAnother}
          className="tap-target flex flex-1 items-center justify-center rounded-xl border border-slate-300 bg-white px-4 text-xs font-bold text-slate-700 hover:bg-slate-50"
        >
          {t("publishAnother")}
        </button>
      </div>

      {/* Renegotiation Modal */}
      {renegOrder && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/60 sm:items-center sm:p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-md rounded-t-2xl bg-white p-5 shadow-2xl sm:rounded-2xl">
            <div className="flex items-center justify-between border-b border-slate-200 pb-3">
              <h4 className="text-base font-bold text-slate-900">
                Renegotiate Order #{renegOrder.order_id.slice(0, 8)}
              </h4>
              <button
                type="button"
                onClick={() => setRenegOrder(null)}
                className="tap-target flex w-12 items-center justify-center rounded-xl text-slate-500 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-4 space-y-3 text-sm">
              <div>
                <label className="block text-xs font-semibold text-slate-700">
                  Updated Agreed Total (₹)
                </label>
                <input
                  type="number"
                  step="0.01"
                  value={renegTotal}
                  onChange={(e) => setRenegTotal(e.target.value)}
                  className="tap-target mt-1 w-full rounded-xl border border-slate-300 px-3 text-sm"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700">
                  Revised Grade (Optional)
                </label>
                <select
                  value={renegGrade}
                  onChange={(e) => setRenegGrade(e.target.value as CropGrade | "")}
                  className="tap-target mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm"
                >
                  <option value="">Keep original grade</option>
                  <option value="A">Grade A (Premium)</option>
                  <option value="B">Grade B (Standard)</option>
                  <option value="C">Grade C (Fair)</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700">
                  Notes (No phone numbers, emails, or Aadhaar)
                </label>
                <textarea
                  rows={2}
                  value={renegNotes}
                  onChange={(e) => setRenegNotes(e.target.value)}
                  placeholder="e.g. Moisture adjustment agreed at weighbridge"
                  className="mt-1 w-full rounded-xl border border-slate-300 p-3 text-sm"
                />
              </div>

              {renegError && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                  {renegError}
                </div>
              )}

              <button
                type="button"
                disabled={renegBusy}
                onClick={() => void handleSubmitRenegotiate()}
                className="tap-target flex w-full items-center justify-center rounded-xl bg-emerald-600 text-sm font-bold text-white hover:bg-emerald-700 disabled:opacity-60"
              >
                {renegBusy ? "Saving..." : "Confirm Renegotiation"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
