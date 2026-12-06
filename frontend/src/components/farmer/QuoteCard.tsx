import {
  Award,
  CheckCircle2,
  Info,
  Loader2,
  MapPin,
  TrendingDown,
  TrendingUp,
  Warehouse,
} from "lucide-react";
import { useI18n } from "../../i18n/I18nContext";
import type { EnrichedBuyQuote, SellMode } from "../../types/api";
import {
  buyerTypeBadgeClasses,
  buyerTypeLabel,
  formatInr,
  formatKg,
  formatShortDayMonth,
  statusBadgeClasses,
} from "../../utils/format";

interface QuoteCardProps {
  quote: EnrichedBuyQuote;
  sellMode: SellMode;
  canAccept: boolean;
  isBestNet?: boolean;
  acceptingQuoteId: string | null;
  onAccept: (quoteId: string) => void;
}

function buyerAccentBorder(type: EnrichedBuyQuote["buyer_type"]): string {
  switch (type) {
    case "APMC":
      return "border-l-4 border-l-indigo-600";
    case "ENAM":
      return "border-l-4 border-l-sky-500";
    case "ONDC_SELLER_APP":
      return "border-l-4 border-l-emerald-600";
    case "LOCAL_VENDOR":
      return "border-l-4 border-l-teal-600";
  }
}

