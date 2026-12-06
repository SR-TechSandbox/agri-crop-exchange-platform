import { Check, ChevronDown, Loader2, Search, X } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { useI18n } from "../i18n/I18nContext";
import {
  getCategoryTranslationKey,
  getLocalizedCropName,
  matchesCropQuery,
} from "../i18n/cropTranslations";
import type { LanguageCode } from "../i18n/translations";
import type { Commodity, CommodityCategory } from "../types/api";

export interface CropSelectorProps {
  commodities: Commodity[];
  selectedCrop: Commodity | null;
  onSelectCrop: (crop: Commodity | null) => void;
  selectedCategory?: CommodityCategory | "ALL";
  onSelectCategory?: (category: CommodityCategory | "ALL") => void;
  loading?: boolean;
  disabled?: boolean;
  className?: string;
}

const CATEGORY_ORDER: CommodityCategory[] = [
  "Vegetables",
  "Fruits",
  "Grains/Millets",
  "Pulses",
  "Spices",
  "Oilseeds",
  "Plantation/Flowers",
  "Other",
];

const ALL_CATEGORIES_LABELS: Record<LanguageCode, string> = {
  en: "All Categories",
  kn: "ಎಲ್ಲಾ ವಿಭಾಗಗಳು",
  hi: "सभी श्रेणियाँ",
  ta: "அனைத்து வகைகள்",
  te: "అన్ని వర్గాలు",
  mr: "सर्व श्रेणी",
  ml: "എല്ലാ വിഭാഗങ്ങളും",
};

const COLUMN_LABELS: Record<
  LanguageCode,
  {
    categoryCol: string;
    cropCol: string;
    noMatches: string;
  }
> = {
  en: {
    categoryCol: "1. Category",
    cropCol: "2. Select Crop",
    noMatches: "No matching crops found.",
  },
  kn: {
    categoryCol: "1. ವಿಭಾಗ",
    cropCol: "2. ಬೆಳೆ ಆಯ್ಕೆಮಾಡಿ",
    noMatches: "ಹೊಂದಾಣಿಕೆಯಾಗುವ ಬೆಳೆಗಳು ಕಂಡುಬಂದಿಲ್ಲ.",
  },
  hi: {
    categoryCol: "1. श्रेणी",
    cropCol: "2. फसल चुनें",
    noMatches: "कोई मेल खाने वाली फसल नहीं मिली।",
  },
  ta: {
    categoryCol: "1. வகை",
    cropCol: "2. பயிரைத் தேர்ந்தெடுக்கவும்",
    noMatches: "பொருந்தும் பயிர்கள் எதுவும் இல்லை.",
  },
  te: {
    categoryCol: "1. వర్గం",
    cropCol: "2. పంటను ఎంచుకోండి",
    noMatches: "సరిపోయే పంటలు కనుగొనబడలేదు.",
  },
  mr: {
    categoryCol: "1. श्रेणी",
    cropCol: "2. पीक निवडा",
    noMatches: "जुळणारी पिके आढळली नाहीत.",
  },
  ml: {
    categoryCol: "1. വിഭാഗം",
    cropCol: "2. വിള തിരഞ്ഞെടുക്കുക",
    noMatches: "അനുയോജ്യമായ വിളകളൊന്നും കണ്ടെത്തിയില്ല.",
  },
};

function formatCropDisplayName(crop: Commodity, lang: LanguageCode): string {
  const localized = getLocalizedCropName(crop.name, lang);
  return lang !== "en" && localized !== crop.name
    ? `${localized} (${crop.name})`
    : localized;
}

