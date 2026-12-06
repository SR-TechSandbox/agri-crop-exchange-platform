import {
  AlertTriangle,
  ArrowRight,
  Clock,
  Loader2,
  MapPin,
  PackageCheck,
  PackageOpen,
  RefreshCw,
  Send,
  Sprout,
  Store,
  Warehouse,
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
  MatchedOpenEvent,
} from "../../types/api";
import {
  buyerTypeBadgeClasses,
  buyerTypeLabel,
  formatCountdown,
  formatInr,
  formatKg,
} from "../../utils/format";
import { BuyerOrdersTable } from "./BuyerOrdersTable";

type BuyerWorkspaceTab = "orders" | "lots";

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

  const [workspaceTab, setWorkspaceTab] = useState<BuyerWorkspaceTab>("orders");
  const [orderCount, setOrderCount] = useState(0);
  const [ordersRefreshSignal, setOrdersRefreshSignal] = useState(0);

  const [demands, setDemands] = useState<BuyerDemandItem[]>([]);
  const [demandsLoading, setDemandsLoading] = useState(false);
  const [seedingDemand, setSeedingDemand] = useState(false);

  const [matchedEvents, setMatchedEvents] = useState<MatchedOpenEvent[]>([]);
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
      setDemands([]);
      setOrderCount(0);
      return;
    }
    setLoadingEvents(true);
    setDemandsLoading(true);
    try {
      const [events, buyerDemands] = await Promise.all([
        api.getBuyerMatchedEvents(selectedBuyerId),
        api.getBuyerDemands(selectedBuyerId, 24),
      ]);
      setMatchedEvents(events);
      setDemands(buyerDemands);
      if (events.length > 0 && !targetEventId) {
        setTargetEventId(events[0].event_id);
        setOfferedQtyKg(events[0].remaining_qty_kg);
        setLogisticsCostInr(events[0].estimated_logistics_inr);
        if (!events[0].allow_split) {
          setAllowPartialFill(false);
        }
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

  const handleRefreshAll = () => {
    void loadBuyerWorkspace();
    setOrdersRefreshSignal((n) => n + 1);
  };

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
    if (!ev.allow_split) {
      setAllowPartialFill(false);
    }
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
      if (!detail.event.allow_split) {
        setAllowPartialFill(false);
      }
    } catch {
      // Keep manual input if fetch fails
    }
  };

  const selectedMatchedEvent =
    matchedEvents.find((ev) => ev.event_id === targetEventId.trim()) ?? null;
  const isFullLotLocked = selectedMatchedEvent
    ? !selectedMatchedEvent.allow_split
    : false;

  const handleSubmitQuote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedBuyerId || !targetEventId.trim()) return;
    if (
      selectedMatchedEvent &&
      !selectedMatchedEvent.allow_split &&
      Number(offeredQtyKg) < Number(selectedMatchedEvent.remaining_qty_kg)
    ) {
      setQuoteError(t("fullLotOnlyLockHelper"));
      return;
    }
    setSubmittingQuote(true);
    setQuoteError(null);
    setStaleChildEventId(null);
    setQuoteFeedback(null);

    try {
      const effectiveQtyKg =
        isFullLotLocked && selectedMatchedEvent
          ? Number(selectedMatchedEvent.remaining_qty_kg)
          : Number(offeredQtyKg);
      const created = await api.submitQuote(targetEventId.trim(), {
        buyer_id: selectedBuyerId,
        offered_qty_kg: effectiveQtyKg,
        gross_price_per_kg: Number(grossPricePerKg),
        logistics_cost_inr: Number(logisticsCostInr) || 0,
        allow_partial_fill: isFullLotLocked ? false : allowPartialFill,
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

  return (
    <div className="space-y-4">
      {/* Buyer Selector Card */}
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition-all hover:border-violet-300 hover:shadow-md">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-violet-50 text-violet-700">
              <Store className="h-5 w-5" />
            </div>
            <h2 className="text-base font-extrabold text-slate-900">
              {t("simulateAsBuyer")}
            </h2>
          </div>
          <button
            type="button"
            onClick={handleRefreshAll}
            className="tap-target inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 text-xs font-semibold text-slate-700 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition hover:border-violet-300 hover:bg-violet-50 hover:text-violet-700"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loadingEvents ? "animate-spin" : ""}`} />
            {t("refresh")}
          </button>
        </div>

        <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-3">
          <select
            value={buyerTypeFilter}
            onChange={(e) => setBuyerTypeFilter(e.target.value as BuyerType | "")}
            className="tap-target rounded-xl border border-slate-300 bg-white px-3 text-sm font-medium focus:border-violet-600 focus:outline-none"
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
            className="tap-target rounded-xl border border-slate-300 px-3 text-sm focus:border-violet-600 focus:outline-none"
          />

          <select
            disabled={buyersLoading}
            value={selectedBuyerId ?? ""}
            onChange={(e) => setSelectedBuyerId(Number(e.target.value))}
            className="tap-target rounded-xl border border-slate-300 bg-white px-3 text-sm font-semibold text-slate-900 focus:border-violet-600 focus:outline-none"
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

          <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-violet-200 bg-violet-50/70 px-3 py-1.5 text-xs font-semibold text-violet-900">
            <input
              type="checkbox"
              checked={activeDemandOnly}
              onChange={(e) => setActiveDemandOnly(e.target.checked)}
              className="h-4 w-4 rounded accent-violet-600"
            />
            {t("activeDemandOnly")}
          </label>
        </div>
      </div>

      {/* Top Section (Primary Workspace): 2-Tab Bar (Buyer Orders vs Active OPEN Lots & Manual Quote) */}
      <div
        role="tablist"
        aria-label="Buyer workspace sections"
        className="grid grid-cols-1 gap-1.5 rounded-xl border border-slate-200 bg-slate-100 p-1.5 sm:grid-cols-2"
      >
        <button
          type="button"
          role="tab"
          aria-selected={workspaceTab === "orders"}
          onClick={() => setWorkspaceTab("orders")}
          className={`tap-target flex cursor-pointer items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs transition-all sm:text-sm ${
            workspaceTab === "orders"
              ? "border-violet-800 bg-violet-700 font-semibold text-white shadow-md ring-2 ring-violet-300/60"
              : "border-violet-300 bg-violet-100/80 font-medium text-violet-900 hover:bg-violet-200/80"
          }`}
        >
          <PackageCheck className="h-4 w-4 shrink-0" />
          <span className="truncate">{t("buyerTabOrders")}</span>
          <span
            className={`rounded-full px-2 py-0.5 text-[10px] font-bold leading-none ${
              workspaceTab === "orders"
                ? "bg-white/20 text-white"
                : "bg-violet-200 text-violet-900"
            }`}
          >
            {orderCount}
          </span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={workspaceTab === "lots"}
          onClick={() => setWorkspaceTab("lots")}
          className={`tap-target flex cursor-pointer items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs transition-all sm:text-sm ${
            workspaceTab === "lots"
              ? "border-violet-800 bg-violet-700 font-semibold text-white shadow-md ring-2 ring-violet-300/60"
              : "border-violet-300 bg-violet-100/80 font-medium text-violet-900 hover:bg-violet-200/80"
          }`}
        >
          <PackageOpen className="h-4 w-4 shrink-0" />
          <span className="truncate">{t("buyerTabOpenLots")}</span>
          <span
            className={`rounded-full px-2 py-0.5 text-[10px] font-bold leading-none ${
              workspaceTab === "lots"
                ? "bg-white/20 text-white"
                : "bg-violet-200 text-violet-900"
            }`}
          >
            {matchedEvents.length}
          </span>
        </button>
      </div>

      {workspaceTab === "orders" ? (
        <BuyerOrdersTable
          buyerId={selectedBuyerId}
          nowMs={nowMs}
          refreshSignal={ordersRefreshSignal}
          onOrderCountChange={setOrderCount}
          onOrderUpdated={() => {
            void loadBuyerWorkspace();
          }}
        />
      ) : (
        /* Matched Open Sell Events + Manual Quote Form */
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-5">
          <div className="space-y-3 lg:col-span-3">
            <h3 className="text-sm font-bold text-slate-900">
              {t("matchedOpenLots")} ({matchedEvents.length})
            </h3>
            {matchedEvents.length === 0 ? (
              <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-slate-300 bg-white p-7 text-center shadow-sm">
                <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-violet-50 text-violet-600">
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
                    className="tap-target mt-4 inline-flex cursor-pointer items-center gap-2 rounded-xl bg-violet-600 px-4 text-xs font-bold text-white shadow-sm transition hover:bg-violet-700"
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
                    className={`w-full cursor-pointer rounded-2xl border p-4 text-left shadow-sm transition-all hover:border-violet-300 hover:shadow-md ${
                      targetEventId === ev.event_id
                        ? "border-violet-600 bg-violet-50/60 ring-2 ring-violet-600"
                        : "border-slate-200 bg-white"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="font-mono text-xs font-bold text-violet-700">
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
                      <div className="flex flex-wrap items-center gap-1.5">
                        {!ev.allow_split ? (
                          <span className="inline-flex items-center rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-0.5 text-[11px] font-bold text-indigo-800">
                            {t("fullLotOnlyBadge")}
                          </span>
                        ) : (
                          <span className="inline-flex items-center rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700">
                            {t("splitAllowedBadge")}
                          </span>
                        )}
                        <span className="inline-flex items-center gap-1 rounded-full border border-violet-200 bg-violet-50 px-2.5 py-1 text-xs font-bold text-violet-700">
                          <Clock className="h-3.5 w-3.5" />
                          {formatCountdown(ev.expires_at, nowMs)}
                        </span>
                      </div>
                    </div>
                    <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-slate-600">
                      <span>
                        {t("remainingLabel")}:{" "}
                        <strong>{formatKg(ev.remaining_qty_kg)}</strong>
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="h-3.5 w-3.5 text-violet-600" />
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
            className="h-fit space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition-all hover:border-violet-300 hover:shadow-md lg:col-span-2"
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
                placeholder="e.g. 563116_06Dec_01"
                className="tap-target mt-1 w-full rounded-xl border border-slate-300 px-3 font-mono text-sm focus:border-violet-600 focus:outline-none"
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
                  readOnly={isFullLotLocked}
                  value={
                    isFullLotLocked && selectedMatchedEvent
                      ? selectedMatchedEvent.remaining_qty_kg
                      : offeredQtyKg
                  }
                  onChange={(e) => {
                    if (!isFullLotLocked) setOfferedQtyKg(e.target.value);
                  }}
                  className={`tap-target mt-1 w-full rounded-xl border px-3 text-sm font-semibold focus:outline-none ${
                    isFullLotLocked
                      ? "cursor-not-allowed border-indigo-300 bg-indigo-50/70 text-indigo-950"
                      : "border-slate-300 focus:border-violet-600"
                  }`}
                />
                {isFullLotLocked && (
                  <p className="mt-1 text-[11px] font-medium text-indigo-700">
                    {t("fullLotOnlyLockHelper")}
                  </p>
                )}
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
                  className="tap-target mt-1 w-full rounded-xl border border-slate-300 px-3 text-sm font-semibold focus:border-violet-600 focus:outline-none"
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
                className="tap-target mt-1 w-full rounded-xl border border-slate-300 px-3 text-sm focus:border-violet-600 focus:outline-none"
              />
            </div>

            <label
              className={`flex min-h-[44px] items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 text-xs font-semibold ${
                isFullLotLocked
                  ? "cursor-not-allowed text-slate-400 opacity-75"
                  : "cursor-pointer text-slate-700"
              }`}
            >
              <input
                type="checkbox"
                disabled={isFullLotLocked}
                checked={isFullLotLocked ? false : allowPartialFill}
                onChange={(e) => setAllowPartialFill(e.target.checked)}
                className="h-4 w-4 rounded accent-violet-600"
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
                    className="tap-target inline-flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-xl bg-[#D97706] px-3 text-xs font-bold text-white hover:bg-amber-700"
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
              className="tap-target flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-violet-600 text-sm font-bold text-white shadow-sm transition hover:bg-violet-700 disabled:cursor-not-allowed disabled:opacity-60"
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
      )}

      {/* Bottom Section (Strictly Below Orders/Lots Workspace): Today's Active Demand Card */}
      {selectedBuyer && (
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition-all hover:border-violet-300 hover:shadow-md">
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
              className="tap-target inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-violet-200 bg-violet-50 px-3 text-xs font-bold text-violet-700 transition hover:bg-violet-100 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${seedingDemand ? "animate-spin" : ""}`}
              />
              {t("refreshDemand")}
            </button>
          </div>

          {demandsLoading && demands.length === 0 ? (
            <div className="flex items-center justify-center py-6 text-xs text-slate-500">
              <Loader2 className="mr-2 h-4 w-4 animate-spin text-violet-600" /> Loading daily demand...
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
                        ? "border-indigo-200 bg-indigo-50/70"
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
                        <span className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[10px] font-bold text-indigo-700">
                          <Warehouse className="h-3 w-3" />
                          {t("surplusModeBadge")}
                        </span>
                      ) : (
                        <span className="rounded-full bg-violet-100 px-2 py-0.5 text-[10px] font-bold text-violet-800">
                          {pct}%
                        </span>
                      )}
                    </div>

                    <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                      <div
                        className={`h-full rounded-full ${
                          isSurplus ? "bg-indigo-500" : "bg-violet-600"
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
    </div>
  );
}
