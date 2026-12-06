import type { BuyerType, SellEventStatus } from "../types/api";

export function formatInr(value: number | string, decimals = 2): string {
  const num = typeof value === "string" ? Number(value) : value;
  if (Number.isNaN(num)) return "₹0";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(num);
}

export function formatInrLakhs(value: number | string): string {
  const num = typeof value === "string" ? Number(value) : value;
  if (Number.isNaN(num)) return "₹0";
  if (num >= 100000) {
    return `₹${(num / 100000).toFixed(2)} L`;
  }
  return formatInr(num, 0);
}

export function formatKg(value: number | string): string {
  const num = typeof value === "string" ? Number(value) : value;
  if (Number.isNaN(num)) return "0 kg";
  return `${new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(num)} kg`;
}

const SHORT_MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

export function formatShortDayMonth(isoDate: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(isoDate);
  if (match) {
    const monthIdx = Number(match[2]) - 1;
    const day = Number(match[3]);
    const monthName = SHORT_MONTHS[monthIdx];
    if (monthName && day >= 1 && day <= 31) {
      return `${day}-${monthName}`;
    }
  }
  const parsed = new Date(isoDate);
  if (Number.isNaN(parsed.getTime())) return isoDate;
  return `${parsed.getDate()}-${SHORT_MONTHS[parsed.getMonth()]}`;
}

export function formatCountdown(targetIso: string, nowMs: number): string {
  const diffSec = Math.floor((new Date(targetIso).getTime() - nowMs) / 1000);
  if (diffSec <= 0) return "00:00";
  const mins = Math.floor(diffSec / 60);
  const secs = diffSec % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function buyerTypeLabel(type: BuyerType): string {
  switch (type) {
    case "APMC":
      return "APMC";
    case "ENAM":
      return "eNAM";
    case "ONDC_SELLER_APP":
      return "ONDC";
    case "LOCAL_VENDOR":
      return "Local Vendor";
  }
}

export function buyerTypeBadgeClasses(type: BuyerType): string {
  switch (type) {
    case "APMC":
      return "border-indigo-200 bg-indigo-50 text-indigo-700";
    case "ENAM":
      return "border-sky-200 bg-sky-50 text-sky-700";
    case "ONDC_SELLER_APP":
      return "border-emerald-200 bg-emerald-50 text-emerald-800";
    case "LOCAL_VENDOR":
      return "border-teal-200 bg-teal-50 text-teal-800";
  }
}

export function statusBadgeClasses(status: SellEventStatus | string): string {
  switch (status) {
    case "OPEN":
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    case "FROZEN":
      return "bg-[#FFFBEB] text-[#D97706] border-amber-200";
    case "FILLED":
    case "CONFIRMED":
    case "ACCEPTED":
    case "RENEGOTIATED_CONFIRMED":
      return "bg-emerald-100 text-emerald-800 border-emerald-300";
    case "PARTIALLY_FILLED_EXPIRED":
      return "bg-sky-50 text-sky-700 border-sky-200";
    case "MIXED":
      return "bg-violet-100 text-violet-800 border-violet-300";
    case "EXPIRED":
    case "CANCELLED":
    case "REJECTED_EXPIRED":
      return "bg-rose-50 text-rose-700 border-rose-200";
    default:
      return "bg-slate-100 text-slate-700 border-slate-200";
  }
}
