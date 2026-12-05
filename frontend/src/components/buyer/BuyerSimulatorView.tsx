import {
  AlertTriangle,
  ArrowRight,
  Clock,
  Edit3,
  Loader2,
  MapPin,
  PackageOpen,
  RefreshCw,
  RotateCcw,
  Send,
  Sprout,
  Store,
  Warehouse,
  X,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../../api/client";
import { useI18n } from "../../i18n/I18nContext";
import {
  getCategoryTranslationKey,
  getLocalizedCropName,
} from "../../i18n/cropTranslations";
import type {
  Buyer,
  BuyerDemandItem,
  BuyerType,
  CropGrade,
  MatchedOpenEvent,
  Order,
} from "../../types/api";
import {
  buyerTypeBadgeClasses,
  buyerTypeLabel,
  formatCountdown,
  formatInr,
  formatKg,
  statusBadgeClasses,
} from "../../utils/format";

interface BuyerSimulatorViewProps {
  onSwitchToFarmer?: () => void;
}

export function BuyerSimulatorView({ onSwitchToFarmer }: BuyerSimulatorViewProps) {
  const { t, lang } = useI18n();
  const [buyerTypeFilter, setBuyerTypeFilter] = useState<BuyerType | "">("");
  const [buyerSearch, setBuyerSearch] = useState("");
  const [activeDemandOnly, setActiveDemandOnly] = useState(true);
  const [buyers, setBuyers] = useState<Buyer[]>([]);
  const [selectedBuyerId, setSelectedBuyerId] = useState<number | null>(null);
  const [buyersLoading, setBuyersLoading] = useState(true);

  const [demands, setDemands] = useState<BuyerDemandItem[]>([]);
  const [demandsLoading, setDemandsLoading] = useState(false);
  const [seedingDemand, setSeedingDemand] = useState(false);

  const [matchedEvents, setMatchedEvents] = useState<MatchedOpenEvent[]>([]);
  const [buyerOrders, setBuyerOrders] = useState<Order[]>([]);
  const [loadingEvents, setLoadingEvents] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());

  // Quote submission form
  const [targetEventId, setTargetEventId] = useState("");
  const [offeredQtyKg, setOfferedQtyKg] = useState("250");
  const [grossPricePerKg, setGrossPricePerKg] = useState("38");
  const [logisticsCostInr, setLogisticsCostInr] = useState("300");
  const [allowPartialFill, setAllowPartialFill] = useState(false);
  const [submittingQuote, setSubmittingQuote] = useState(false);
  const [quoteFeedback, setQuoteFeedback] = useState<string | null>(null);
  const [quoteError, setQuoteError] = useState<string | null>(null);
  const [staleChildEventId, setStaleChildEventId] = useState<string | null>(null);

  // Buyer renegotiate modal
  const [renegOrder, setRenegOrder] = useState<Order | null>(null);
  const [renegTotal, setRenegTotal] = useState("");
  const [renegGrade, setRenegGrade] = useState<CropGrade | "">("");
  const [renegNotes, setRenegNotes] = useState("");
  const [renegError, setRenegError] = useState<string | null>(null);
  const [renegBusy, setRenegBusy] = useState(false);

  const isLocalVendorFilter = buyerTypeFilter === "LOCAL_VENDOR";

  useEffect(() => {
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    let active = true;
    setBuyersLoading(true);
    const timer = setTimeout(() => {
      api
        .listBuyers({
          ...(buyerTypeFilter ? { buyer_type: buyerTypeFilter } : {}),
          ...(buyerSearch.trim() ? { q: buyerSearch.trim() } : {}),
          active_demand_only: activeDemandOnly,
          limit: 60,
        })
        .then((list) => {
          if (!active) return;
          setBuyers(list);
          if (list.length > 0 && !list.some((b) => b.id === selectedBuyerId)) {
            setSelectedBuyerId(list[0].id);
          } else if (list.length === 0) {
            setSelectedBuyerId(null);
          }
        })
        .catch(() => {})
        .finally(() => {
          if (active) setBuyersLoading(false);
        });
    }, 180);

    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [buyerTypeFilter, buyerSearch, activeDemandOnly, selectedBuyerId]);

  const loadBuyerWorkspace = useCallback(async () => {
    if (!selectedBuyerId) {
      setMatchedEvents([]);
      setBuyerOrders([]);
      setDemands([]);
      return;
    }
    setLoadingEvents(true);
    setDemandsLoading(true);
    try {
      const [events, orders, buyerDemands] = await Promise.all([
        api.getBuyerMatchedEvents(selectedBuyerId),
        api.listOrdersByBuyer(selectedBuyerId),
        api.getBuyerDemands(selectedBuyerId, 24),
      ]);
      setMatchedEvents(events);
      setBuyerOrders(orders);
      setDemands(buyerDemands);
      if (events.length > 0 && !targetEventId) {
        setTargetEventId(events[0].event_id);
        setOfferedQtyKg(events[0].remaining_qty_kg);
        setLogisticsCostInr(events[0].estimated_logistics_inr);
      }
    } catch {
      // Ignore transient poll errors
    } finally {
      setLoadingEvents(false);
      setDemandsLoading(false);
    }
  }, [selectedBuyerId, targetEventId]);

  useEffect(() => {
    void loadBuyerWorkspace();
  }, [loadBuyerWorkspace]);

  const selectedBuyer = buyers.find((b) => b.id === selectedBuyerId) ?? null;

  const handleRefreshBuyerDemand = async () => {
    if (!selectedBuyerId) return;
    setSeedingDemand(true);
    try {
      const seeded = await api.seedBuyerDemands(selectedBuyerId, 24);
      setDemands(seeded);
    } catch {
      // Ignore transient errors
    } finally {
      setSeedingDemand(false);
    }
  };

  const handleSelectMatchedEvent = (ev: MatchedOpenEvent) => {
    setTargetEventId(ev.event_id);
    setOfferedQtyKg(ev.remaining_qty_kg);
    setLogisticsCostInr(ev.estimated_logistics_inr);
    setQuoteError(null);
    setStaleChildEventId(null);
    setQuoteFeedback(null);
  };

  const handleJumpToChild = async (childId: string) => {
    setTargetEventId(childId);
    setStaleChildEventId(null);
    setQuoteError(null);
    try {
      const detail = await api.getSellEvent(childId);
      setOfferedQtyKg(detail.event.remaining_qty_kg);
    } catch {
      // Keep manual input if fetch fails
    }
  };

  const handleSubmitQuote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedBuyerId || !targetEventId.trim()) return;
    setSubmittingQuote(true);
    setQuoteError(null);
    setStaleChildEventId(null);
    setQuoteFeedback(null);

    try {
      const created = await api.submitQuote(targetEventId.trim().toUpperCase(), {
        buyer_id: selectedBuyerId,
        offered_qty_kg: Number(offeredQtyKg),
        gross_price_per_kg: Number(grossPricePerKg),
        logistics_cost_inr: Number(logisticsCostInr) || 0,
        allow_partial_fill: allowPartialFill,
      });
      setQuoteFeedback(
        `Quote ${created.quote_id.slice(0, 8)} submitted on ${created.event_id} (Net: ${formatInr(
          created.net_price_per_kg
        )}/kg).`
      );
      await loadBuyerWorkspace();
    } catch (err) {
      if (err instanceof ApiError) {
        setQuoteError(err.message);
        if (
          err.status === 409 &&
          err.detail &&
          typeof err.detail === "object" &&
          "active_child_event_id" in err.detail
        ) {
          const child = (err.detail as { active_child_event_id?: string | null })
            .active_child_event_id;
          if (child) setStaleChildEventId(child);
        }
      } else {
        setQuoteError("Failed to submit quote");
      }
    } finally {
      setSubmittingQuote(false);
    }
  };

  const handleWithdraw = async (order: Order) => {
    try {
      const res = await api.withdrawOrder(
        order.order_id,
        "Buyer withdrew within validation window"
      );
      setQuoteFeedback(
        res.republished_child_event_id
          ? `Order withdrawn; lot re-published as ${res.republished_child_event_id}.`
          : "Order withdrawn."
      );
      await loadBuyerWorkspace();
    } catch (err) {
      setQuoteError(err instanceof ApiError ? err.message : "Withdraw failed");
    }
  };

  const handleRenegotiate = async () => {
    if (!renegOrder) return;
    setRenegBusy(true);
    setRenegError(null);
    try {
      await api.renegotiateOrder(renegOrder.order_id, {
        ...(renegTotal.trim() ? { agreed_total_inr: Number(renegTotal) } : {}),
        ...(renegGrade ? { grade: renegGrade } : {}),
        ...(renegNotes.trim() ? { notes: renegNotes.trim() } : {}),
      });
      setRenegOrder(null);
      await loadBuyerWorkspace();
    } catch (err) {
      setRenegError(
        err instanceof ApiError ? err.message : "Renegotiation failed"
      );
    } finally {
      setRenegBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Buyer Selector Card */}
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition-all hover:border-emerald-300 hover:shadow-md">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-50 text-emerald-700">
              <Store className="h-5 w-5" />
            </div>
            <h2 className="text-base font-extrabold text-slate-900">
              {t("simulateAsBuyer")}
            </h2>
          </div>
          <button
            type="button"
            onClick={() => void loadBuyerWorkspace()}
            className="tap-target inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-3 text-xs font-semibold text-slate-700 hover:bg-slate-100"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loadingEvents ? "animate-spin" : ""}`} />
            {t("refresh")}
          </button>
        </div>

        <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-3">
          <select
            value={buyerTypeFilter}
            onChange={(e) => setBuyerTypeFilter(e.target.value as BuyerType | "")}
            className="tap-target rounded-xl border border-slate-300 bg-white px-3 text-sm font-medium focus:border-emerald-600 focus:outline-none"
          >
            <option value="">{t("allBuyerTypes")}</option>
            <option value="LOCAL_VENDOR">{t("localVendor")}</option>
            <option value="ONDC_SELLER_APP">{t("ondcSellerApp")}</option>
            <option value="APMC">{t("apmcMandi")}</option>
            <option value="ENAM">{t("enamHub")}</option>
          </select>

          <input
            type="text"
            value={buyerSearch}
            onChange={(e) => setBuyerSearch(e.target.value)}
            placeholder={
              isLocalVendorFilter
                ? t("filterWithPinPlaceholder")
                : t("filterNoPinPlaceholder")
            }
            className="tap-target rounded-xl border border-slate-300 px-3 text-sm focus:border-emerald-600 focus:outline-none"
          />

          <select
            disabled={buyersLoading}
            value={selectedBuyerId ?? ""}
            onChange={(e) => setSelectedBuyerId(Number(e.target.value))}
            className="tap-target rounded-xl border border-slate-300 bg-white px-3 text-sm font-semibold text-slate-900 focus:border-emerald-600 focus:outline-none"
          >
            {buyers.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name} ({buyerTypeLabel(b.buyer_type)} · {b.district}
                {isLocalVendorFilter && b.pincode ? ` · ${t("pinLabel")} ${b.pincode}` : ""})
              </option>
            ))}
          </select>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          {selectedBuyer ? (
            <div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-600">
              <span>{t("activeProfile")}</span>
              <strong className="text-slate-900">{selectedBuyer.name}</strong>
              <span
                className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${buyerTypeBadgeClasses(
                  selectedBuyer.buyer_type
                )}`}
              >
                {buyerTypeLabel(selectedBuyer.buyer_type)}
              </span>
              <span>
                · {t("districtLabel")} {selectedBuyer.district}
                {isLocalVendorFilter && selectedBuyer.pincode
                  ? ` · ${t("pinLabel")} ${selectedBuyer.pincode}`
                  : ""}
              </span>
            </div>
          ) : (
            <span className="text-xs text-slate-500">—</span>
          )}

          <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50/70 px-3 py-1.5 text-xs font-semibold text-emerald-900">
            <input
              type="checkbox"
              checked={activeDemandOnly}
              onChange={(e) => setActiveDemandOnly(e.target.checked)}
              className="h-4 w-4 rounded accent-emerald-600"
            />
            {t("activeDemandOnly")}
          </label>
        </div>
      </div>

      {/* Today's Active Demand Card */}
      {selectedBuyer && (
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition-all hover:border-emerald-300 hover:shadow-md">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-extrabold text-slate-900">
                {t("todaysActiveDemand")} · {selectedBuyer.name}
              </h3>
              <p className="text-[11px] text-slate-500">
                Daily targets decrement only on farmer quote acceptance
              </p>
            </div>
            <button
              type="button"
              disabled={seedingDemand}
              onClick={() => void handleRefreshBuyerDemand()}
              className="tap-target inline-flex items-center gap-1.5 rounded-xl border border-emerald-200 bg-emerald-50 px-3 text-xs font-bold text-emerald-700 hover:bg-emerald-100 disabled:opacity-60"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${seedingDemand ? "animate-spin" : ""}`}
              />
              {t("refreshDemand")}
            </button>
          </div>

          {demandsLoading && demands.length === 0 ? (
            <div className="flex items-center justify-center py-6 text-xs text-slate-500">
              <Loader2 className="mr-2 h-4 w-4 animate-spin text-emerald-600" /> Loading daily demand...
            </div>
          ) : demands.length === 0 ? (
            <div className="mt-3 rounded-xl border border-dashed border-slate-200 bg-slate-50 p-4 text-center text-xs text-slate-500">
              {t("noDemandSeeded")}
            </div>
          ) : (
            <div className="mt-3 grid max-h-60 grid-cols-1 gap-2.5 overflow-y-auto pr-1 sm:grid-cols-2 lg:grid-cols-3">
              {demands.map((d) => {
                const target = Number(d.target_qty_kg);
                const rem = Number(d.remaining_qty_kg);
                const pct = target > 0 ? Math.round((rem / target) * 100) : 0;
                const isSurplus = rem <= 0;
                const localizedCrop = getLocalizedCropName(d.commodity_name, lang);

                return (
                  <div
                    key={d.id}
                    className={`rounded-xl border p-2.5 text-xs ${
                      isSurplus
                        ? "border-amber-200 bg-[#FFFBEB]"
                        : "border-slate-200 bg-slate-50/70"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-1.5">
                      <div>
                        <div className="font-bold text-slate-900">
                          {localizedCrop}
                        </div>
                        <div className="text-[10px] text-slate-500">
                          {lang !== "en" ? `${d.commodity_name} · ` : ""}
                          {t(getCategoryTranslationKey(d.category))}
                        </div>
                      </div>
                      {isSurplus ? (
                        <span className="inline-flex items-center gap-1 rounded-full border border-amber-300 bg-amber-100/80 px-2 py-0.5 text-[10px] font-bold text-[#D97706]">
                          <Warehouse className="h-3 w-3" />
                          {t("surplusModeBadge")}
                        </span>
                      ) : (
                        <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-800">
                          {pct}%
                        </span>
                      )}
                    </div>

                    <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                      <div
                        className={`h-full rounded-full ${
                          isSurplus ? "bg-[#D97706]" : "bg-emerald-600"
                        }`}
                        style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
                      />
                    </div>
                    <div className="mt-1 flex justify-between text-[11px] text-slate-600">
                      <span>{t("remainingLabel")}:</span>
                      <strong className="text-slate-900">
                        {formatKg(d.remaining_qty_kg)} / {formatKg(d.target_qty_kg)}
                      </strong>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Matched Open Sell Events + Manual Quote Form */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-5">
        <div className="space-y-3 lg:col-span-3">
          <h3 className="text-sm font-bold text-slate-900">
            {t("matchedOpenLots")} ({matchedEvents.length})
          </h3>
          {matchedEvents.length === 0 ? (
            <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-slate-300 bg-white p-7 text-center shadow-sm">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-50 text-emerald-600">
                <PackageOpen className="h-6 w-6" />
              </div>
              <h4 className="mt-3 text-sm font-bold text-slate-900">
                {t("noOpenLotsTitle")}
              </h4>
              <p className="mt-1 max-w-md text-xs text-slate-500">
                {t("noOpenLotsDesc")}
              </p>
              {onSwitchToFarmer && (
                <button
                  type="button"
                  onClick={onSwitchToFarmer}
                  className="tap-target mt-4 inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 text-xs font-bold text-white shadow-sm hover:bg-emerald-700"
                >
                  <Sprout className="h-4 w-4" />
                  {t("publishDemoLotCta")}
                </button>
              )}
            </div>
          ) : (
            matchedEvents.map((ev) => {
              const localizedCrop = getLocalizedCropName(ev.commodity_name, lang);
              return (
                <button
                  key={ev.event_id}
                  type="button"
                  onClick={() => handleSelectMatchedEvent(ev)}
                  className={`w-full rounded-2xl border p-4 text-left shadow-sm transition-all hover:border-emerald-300 hover:shadow-md ${
                    targetEventId === ev.event_id
                      ? "border-emerald-600 bg-emerald-50/50 ring-2 ring-emerald-600"
                      : "border-slate-200 bg-white"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-mono text-xs font-bold text-emerald-700">
                        {ev.event_id}
                      </span>
                      <h4 className="text-base font-bold text-slate-900">
                        {localizedCrop}
                        {lang !== "en" && (
                          <span className="ml-1.5 text-xs font-medium text-slate-500">
                            ({ev.commodity_name})
                          </span>
                        )}{" "}
                        · Grade {ev.grade}
                      </h4>
                    </div>
                    <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-bold text-emerald-700">
                      <Clock className="h-3.5 w-3.5" />
                      {formatCountdown(ev.expires_at, nowMs)}
                    </span>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-slate-600">
                    <span>
                      {t("remainingLabel")}:{" "}
                      <strong>{formatKg(ev.remaining_qty_kg)}</strong>
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="h-3.5 w-3.5 text-emerald-600" />
                      {ev.district} ({ev.pincode}) · {ev.distance_km.toFixed(1)} km
                    </span>
                    <span>Est. Logistics: {formatInr(ev.estimated_logistics_inr)}</span>
                  </div>
                </button>
              );
            })
          )}
        </div>

        {/* Manual Quote Submission Card */}
        <form
          onSubmit={(e) => void handleSubmitQuote(e)}
          className="h-fit space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition-all hover:border-emerald-300 hover:shadow-md lg:col-span-2"
        >
          <h3 className="text-sm font-bold text-slate-900">
            {t("submitManualQuote")}
          </h3>

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              {t("targetEventId")}
            </label>
            <input
              type="text"
              required
              value={targetEventId}
              onChange={(e) => setTargetEventId(e.target.value)}
              placeholder="e.g. CX-KLR-8492"
              className="tap-target mt-1 w-full rounded-xl border border-slate-300 px-3 font-mono text-sm uppercase focus:border-emerald-600 focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label className="block text-xs font-semibold text-slate-700">
                {t("offeredQty")}
              </label>
              <input
                type="number"
                step="0.01"
                min="1"
                required
                value={offeredQtyKg}
                onChange={(e) => setOfferedQtyKg(e.target.value)}
                className="tap-target mt-1 w-full rounded-xl border border-slate-300 px-3 text-sm font-semibold focus:border-emerald-600 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700">
                {t("grossPrice")}
              </label>
              <input
                type="number"
                step="0.01"
                min="1"
                required
                value={grossPricePerKg}
                onChange={(e) => setGrossPricePerKg(e.target.value)}
                className="tap-target mt-1 w-full rounded-xl border border-slate-300 px-3 text-sm font-semibold focus:border-emerald-600 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              {t("logisticsCost")}
            </label>
            <input
              type="number"
              step="0.01"
              min="0"
              required
              value={logisticsCostInr}
              onChange={(e) => setLogisticsCostInr(e.target.value)}
              className="tap-target mt-1 w-full rounded-xl border border-slate-300 px-3 text-sm focus:border-emerald-600 focus:outline-none"
            />
          </div>

          <label className="flex min-h-[44px] cursor-pointer items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 text-xs font-semibold text-slate-700">
            <input
              type="checkbox"
              checked={allowPartialFill}
              onChange={(e) => setAllowPartialFill(e.target.checked)}
              className="h-4 w-4 rounded accent-emerald-600"
            />
            {t("allowPartialFill")}
          </label>

          {quoteError && (
            <div className="space-y-2 rounded-xl border border-amber-300 bg-[#FFFBEB] p-3 text-xs text-amber-950">
              <div className="flex items-start gap-2 font-semibold">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#D97706]" />
                <span>{quoteError}</span>
              </div>
              {staleChildEventId && (
                <button
                  type="button"
                  onClick={() => void handleJumpToChild(staleChildEventId)}
                  className="tap-target inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-[#D97706] px-3 text-xs font-bold text-white hover:bg-amber-700"
                >
                  {t("jumpToChildLot")} ({staleChildEventId})
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          )}

          {quoteFeedback && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs font-medium text-emerald-900">
              {quoteFeedback}
            </div>
          )}

          <button
            type="submit"
            disabled={submittingQuote || !selectedBuyerId}
            className="tap-target flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 text-sm font-bold text-white hover:bg-emerald-700 disabled:opacity-60"
          >
            {submittingQuote ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" /> Submitting...
              </>
            ) : (
              <>
                <Send className="h-4 w-4" /> {t("submitQuoteBtn")}
              </>
            )}
          </button>
        </form>
      </div>

      {/* Buyer Accepted Orders & T-2m Validation Controls */}
      <div className="space-y-3">
        <h3 className="text-sm font-bold text-slate-900">
          {t("buyersOrders")} ({buyerOrders.length})
        </h3>
        {buyerOrders.length === 0 ? (
          <div className="rounded-2xl border border-slate-200 bg-white p-4 text-xs text-slate-500">
            {t("noOrdersYet")}
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {buyerOrders.map((order) => {
              const withinWindow =
                (order.status === "ACCEPTED" ||
                  order.status === "RENEGOTIATED_CONFIRMED") &&
                new Date(order.validation_deadline).getTime() > nowMs;
              return (
                <div
                  key={order.order_id}
                  className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="font-mono text-xs text-slate-500">
                        Order #{order.order_id.slice(0, 8)} · {order.event_id}
                      </div>
                      <div className="mt-1 text-base font-bold text-slate-900">
                        {formatKg(order.accepted_qty_kg)} ·{" "}
                        {formatInr(order.agreed_total_inr)}
                      </div>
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
                      <div className="text-xs font-semibold text-[#D97706]">
                        Validation Window:{" "}
                        <span className="font-mono">
                          {formatCountdown(order.validation_deadline, nowMs)}
                        </span>
                      </div>
                      <div className="grid grid-cols-2 gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            setRenegOrder(order);
                            setRenegTotal(order.agreed_total_inr);
                            setRenegGrade("");
                            setRenegNotes("");
                            setRenegError(null);
                          }}
                          className="tap-target inline-flex items-center justify-center gap-1 rounded-xl border border-emerald-600 px-2 text-xs font-bold text-emerald-700 hover:bg-emerald-50"
                        >
                          <Edit3 className="h-3.5 w-3.5" /> Validate / Renegotiate
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleWithdraw(order)}
                          className="tap-target inline-flex items-center justify-center gap-1 rounded-xl border border-rose-300 bg-rose-50 px-2 text-xs font-bold text-rose-800 hover:bg-rose-100"
                        >
                          <RotateCcw className="h-3.5 w-3.5" /> Withdraw
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {renegOrder && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/60 sm:items-center sm:p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-md rounded-t-2xl bg-white p-5 shadow-2xl sm:rounded-2xl">
            <div className="flex items-center justify-between border-b border-slate-200 pb-3">
              <h4 className="text-base font-bold text-slate-900">
                Buyer Validation / Renegotiation
              </h4>
              <button
                type="button"
                onClick={() => setRenegOrder(null)}
                className="tap-target flex w-12 items-center justify-center rounded-xl text-slate-500 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="mt-4 space-y-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700">
                  Agreed Total (₹)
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
                  Inspected Grade
                </label>
                <select
                  value={renegGrade}
                  onChange={(e) => setRenegGrade(e.target.value as CropGrade | "")}
                  className="tap-target mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm"
                >
                  <option value="">No grade change</option>
                  <option value="A">Grade A</option>
                  <option value="B">Grade B</option>
                  <option value="C">Grade C</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700">
                  Inspection Note (Zero-PII)
                </label>
                <input
                  type="text"
                  value={renegNotes}
                  onChange={(e) => setRenegNotes(e.target.value)}
                  placeholder="Quality verified at pickup"
                  className="tap-target mt-1 w-full rounded-xl border border-slate-300 px-3 text-sm"
                />
              </div>
              {renegError && (
                <div className="rounded-xl bg-rose-50 p-2.5 text-xs text-rose-800">
                  {renegError}
                </div>
              )}
              <button
                type="button"
                disabled={renegBusy}
                onClick={() => void handleRenegotiate()}
                className="tap-target w-full rounded-xl bg-emerald-600 text-sm font-bold text-white hover:bg-emerald-700"
              >
                {renegBusy ? "Updating..." : "Confirm Order"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
