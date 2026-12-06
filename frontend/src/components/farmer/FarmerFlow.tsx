import {
  AlertCircle,
  Apple,
  ArrowLeft,
  Bean,
  Carrot,
  ChevronDown,
  ChevronUp,
  ClipboardList,
  Droplets,
  Flame,
  Flower2,
  History,
  Leaf,
  Loader2,
  Lock,
  MapPin,
  PlusCircle,
  Search,
  ShieldAlert,
  Sliders,
  Wheat,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../../api/client";
import { useI18n } from "../../i18n/I18nContext";
import {
  getCategoryTranslationKey,
  getLocalizedCropName,
  matchesCropQuery,
} from "../../i18n/cropTranslations";
import type { TranslationKey } from "../../i18n/translations";
import type {
  Commodity,
  CommodityCategory,
  CropGrade,
  PincodeInfo,
  SellMode,
} from "../../types/api";
import { FarmerOrdersView } from "./FarmerOrdersView";
import { LotTracker } from "./LotTracker";

interface RecentLotItem {
  event_id: string;
  commodity_name: string;
  quantity_kg: number;
  pincode: string;
  created_at: string;
}

const RECENT_LOTS_KEY = "cropxchange_recent_lots";
const DISCLOSURE_DISMISSED_KEY = "cropxchange_disclosure_dismissed";

const CATEGORIES: {
  id: CommodityCategory;
  labelKey: TranslationKey;
  icon: typeof Carrot;
  iconBadgeClass: string;
}[] = [
  {
    id: "Vegetables",
    labelKey: "catVegetables",
    icon: Carrot,
    iconBadgeClass: "bg-violet-50 text-violet-700",
  },
  {
    id: "Fruits",
    labelKey: "catFruits",
    icon: Apple,
    iconBadgeClass: "bg-rose-50 text-rose-700",
  },
  {
    id: "Grains/Millets",
    labelKey: "catGrains",
    icon: Wheat,
    iconBadgeClass: "bg-emerald-50 text-emerald-700",
  },
  {
    id: "Pulses",
    labelKey: "catPulses",
    icon: Bean,
    iconBadgeClass: "bg-indigo-50 text-indigo-700",
  },
  {
    id: "Spices",
    labelKey: "catSpices",
    icon: Flame,
    iconBadgeClass: "bg-teal-50 text-teal-700",
  },
  {
    id: "Oilseeds",
    labelKey: "catOilseeds",
    icon: Droplets,
    iconBadgeClass: "bg-violet-50 text-violet-700",
  },
  {
    id: "Plantation/Flowers",
    labelKey: "catPlantation",
    icon: Flower2,
    iconBadgeClass: "bg-purple-50 text-purple-700",
  },
  {
    id: "Other",
    labelKey: "catOther",
    icon: Leaf,
    iconBadgeClass: "bg-slate-100 text-slate-700",
  },
];

const QTY_PRESETS = [250, 500, 750, 1500, 3000];

const PINCODE_PRESETS = [
  { pincode: "563116", label: "563116 · Hulkur / Bethamangala (Kolar)" },
  { pincode: "560001", label: "560001 · Bengaluru GPO" },
  { pincode: "570001", label: "570001 · Mysuru" },
  { pincode: "580001", label: "580001 · Hubballi (Dharwad)" },
];

function loadRecentLots(): RecentLotItem[] {
  try {
    const raw = localStorage.getItem(RECENT_LOTS_KEY);
    return raw ? (JSON.parse(raw) as RecentLotItem[]) : [];
  } catch {
    return [];
  }
}

function saveRecentLot(item: RecentLotItem): RecentLotItem[] {
  const existing = loadRecentLots().filter((x) => x.event_id !== item.event_id);
  const updated = [item, ...existing].slice(0, 8);
  try {
    localStorage.setItem(RECENT_LOTS_KEY, JSON.stringify(updated));
  } catch {
    // Ignore storage quota errors
  }
  return updated;
}

export function FarmerFlow() {
  const { t, lang } = useI18n();
  const [disclosureVisible, setDisclosureVisible] = useState<boolean>(() => {
    try {
      return sessionStorage.getItem(DISCLOSURE_DISMISSED_KEY) !== "1";
    } catch {
      return true;
    }
  });

  const [farmerView, setFarmerView] = useState<"publish" | "orders">("publish");
  const [openLotsCount, setOpenLotsCount] = useState<number>(0);

  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [recentLots, setRecentLots] = useState<RecentLotItem[]>(loadRecentLots);
  const [trackInput, setTrackInput] = useState("");
  const [activeEventId, setActiveEventId] = useState<string | null>(null);

  // Step 1: Category & Crop Picker
  const [commodities, setCommodities] = useState<Commodity[]>([]);
  const [commoditiesLoading, setCommoditiesLoading] = useState(true);
  const [selectedCategory, setSelectedCategory] = useState<CommodityCategory | null>(null);
  const [cropSearch, setCropSearch] = useState("");
  const [selectedCrop, setSelectedCrop] = useState<Commodity | null>(null);

  // Step 2: Price-Free Lot Details
  const [quantityKg, setQuantityKg] = useState<string>("750");
  const [grade, setGrade] = useState<CropGrade>("A");
  const [pincode, setPincode] = useState<string>("563116");
  const [pincodeQuery, setPincodeQuery] = useState<string>("563116");
  const [pincodeMatches, setPincodeMatches] = useState<PincodeInfo[]>([]);
  const [showPinDropdown, setShowPinDropdown] = useState(false);

  const [sellThresholdKg, setSellThresholdKg] = useState<number>(1000);
  const [allowSplit, setAllowSplit] = useState<boolean>(true);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [maxRadiusKm, setMaxRadiusKm] = useState("");
  const [maxBuyers, setMaxBuyers] = useState("");
  const [notes, setNotes] = useState("");

  const [publishing, setPublishing] = useState(false);
  const [publishError, setPublishError] = useState<string | null>(null);

  const refreshOpenLotsCount = useCallback(async () => {
    try {
      const openLots = await api.listSellEvents("OPEN");
      setOpenLotsCount(openLots.length);
    } catch {
      // Ignore transient poll errors
    }
  }, []);

  useEffect(() => {
    void refreshOpenLotsCount();
    const timer = setInterval(() => {
      void refreshOpenLotsCount();
    }, 10000);
    return () => clearInterval(timer);
  }, [refreshOpenLotsCount]);

  useEffect(() => {
    let active = true;
    api
      .listCommodities()
      .then((res) => {
        if (active) setCommodities(res.items);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setCommoditiesLoading(false);
      });
    api
      .getSystemConfig()
      .then((res) => {
        if (!active) return;
        const found = res.items.find(
          (item) => item.config_key === "single_sell_threshold_kg"
        );
        const parsed = found ? Number(found.config_value) : NaN;
        if (!Number.isNaN(parsed) && parsed > 0) {
          setSellThresholdKg(parsed);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const q = pincodeQuery.trim();
    if (!q || !showPinDropdown) {
      setPincodeMatches([]);
      return;
    }
    const timer = setTimeout(() => {
      api
        .searchPincodes(q, 10)
        .then(setPincodeMatches)
        .catch(() => setPincodeMatches([]));
    }, 180);
    return () => clearTimeout(timer);
  }, [pincodeQuery, showPinDropdown]);

  const commoditiesById = useMemo(() => {
    const map: Record<number, Commodity> = {};
    for (const c of commodities) map[c.id] = c;
    return map;
  }, [commodities]);

  const countsByCategory = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const c of commodities) {
      counts[c.category] = (counts[c.category] ?? 0) + 1;
    }
    return counts;
  }, [commodities]);

  const filteredCrops = useMemo(() => {
    return commodities.filter((c) => {
      if (selectedCategory && c.category !== selectedCategory) return false;
      if (cropSearch.trim() && !matchesCropQuery(c.name, cropSearch)) {
        return false;
      }
      return true;
    });
  }, [commodities, selectedCategory, cropSearch]);

  const parsedQty = Number(quantityKg) || 0;
  const autoSellMode: SellMode =
    parsedQty > sellThresholdKg ? "SINGLE" : "DISTRIBUTED";
  const effectiveSellMode = autoSellMode;

  const handleDismissDisclosure = () => {
    setDisclosureVisible(false);
    try {
      sessionStorage.setItem(DISCLOSURE_DISMISSED_KEY, "1");
    } catch {
      // Ignore storage errors
    }
  };

  const handleTrackSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = trackInput.trim();
    if (!cleaned) return;
    setActiveEventId(cleaned);
    setStep(3);
  };

  const handlePublish = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCrop) return;
    setPublishing(true);
    setPublishError(null);
    try {
      const payload = {
        commodity_id: selectedCrop.id,
        grade,
        quantity_kg: parsedQty,
        pincode: pincode.trim(),
        sell_mode: effectiveSellMode,
        allow_split: effectiveSellMode === "SINGLE" ? false : allowSplit,
        ...(maxRadiusKm.trim() ? { max_radius_km: Number(maxRadiusKm) } : {}),
        ...(maxBuyers.trim() ? { max_buyers: Number(maxBuyers) } : {}),
        ...(notes.trim() ? { notes: notes.trim() } : {}),
      };
      const res = await api.publishSellEvent(payload);
      const updated = saveRecentLot({
        event_id: res.event.event_id,
        commodity_name: selectedCrop.name,
        quantity_kg: parsedQty,
        pincode: res.event.pincode,
        created_at: res.event.created_at,
      });
      setRecentLots(updated);
      setActiveEventId(res.event.event_id);
      setStep(3);
      void refreshOpenLotsCount();
    } catch (err) {
      setPublishError(
        err instanceof ApiError ? err.message : "Failed to publish sell event"
      );
    } finally {
      setPublishing(false);
    }
  };

  const savedEventIds = useMemo(
    () => recentLots.map((lot) => lot.event_id),
    [recentLots]
  );

  return (
    <div className="space-y-4">
      {/* Top-Level Farmer Sub-Navigation: Publish New Lot vs. My Orders & Quotes */}
      <div
        role="tablist"
        aria-label="Farmer workspace sections"
        className="grid grid-cols-2 gap-1.5 rounded-xl border border-slate-200 bg-slate-100 p-1.5"
      >
        <button
          type="button"
          role="tab"
          aria-selected={farmerView === "publish"}
          onClick={() => setFarmerView("publish")}
          className={`tap-target flex cursor-pointer items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs transition-all sm:text-sm ${
            farmerView === "publish"
              ? "border-violet-800 bg-violet-700 font-semibold text-white shadow-md ring-2 ring-violet-300/60"
              : "border-violet-300 bg-violet-100/80 font-medium text-violet-900 hover:bg-violet-200/80"
          }`}
        >
          <PlusCircle className="h-4 w-4 shrink-0" />
          <span className="truncate">{t("tabPublishLot")}</span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={farmerView === "orders"}
          onClick={() => setFarmerView("orders")}
          className={`tap-target flex cursor-pointer items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs transition-all sm:text-sm ${
            farmerView === "orders"
              ? "border-violet-800 bg-violet-700 font-semibold text-white shadow-md ring-2 ring-violet-300/60"
              : "border-violet-300 bg-violet-100/80 font-medium text-violet-900 hover:bg-violet-200/80"
          }`}
        >
          <ClipboardList className="h-4 w-4 shrink-0" />
          <span className="truncate">{t("tabMyOrdersQuotes")}</span>
          {openLotsCount > 0 && (
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-bold leading-none ${
                farmerView === "orders"
                  ? "bg-white/20 text-white"
                  : "bg-violet-200 text-violet-900"
              }`}
            >
              {openLotsCount}
            </span>
          )}
        </button>
      </div>

      {/* Dismissible Simulator & Zero-PII Disclosure Strip */}
      {disclosureVisible && (
        <div className="flex items-start justify-between gap-3 rounded-2xl border border-amber-200 bg-[#FFFBEB] px-4 py-3 text-xs text-amber-950 shadow-sm">
          <div className="flex items-start gap-2">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[#D97706]" />
            <span>
              <strong>{t("disclosureTitle")}</strong> {t("disclosureBody")}
            </span>
          </div>
          <button
            type="button"
            onClick={handleDismissDisclosure}
            aria-label="Dismiss disclosure"
            className="rounded-lg p-1 text-amber-800 hover:bg-amber-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {farmerView === "orders" ? (
        <FarmerOrdersView
          savedEventIds={savedEventIds}
          onOpenLotTracker={(eventId) => {
            setActiveEventId(eventId);
            setStep(3);
            setFarmerView("publish");
          }}
          onOpenLotsCountChange={setOpenLotsCount}
        />
      ) : (
        <>

      {/* Quick Track by Event ID + Recent Lots */}
      <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm transition-all hover:border-violet-300 hover:shadow-md">
        <form
          onSubmit={handleTrackSubmit}
          className="flex flex-col gap-2 sm:flex-row sm:items-center"
        >
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={trackInput}
              onChange={(e) => setTrackInput(e.target.value)}
              placeholder={t("trackPlaceholder")}
              className="tap-target w-full rounded-xl border border-slate-300 pl-9 pr-3 text-sm focus:border-violet-600 focus:outline-none"
            />
          </div>
          <button
            type="submit"
            className="tap-target cursor-pointer rounded-xl border border-violet-600 bg-violet-600 px-4 text-xs font-bold text-white shadow-sm transition hover:bg-violet-700"
          >
            {t("trackBtn")}
          </button>
        </form>

        {recentLots.length > 0 && (
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-500">
              <History className="h-3.5 w-3.5" />
              {t("recentLots")}
            </span>
            {recentLots.map((lot) => (
              <button
                key={lot.event_id}
                type="button"
                onClick={() => {
                  setActiveEventId(lot.event_id);
                  setStep(3);
                }}
                className={`cursor-pointer rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
                  activeEventId === lot.event_id && step === 3
                    ? "border-violet-600 bg-violet-600 text-white"
                    : "border-slate-200 bg-slate-50 text-slate-700 hover:border-violet-300 hover:bg-violet-50 hover:text-violet-700"
                }`}
              >
                <span className="font-mono">{lot.event_id}</span> ·{" "}
                {getLocalizedCropName(lot.commodity_name, lang)} ({lot.quantity_kg}kg)
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Stepper Header */}
      <div className="grid grid-cols-3 gap-1.5 rounded-xl border border-slate-200 bg-slate-100 p-1.5">
        {[
          { num: 1, title: t("step1Title") },
          { num: 2, title: t("step2Title") },
          { num: 3, title: t("step3Title") },
        ].map(({ num, title }) => {
          const active = step === num;
          const clickable =
            num === 1 ||
            (num === 2 && selectedCrop !== null) ||
            (num === 3 && activeEventId !== null);
          return (
            <button
              key={num}
              type="button"
              disabled={!clickable}
              onClick={() => clickable && setStep(num as 1 | 2 | 3)}
              className={`tap-target rounded-lg border px-2 text-xs transition-all ${
                active
                  ? "cursor-pointer border-violet-800 bg-violet-700 font-semibold text-white shadow-md ring-2 ring-violet-300/60"
                  : clickable
                    ? "cursor-pointer border-violet-300 bg-violet-100/80 font-medium text-violet-900 hover:bg-violet-200/80"
                    : "cursor-not-allowed border-slate-200/60 bg-slate-50/80 font-medium text-slate-400"
              }`}
            >
              {title}
            </button>
          );
        })}
      </div>

      {/* STEP 1: Category & Crop Picker */}
      {step === 1 && (
        <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
          <div>
            <h2 className="text-base font-extrabold text-slate-900">
              {t("whatSelling")}
            </h2>
            <p className="text-xs text-slate-500">
              {t("whatSellingSub")} ({commodities.length || 127} {t("cropsUnit")})
            </p>
          </div>

          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
            {CATEGORIES.map(({ id, labelKey, icon: Icon, iconBadgeClass }) => {
              const selected = selectedCategory === id;
              const cropCount = countsByCategory[id] ?? 0;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() =>
                    setSelectedCategory((prev) => (prev === id ? null : id))
                  }
                  className={`flex min-h-[70px] cursor-pointer items-center gap-2.5 rounded-2xl border p-3 text-left transition-all hover:border-violet-300 hover:shadow-md ${
                    selected
                      ? "border-violet-600 bg-violet-50/70 ring-2 ring-violet-600"
                      : "border-slate-200 bg-white shadow-sm"
                  }`}
                >
                  <div
                    className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
                      selected
                        ? "bg-violet-600 text-white"
                        : iconBadgeClass
                    }`}
                  >
                    <Icon className="h-5 w-5" />
                  </div>
                  <div className="min-w-0">
                    <div className="truncate text-xs font-bold text-slate-900">
                      {t(labelKey)}
                    </div>
                    <span className="mt-0.5 inline-block rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-600">
                      {cropCount} {t("cropsUnit")}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>

          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={cropSearch}
              onChange={(e) => setCropSearch(e.target.value)}
              placeholder={t("cropSearchPlaceholder")}
              className="tap-target w-full rounded-xl border border-slate-300 pl-9 pr-3 text-sm focus:border-violet-600 focus:outline-none"
            />
          </div>

          {commoditiesLoading ? (
            <div className="flex items-center justify-center py-8 text-sm text-slate-500">
              <Loader2 className="mr-2 h-4 w-4 animate-spin text-violet-600" />{" "}
              {t("loadingCrops")}
            </div>
          ) : (
            <div className="grid max-h-80 grid-cols-2 gap-2 overflow-y-auto pr-1 sm:grid-cols-3">
              {filteredCrops.map((crop) => {
                const localized = getLocalizedCropName(crop.name, lang);
                const isSelected = selectedCrop?.id === crop.id;
                return (
                  <button
                    key={crop.id}
                    type="button"
                    onClick={() => {
                      setSelectedCrop(crop);
                      setStep(2);
                    }}
                    className={`tap-target flex cursor-pointer flex-col items-start justify-center rounded-xl border px-3 py-2 text-left transition hover:border-violet-300 hover:shadow-sm ${
                      isSelected
                        ? "border-violet-600 bg-violet-50/70 ring-2 ring-violet-600"
                        : "border-slate-200 bg-white hover:bg-violet-50/40"
                    }`}
                  >
                    <span className="text-sm font-bold text-slate-900">
                      {localized}
                    </span>
                    <span className="text-[11px] text-slate-500">
                      {lang !== "en" ? `${crop.name} · ` : ""}
                      {t(getCategoryTranslationKey(crop.category))}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* STEP 2: Lot Details (Price-Free) */}
      {step === 2 && selectedCrop && (
        <form
          onSubmit={(e) => void handlePublish(e)}
          className="space-y-5 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5"
        >
          <div className="flex items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <div>
              <span className="text-[11px] font-semibold uppercase text-violet-700">
                {t("priceFreeTag")}
              </span>
              <h2 className="text-lg font-extrabold text-slate-900">
                {getLocalizedCropName(selectedCrop.name, lang)}{" "}
                <span className="text-sm font-medium text-slate-500">
                  ({lang !== "en" ? `${selectedCrop.name} · ` : ""}
                  {t(getCategoryTranslationKey(selectedCrop.category))})
                </span>
              </h2>
            </div>
            <button
              type="button"
              onClick={() => setStep(1)}
              className="tap-target inline-flex cursor-pointer items-center gap-1 rounded-xl border border-slate-300 bg-white px-3 text-xs font-semibold text-slate-700 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition hover:border-violet-300 hover:bg-violet-50 hover:text-violet-700"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> {t("changeBtn")}
            </button>
          </div>

          {/* Quantity (kg) + quick-tap chips */}
          <div>
            <label
              htmlFor="qty-input"
              className="block text-sm font-bold text-slate-800"
            >
              {t("quantityLabel")}
            </label>
            <input
              id="qty-input"
              type="number"
              min="1"
              step="1"
              required
              value={quantityKg}
              onChange={(e) => setQuantityKg(e.target.value)}
              className="tap-target mt-1.5 w-full rounded-xl border border-slate-300 px-3.5 text-base font-bold text-slate-900 focus:border-violet-600 focus:outline-none"
            />
            <div className="mt-2 flex flex-wrap gap-2">
              {QTY_PRESETS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => setQuantityKg(String(preset))}
                  className={`tap-target cursor-pointer rounded-xl border px-3.5 text-xs font-bold transition ${
                    Number(quantityKg) === preset
                      ? "border-violet-600 bg-violet-600 text-white"
                      : "border-slate-200 bg-slate-50 text-slate-700 hover:border-violet-300 hover:bg-violet-50 hover:text-violet-700"
                  }`}
                >
                  {preset.toLocaleString("en-IN")} kg
                </button>
              ))}
            </div>
          </div>

          {/* Quality Grade */}
          <div>
            <span className="block text-sm font-bold text-slate-800">
              {t("qualityGradeLabel")}
            </span>
            <div className="mt-1.5 grid grid-cols-3 gap-2">
              {(
                [
                  ["A", t("gradeA"), t("gradeADesc")],
                  ["B", t("gradeB"), t("gradeBDesc")],
                  ["C", t("gradeC"), t("gradeCDesc")],
                ] as const
              ).map(([g, title, desc]) => (
                <button
                  key={g}
                  type="button"
                  onClick={() => setGrade(g)}
                  className={`tap-target flex cursor-pointer flex-col items-center justify-center rounded-xl border p-2.5 transition ${
                    grade === g
                      ? "border-violet-600 bg-violet-600 text-white shadow-sm"
                      : "border-slate-200 bg-white text-slate-800 hover:border-violet-300 hover:bg-violet-50/60"
                  }`}
                >
                  <span className="text-sm font-bold">{title}</span>
                  <span
                    className={`text-[11px] ${
                      grade === g ? "text-violet-100" : "text-slate-500"
                    }`}
                  >
                    {desc}
                  </span>
                </button>
              ))}
            </div>
          </div>

          {/* Karnataka Pincode Autocomplete + Demo Presets */}
          <div className="relative">
            <label
              htmlFor="pincode-input"
              className="block text-sm font-bold text-slate-800"
            >
              {t("pickupPincodeLabel")}
            </label>
            <div className="relative mt-1.5">
              <MapPin className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-violet-600" />
              <input
                id="pincode-input"
                type="text"
                required
                minLength={6}
                maxLength={10}
                value={pincodeQuery}
                onFocus={() => setShowPinDropdown(true)}
                onChange={(e) => {
                  setPincodeQuery(e.target.value);
                  setPincode(e.target.value);
                  setShowPinDropdown(true);
                }}
                placeholder={t("pincodePlaceholder")}
                className="tap-target w-full rounded-xl border border-slate-300 pl-9 pr-3 text-sm font-semibold focus:border-violet-600 focus:outline-none"
              />
            </div>
            <p className="mt-1 text-[11px] font-medium text-slate-500">
              {t("pincodeHelper")}
            </p>

            {showPinDropdown && pincodeMatches.length > 0 && (
              <div className="absolute z-20 mt-1 max-h-52 w-full overflow-y-auto rounded-xl border border-slate-200 bg-white shadow-lg">
                {pincodeMatches.map((pm) => (
                  <button
                    key={pm.pincode}
                    type="button"
                    onClick={() => {
                      setPincode(pm.pincode);
                      setPincodeQuery(pm.pincode);
                      setShowPinDropdown(false);
                    }}
                    className="tap-target flex w-full cursor-pointer items-center justify-between border-b border-slate-100 px-3 py-2 text-left text-xs last:border-b-0 hover:bg-violet-50"
                  >
                    <span>
                      <strong className="font-mono text-violet-700">
                        {pm.pincode}
                      </strong>{" "}
                      · {pm.office_name}
                    </span>
                    <span className="text-slate-500">{pm.district}</span>
                  </button>
                ))}
              </div>
            )}

            <div className="mt-2 flex flex-wrap gap-1.5">
              {PINCODE_PRESETS.map((preset) => (
                <button
                  key={preset.pincode}
                  type="button"
                  onClick={() => {
                    setPincode(preset.pincode);
                    setPincodeQuery(preset.pincode);
                    setShowPinDropdown(false);
                  }}
                  className={`cursor-pointer rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                    pincode === preset.pincode
                      ? "border-violet-600 bg-violet-50 text-violet-800"
                      : "border-slate-200 bg-slate-50 text-slate-600 hover:border-violet-300 hover:bg-violet-50/50"
                  }`}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>

          {/* Sell Mode (Locked by Quantity vs Threshold) */}
          <div>
            <div className="flex items-center justify-between">
              <span className="text-sm font-bold text-slate-800">
                {t("sellRoutingMode")}
              </span>
              <span className="text-[11px] font-semibold text-violet-700">
                {t("autoSelected")}: {autoSellMode}
              </span>
            </div>
            <div className="mt-1.5 grid grid-cols-2 gap-2">
              <button
                type="button"
                disabled={effectiveSellMode !== "DISTRIBUTED"}
                className={`tap-target flex flex-col items-start justify-center rounded-xl border p-3 text-left transition ${
                  effectiveSellMode === "DISTRIBUTED"
                    ? "border-violet-800 bg-violet-700 text-white shadow-md ring-2 ring-violet-300/60"
                    : "cursor-not-allowed border-slate-200 bg-slate-100 text-slate-400 opacity-85"
                }`}
              >
                <span className="flex items-center gap-1.5 text-xs font-bold">
                  {effectiveSellMode !== "DISTRIBUTED" && (
                    <Lock className="h-3.5 w-3.5 shrink-0" />
                  )}
                  {t("modeDistributed")}
                </span>
                <span
                  className={`text-[11px] ${
                    effectiveSellMode === "DISTRIBUTED"
                      ? "text-violet-100"
                      : "text-slate-400"
                  }`}
                >
                  {effectiveSellMode === "DISTRIBUTED"
                    ? t("modeDistributedSub")
                    : `Available for lots ≤ ${sellThresholdKg.toLocaleString("en-IN")} kg`}
                </span>
              </button>

              <button
                type="button"
                disabled={effectiveSellMode !== "SINGLE"}
                className={`tap-target flex flex-col items-start justify-center rounded-xl border p-3 text-left transition ${
                  effectiveSellMode === "SINGLE"
                    ? "border-violet-800 bg-violet-700 text-white shadow-md ring-2 ring-violet-300/60"
                    : "cursor-not-allowed border-slate-200 bg-slate-100 text-slate-400 opacity-85"
                }`}
              >
                <span className="flex items-center gap-1.5 text-xs font-bold">
                  {effectiveSellMode !== "SINGLE" && (
                    <Lock className="h-3.5 w-3.5 shrink-0" />
                  )}
                  {t("modeSingle")}
                </span>
                <span
                  className={`text-[11px] ${
                    effectiveSellMode === "SINGLE"
                      ? "text-violet-100"
                      : "text-slate-400"
                  }`}
                >
                  {effectiveSellMode === "SINGLE"
                    ? t("modeSingleSub")
                    : `Available for lots > ${sellThresholdKg.toLocaleString("en-IN")} kg`}
                </span>
              </button>
            </div>

            {effectiveSellMode === "DISTRIBUTED" && (
              <div className="mt-2.5 rounded-xl border border-violet-200 bg-violet-50/70 p-3">
                <label className="flex cursor-pointer items-center justify-between gap-3">
                  <div>
                    <div className="text-xs font-bold text-slate-900">
                      {t("allowSplitLabel")}
                    </div>
                    <p className="mt-0.5 text-[11px] text-slate-600">
                      {t("allowSplitHelper")}
                    </p>
                  </div>
                  <input
                    type="checkbox"
                    checked={allowSplit}
                    onChange={(e) => setAllowSplit(e.target.checked)}
                    className="h-5 w-5 shrink-0 cursor-pointer rounded accent-violet-700"
                  />
                </label>
              </div>
            )}
          </div>

          {/* Collapsible Advanced Reach */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/70">
            <button
              type="button"
              onClick={() => setShowAdvanced((s) => !s)}
              className="tap-target flex w-full items-center justify-between px-3.5 text-xs font-bold text-slate-700"
            >
              <span className="inline-flex items-center gap-1.5">
                <Sliders className="h-4 w-4 text-violet-600" />
                {t("advancedReach")}
              </span>
              {showAdvanced ? (
                <ChevronUp className="h-4 w-4" />
              ) : (
                <ChevronDown className="h-4 w-4" />
              )}
            </button>
            {showAdvanced && (
              <div className="grid grid-cols-2 gap-3 border-t border-slate-200 p-3.5">
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600">
                    {t("maxRadiusLabel")}
                  </label>
                  <input
                    type="number"
                    min="1"
                    value={maxRadiusKm}
                    onChange={(e) => setMaxRadiusKm(e.target.value)}
                    placeholder={effectiveSellMode === "SINGLE" ? "100" : "25"}
                    className="tap-target mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600">
                    {t("maxBuyersLabel")}
                  </label>
                  <input
                    type="number"
                    min="1"
                    value={maxBuyers}
                    onChange={(e) => setMaxBuyers(e.target.value)}
                    placeholder={effectiveSellMode === "SINGLE" ? "5" : "10"}
                    className="tap-target mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm"
                  />
                </div>
              </div>
            )}
          </div>

          {/* Optional Zero-PII Notes */}
          <div>
            <label
              htmlFor="notes-input"
              className="block text-sm font-bold text-slate-800"
            >
              {t("lotNotesLabel")}
            </label>
            <textarea
              id="notes-input"
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder={t("lotNotesPlaceholder")}
              className="mt-1.5 w-full rounded-xl border border-slate-300 p-3 text-sm focus:border-violet-600 focus:outline-none"
            />
            <p className="mt-1 text-[11px] font-medium text-[#D97706]">
              {t("zeroPiiHelper")}
            </p>
          </div>

          {publishError && (
            <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs font-medium text-rose-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{publishError}</span>
            </div>
          )}

          <button
            type="submit"
            disabled={publishing}
            className="tap-target flex w-full cursor-pointer items-center justify-center gap-2 rounded-2xl bg-violet-600 px-4 text-base font-bold text-white shadow-md transition hover:bg-violet-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {publishing ? (
              <>
                <Loader2 className="h-5 w-5 animate-spin" />
                {t("publishingBtn")}
              </>
            ) : (
              t("publishBtn")
            )}
          </button>
        </form>
      )}

      {/* STEP 3: Live Quote Tracker */}
      {step === 3 && activeEventId && (
        <LotTracker
          eventId={activeEventId}
          commoditiesById={commoditiesById}
          onSelectEventId={(id) => setActiveEventId(id)}
          onPublishAnother={() => {
            setStep(1);
            setSelectedCrop(null);
            setPublishError(null);
          }}
        />
      )}
        </>
      )}
    </div>
  );
}