export function CropSelector({
  commodities,
  selectedCrop,
  onSelectCrop,
  selectedCategory: controlledCategory,
  onSelectCategory,
  loading = false,
  disabled = false,
  className = "",
}: CropSelectorProps) {
  const { t, lang } = useI18n();
  const categorySelectId = useId();
  const comboboxInputId = useId();
  const listboxId = useId();

  const comboboxRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const optionRefs = useRef<(HTMLButtonElement | null)[]>([]);

  const [internalCategory, setInternalCategory] = useState<
    CommodityCategory | "ALL"
  >(() => selectedCrop?.category ?? "ALL");
  const selectedCategory =
    controlledCategory !== undefined ? controlledCategory : internalCategory;
  const updateCategory = (next: CommodityCategory | "ALL") => {
    if (onSelectCategory) {
      onSelectCategory(next);
    }
    if (controlledCategory === undefined) {
      setInternalCategory(next);
    }
  };
  const [query, setQuery] = useState<string>(() =>
    selectedCrop ? formatCropDisplayName(selectedCrop, lang) : ""
  );
  const [isOpen, setIsOpen] = useState(false);
  const [highlightedIndex, setHighlightedIndex] = useState(0);

  // Sync display text when external selectedCrop or UI language changes while dropdown is closed
  useEffect(() => {
    if (!isOpen) {
      setQuery(selectedCrop ? formatCropDisplayName(selectedCrop, lang) : "");
    }
  }, [selectedCrop, lang, isOpen]);

  // Close dropdown on click outside combobox container
  useEffect(() => {
    const handlePointerDown = (event: MouseEvent) => {
      if (
        comboboxRef.current &&
        !comboboxRef.current.contains(event.target as Node)
      ) {
        setIsOpen(false);
        setQuery(selectedCrop ? formatCropDisplayName(selectedCrop, lang) : "");
      }
    };
    document.addEventListener("mousedown", handlePointerDown);
    return () => document.removeEventListener("mousedown", handlePointerDown);
  }, [selectedCrop, lang]);

  const categoryCounts = useMemo(() => {
    const counts = new Map<CommodityCategory, number>();
    for (const crop of commodities) {
      counts.set(crop.category, (counts.get(crop.category) ?? 0) + 1);
    }
    return counts;
  }, [commodities]);

  const availableCategories = useMemo(
    () => CATEGORY_ORDER.filter((cat) => (categoryCounts.get(cat) ?? 0) > 0),
    [categoryCounts]
  );

  // Determine the filter query: when input still holds the selected crop's full label, show all in category
  const activeSearchQuery = useMemo(() => {
    if (
      selectedCrop &&
      query.trim() === formatCropDisplayName(selectedCrop, lang).trim()
    ) {
      return "";
    }
    return query;
  }, [query, selectedCrop, lang]);

  const filteredCrops = useMemo(() => {
    return commodities.filter((crop) => {
      if (selectedCategory !== "ALL" && crop.category !== selectedCategory) {
        return false;
      }
      if (activeSearchQuery.trim()) {
        return matchesCropQuery(crop.name, activeSearchQuery);
      }
      return true;
    });
  }, [commodities, selectedCategory, activeSearchQuery]);

  // Keep highlightedIndex clamped within filteredCrops bounds
  useEffect(() => {
    if (filteredCrops.length === 0) {
      setHighlightedIndex(-1);
    } else if (
      highlightedIndex < 0 ||
      highlightedIndex >= filteredCrops.length
    ) {
      setHighlightedIndex(0);
    }
  }, [filteredCrops.length, highlightedIndex]);

  // Scroll keyboard-highlighted option into view smoothly
  useEffect(() => {
    if (!isOpen || highlightedIndex < 0) return;
    const el = optionRefs.current[highlightedIndex];
    el?.scrollIntoView({ block: "nearest" });
  }, [isOpen, highlightedIndex]);

  const handleCategoryChange = (value: string) => {
    const nextCategory = value as CommodityCategory | "ALL";
    updateCategory(nextCategory);
    if (
      selectedCrop &&
      nextCategory !== "ALL" &&
      selectedCrop.category !== nextCategory
    ) {
      onSelectCrop(null);
      setQuery("");
    }
    setHighlightedIndex(0);
  };

  const handleSelectOption = (crop: Commodity) => {
    if (selectedCategory === "ALL") {
      updateCategory(crop.category);
    }
    onSelectCrop(crop);
    setQuery(formatCropDisplayName(crop, lang));
    setIsOpen(false);
  };

  const handleClear = () => {
    onSelectCrop(null);
    setQuery("");
    setHighlightedIndex(0);
    setIsOpen(true);
    inputRef.current?.focus();
  };

  const handleInputKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (disabled || loading) return;

    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (!isOpen) {
        setIsOpen(true);
        setHighlightedIndex(0);
      } else if (filteredCrops.length > 0) {
        setHighlightedIndex((prev) => (prev + 1) % filteredCrops.length);
      }
      return;
    }

    if (e.key === "ArrowUp") {
      e.preventDefault();
      if (!isOpen) {
        setIsOpen(true);
        setHighlightedIndex(Math.max(0, filteredCrops.length - 1));
      } else if (filteredCrops.length > 0) {
        setHighlightedIndex(
          (prev) => (prev - 1 + filteredCrops.length) % filteredCrops.length
        );
      }
      return;
    }

    if (e.key === "Enter") {
      if (isOpen && highlightedIndex >= 0 && filteredCrops[highlightedIndex]) {
        e.preventDefault();
        handleSelectOption(filteredCrops[highlightedIndex]);
      }
      return;
    }

    if (e.key === "Escape") {
      if (isOpen) {
        e.preventDefault();
        setIsOpen(false);
        setQuery(selectedCrop ? formatCropDisplayName(selectedCrop, lang) : "");
      }
    }
  };

  const colLabels = COLUMN_LABELS[lang] ?? COLUMN_LABELS.en;
  const allCategoriesText =
    ALL_CATEGORIES_LABELS[lang] ?? ALL_CATEGORIES_LABELS.en;
  const isDisabled = disabled || loading;

  return (
    <div className={`grid grid-cols-1 gap-3.5 md:grid-cols-2 ${className}`}>
      {/* Left Column: Category Select */}
      <div>
        <label
          htmlFor={categorySelectId}
          className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-slate-700"
        >
          {colLabels.categoryCol}
        </label>
        <div className="relative">
          <select
            id={categorySelectId}
            value={selectedCategory}
            disabled={isDisabled}
            onChange={(e) => handleCategoryChange(e.target.value)}
            className="tap-target w-full cursor-pointer appearance-none rounded-xl border border-slate-300 bg-white pl-3.5 pr-9 text-sm font-semibold text-slate-900 shadow-sm transition hover:border-violet-300 focus:border-violet-600 focus:outline-none focus:ring-2 focus:ring-violet-200 disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-400"
          >
            <option value="ALL">
              {allCategoriesText} ({commodities.length} {t("cropsUnit")})
            </option>
            {availableCategories.map((cat) => {
              const count = categoryCounts.get(cat) ?? 0;
              return (
                <option key={cat} value={cat}>
                  {t(getCategoryTranslationKey(cat))} ({count} {t("cropsUnit")})
                </option>
              );
            })}
          </select>
          <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
        </div>
      </div>

      {/* Right Column: Searchable Crop Combobox */}
      <div ref={comboboxRef} className="relative">
        <label
          htmlFor={comboboxInputId}
          className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-slate-700"
        >
          {colLabels.cropCol}
        </label>
        <div className="relative">
          {loading ? (
            <Loader2 className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 animate-spin text-violet-600" />
          ) : (
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          )}

          <input
            ref={inputRef}
            id={comboboxInputId}
            type="text"
            role="combobox"
            aria-expanded={isOpen}
            aria-controls={listboxId}
            aria-autocomplete="list"
            aria-activedescendant={
              isOpen && highlightedIndex >= 0
                ? `${listboxId}-option-${highlightedIndex}`
                : undefined
            }
            disabled={isDisabled}
            value={query}
            placeholder={
              loading ? t("loadingCrops") : t("cropSearchPlaceholder")
            }
            onFocus={() => {
              if (!isDisabled) {
                setIsOpen(true);
                setHighlightedIndex(0);
              }
            }}
            onClick={() => {
              if (!isDisabled && !isOpen) {
                setIsOpen(true);
              }
            }}
            onChange={(e) => {
              const next = e.target.value;
              setQuery(next);
              if (!next.trim() && selectedCrop) {
                onSelectCrop(null);
              }
              setIsOpen(true);
              setHighlightedIndex(0);
            }}
            onKeyDown={handleInputKeyDown}
            className="tap-target w-full rounded-xl border border-slate-300 bg-white pl-9 pr-16 text-sm font-semibold text-slate-900 shadow-sm transition placeholder:font-normal placeholder:text-slate-400 hover:border-violet-300 focus:border-violet-600 focus:outline-none focus:ring-2 focus:ring-violet-200 disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-400"
          />

          <div className="absolute right-2 top-1/2 flex -translate-y-1/2 items-center gap-0.5">
            {(query.length > 0 || selectedCrop !== null) && !isDisabled && (
              <button
                type="button"
                onClick={handleClear}
                aria-label="Clear crop selection"
                className="flex h-7 w-7 cursor-pointer items-center justify-center rounded-lg text-slate-400 transition hover:bg-violet-50 hover:text-violet-700"
              >
                <X className="h-4 w-4" />
              </button>
            )}
            <button
              type="button"
              tabIndex={-1}
              disabled={isDisabled}
              aria-label="Toggle crop options"
              onClick={() => {
                if (isDisabled) return;
                setIsOpen((open) => !open);
                inputRef.current?.focus();
              }}
              className="flex h-7 w-7 cursor-pointer items-center justify-center rounded-lg text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 disabled:cursor-not-allowed"
            >
              <ChevronDown
                className={`h-4 w-4 transition-transform ${
                  isOpen ? "rotate-180 text-violet-600" : ""
                }`}
              />
            </button>
          </div>
        </div>

        {/* Scrollable Combobox Dropdown */}
        {isOpen && !isDisabled && (
          <div
            id={listboxId}
            role="listbox"
            className="absolute z-30 mt-1.5 max-h-72 w-full overflow-y-auto rounded-xl border border-slate-200 bg-white p-1 shadow-lg"
          >
            {filteredCrops.length === 0 ? (
              <div className="px-3 py-4 text-center text-xs font-medium text-slate-500">
                {colLabels.noMatches}
              </div>
            ) : (
              filteredCrops.map((crop, index) => {
                const localized = getLocalizedCropName(crop.name, lang);
                const isSelected = selectedCrop?.id === crop.id;
                const isHighlighted = highlightedIndex === index;
                return (
                  <button
                    key={crop.id}
                    ref={(el) => {
                      optionRefs.current[index] = el;
                    }}
                    id={`${listboxId}-option-${index}`}
                    type="button"
                    role="option"
                    aria-selected={isSelected}
                    onMouseEnter={() => setHighlightedIndex(index)}
                    onClick={() => handleSelectOption(crop)}
                    className={`flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-3 py-2 text-left transition ${
                      isSelected
                        ? "bg-violet-100/90 text-violet-950"
                        : isHighlighted
                        ? "bg-violet-50 text-slate-900"
                        : "text-slate-800 hover:bg-slate-50"
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-bold text-slate-900">
                        {localized}
                      </div>
                      {lang !== "en" && localized !== crop.name && (
                        <div className="truncate text-[11px] text-slate-500">
                          {crop.name}
                        </div>
                      )}
                    </div>

                    <div className="flex shrink-0 items-center gap-1.5">
                      {selectedCategory === "ALL" && (
                        <span className="rounded-full border border-violet-200 bg-violet-50 px-2 py-0.5 text-[10px] font-semibold text-violet-800">
                          {t(getCategoryTranslationKey(crop.category))}
                        </span>
                      )}
                      {isSelected && (
                        <Check className="h-4 w-4 text-violet-700" />
                      )}
                    </div>
                  </button>
                );
              })
            )}
          </div>
        )}
      </div>
    </div>
  );
}