export function QuoteCard({
  quote,
  sellMode,
  canAccept,
  isBestNet = false,
  acceptingQuoteId,
  onAccept,
}: QuoteCardProps) {
  const { t } = useI18n();
  const isDistributed = sellMode === "DISTRIBUTED";
  const isPending = quote.status === "PENDING";
  const isAccepting = acceptingQuoteId === quote.quote_id;
  const bm = quote.apmc_benchmark;

  const reverseDays = [...bm.last_7_days].sort((a, b) =>
    b.trade_date.localeCompare(a.trade_date)
  );

  const yodPct = bm.yod_change_pct !== null ? Number(bm.yod_change_pct) : null;
  const isUp = bm.trend_direction === "UP";
  const isDown = bm.trend_direction === "DOWN";

  return (
    <div
      className={`rounded-2xl border bg-white p-4 shadow-sm transition-all hover:border-violet-300 hover:shadow-md ${buyerAccentBorder(
        quote.buyer_type
      )} ${
        isPending
          ? "border-slate-200"
          : "border-slate-200/70 bg-slate-50/70 opacity-90"
      }`}
    >
      {/* Top buyer identity + badges */}
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-1.5">
            <h4 className="text-base font-bold text-slate-900">
              {quote.buyer_name}
            </h4>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${buyerTypeBadgeClasses(
                quote.buyer_type
              )}`}
            >
              {buyerTypeLabel(quote.buyer_type)}
            </span>
            {isBestNet && (
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-300 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-bold text-emerald-800">
                <Award className="h-3 w-3 text-[#10B981]" />
                {t("bestNetBadge")}
              </span>
            )}
            {quote.is_surplus_quote && (
              <span className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-0.5 text-[11px] font-semibold text-indigo-700">
                <Warehouse className="h-3 w-3" />
                Surplus / Warehouse
              </span>
            )}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-slate-500">
            <span className="inline-flex items-center gap-1">
              <MapPin className="h-3.5 w-3.5 text-violet-600" />
              {quote.logistics_breakdown.distance_km.toFixed(1)} km away
            </span>
            <span>Offered: {formatKg(quote.offered_qty_kg)}</span>
            {quote.allow_partial_fill && (
              <span className="font-medium text-violet-700">Partial fill OK</span>
            )}
          </div>
        </div>

        <span
          className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${statusBadgeClasses(
            quote.status
          )}`}
        >
          {quote.status}
        </span>
      </div>

      {/* Price & Logistics breakdown */}
      <div className="mt-3 rounded-xl border border-slate-200/80 bg-slate-50 p-3 text-xs">
        <div className="flex items-center justify-between py-0.5">
          <span className="text-slate-600">
            {isDistributed ? "Gross Price" : "Gross APMC Yard Offer"} (
            {formatInr(quote.gross_price_per_kg)}/kg)
          </span>
          <span className="font-semibold text-slate-900">
            {formatInr(quote.gross_total_inr)}
          </span>
        </div>

        <div className="flex items-center justify-between py-0.5 text-slate-600">
          <span>
            {isDistributed
              ? "Buyer Pickup Logistics"
              : "Est. Farmer Transport & Handling"}{" "}
            (H: {formatInr(quote.handling_cost_inr, 0)} + T:{" "}
            {formatInr(quote.transport_cost_inr, 0)})
          </span>
          <span className="font-medium text-[#E11D48]">
            -{formatInr(quote.total_logistics_inr)}
          </span>
        </div>

        <div className="my-1.5 border-t border-slate-200" />

        {isDistributed ? (
          <div className="flex items-center justify-between">
            <span className="font-bold text-slate-900">
              Net Payable ({formatInr(quote.net_price_per_kg)}/kg)
            </span>
            <span className="text-base font-extrabold text-emerald-700">
              {formatInr(
                quote.net_payable_to_farmer_inr ?? quote.gross_total_inr
              )}
            </span>
          </div>
        ) : (
          <div className="flex items-center justify-between gap-2">
            <span className="font-bold text-slate-900">
              Indicative Net Realization ({formatInr(quote.net_price_per_kg)}/kg)
              {quote.net_realization_pct && (
                <span className="ml-1.5 rounded-md bg-emerald-100 px-1.5 py-0.5 text-[11px] font-bold text-emerald-800">
                  {quote.net_realization_pct}% of gross
                </span>
              )}
            </span>
            <span className="text-base font-extrabold text-emerald-700">
              {formatInr(
                quote.indicative_net_realization_inr ?? quote.gross_total_inr
              )}
            </span>
          </div>
        )}
      </div>

      {/* Date-by-Date Last 7 Days APMC Prices */}
      <div className="mt-3 rounded-xl border border-slate-200 bg-white p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Last 7 Days APMC Prices
              {bm.apmc_name ? ` · ${bm.apmc_name}` : ""}
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-2">
              <span className="text-sm font-bold text-slate-900">
                {bm.latest_modal_price_per_kg
                  ? `${formatInr(bm.latest_modal_price_per_kg)}/kg`
                  : "No cached history"}
              </span>
              {yodPct !== null && (
                <span
                  className={`inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 text-xs font-bold ${
                    isUp
                      ? "bg-emerald-50 text-[#10B981]"
                      : isDown
                        ? "bg-rose-50 text-[#E11D48]"
                        : "bg-slate-100 text-slate-600"
                  }`}
                >
                  {isUp ? (
                    <>
                      <TrendingUp className="h-3.5 w-3.5" /> ▲ +
                      {Math.abs(yodPct).toFixed(2)}%
                    </>
                  ) : isDown ? (
                    <>
                      <TrendingDown className="h-3.5 w-3.5" /> ▼ -
                      {Math.abs(yodPct).toFixed(2)}%
                    </>
                  ) : (
                    <>0.00% FLAT</>
                  )}
                </span>
              )}
            </div>
          </div>
        </div>

        {reverseDays.length > 0 && (
          <div className="mt-2.5 flex gap-1.5 overflow-x-auto pb-1 sm:grid sm:grid-cols-7 sm:overflow-visible sm:pb-0">
            {reverseDays.map((pt, idx) => {
              const priceNum = Number(pt.modal_price_per_kg);
              const priceText = Number.isNaN(priceNum)
                ? "₹0/kg"
                : Number.isInteger(priceNum)
                  ? `₹${priceNum}/kg`
                  : `₹${priceNum.toFixed(2)}/kg`;
              return (
                <div
                  key={pt.trade_date}
                  className={`flex min-w-[78px] shrink-0 flex-col items-center rounded-lg border px-2 py-1.5 text-center sm:min-w-0 ${
                    idx === 0
                      ? "border-violet-300 bg-violet-50/70"
                      : "border-slate-200 bg-slate-50/80"
                  }`}
                >
                  <span className="text-[10px] font-semibold text-slate-500">
                    {formatShortDayMonth(pt.trade_date)}
                  </span>
                  <span
                    className={`mt-0.5 text-xs font-bold ${
                      idx === 0 ? "text-violet-900" : "text-slate-900"
                    }`}
                  >
                    {priceText}
                  </span>
                </div>
              );
            })}
          </div>
        )}

        <p className="mt-2 flex items-start gap-1.5 text-[11px] text-slate-500">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
          <span>
            Unsegregated APMC modal price; your Grade A/B/C lot may differ.
          </span>
        </p>
      </div>

      {/* Accept Action */}
      {isPending && canAccept && (
        <button
          type="button"
          disabled={isAccepting}
          onClick={() => onAccept(quote.quote_id)}
          className="tap-target mt-3 flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-violet-600 px-4 text-sm font-bold text-white shadow-sm transition hover:bg-violet-700 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isAccepting ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Accepting Quote...
            </>
          ) : (
            <>
              <CheckCircle2 className="h-4 w-4" />
              Accept Quote
            </>
          )}
        </button>
      )}
    </div>
  );
}
