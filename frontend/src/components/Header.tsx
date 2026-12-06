import {
  BarChart3,
  BookOpen,
  ExternalLink,
  MapPin,
  SlidersHorizontal,
  Sprout,
  Store,
} from "lucide-react";
import { useI18n } from "../i18n/I18nContext";
import type { AppRole } from "../types/api";
import { LanguageSwitcher } from "./LanguageSwitcher";

interface HeaderProps {
  activeRole: AppRole;
  onSelectRole: (role: AppRole) => void;
  onOpenPolicies: () => void;
  onOpenConfig: () => void;
}

export function Header({
  activeRole,
  onSelectRole,
  onOpenPolicies,
  onOpenConfig,
}: HeaderProps) {
  const { t } = useI18n();

  const roleItems: {
    id: AppRole;
    primary: string;
    secondary?: string;
    shortLabel: string;
    icon: typeof Sprout;
  }[] = [
    {
      id: "farmer",
      primary: t("roleFarmerShort"),
      secondary: t("roleFarmerSub"),
      shortLabel: t("roleFarmerShort"),
      icon: Sprout,
    },
    {
      id: "buyer",
      primary: t("roleBuyerShort"),
      secondary: t("roleBuyerSub"),
      shortLabel: t("roleBuyerShort"),
      icon: Store,
    },
    {
      id: "dashboard",
      primary: t("roleDashboard"),
      shortLabel: t("roleDashboardShort"),
      icon: BarChart3,
    },
  ];

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 text-slate-900 shadow-sm backdrop-blur-md">
      <div className="mx-auto flex max-w-6xl flex-col gap-2.5 px-3 py-2.5 sm:flex-row sm:items-center sm:justify-between sm:px-6">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-600 text-white shadow-sm">
              <Sprout className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
                <h1 className="text-base font-extrabold tracking-tight text-slate-900 sm:text-lg">
                  {t("appTitle")}
                </h1>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-500" />
                  <span className="hidden xs:inline">{t("liveSimulator")}</span>
                </span>
                <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-violet-200 bg-violet-50 px-2 py-0.5 text-[10px] font-bold text-violet-800">
                  <MapPin className="h-3 w-3 shrink-0 text-violet-600" />
                  <span>{t("karnatakaOnlyBadge")}</span>
                </span>
              </div>
              <p className="text-[11px] text-slate-500">
                {t("appSubtitle")}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5 sm:hidden">
            <button
              type="button"
              onClick={onOpenPolicies}
              aria-label={t("policies")}
              className="tap-target flex cursor-pointer items-center justify-center rounded-xl border border-slate-300 bg-white px-2.5 text-slate-700 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition-all hover:border-violet-300 hover:bg-violet-50 hover:text-violet-700"
            >
              <BookOpen className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={onOpenConfig}
              aria-label={t("config")}
              className="tap-target flex cursor-pointer items-center justify-center rounded-xl border border-slate-300 bg-white px-2.5 text-slate-700 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition-all hover:border-violet-300 hover:bg-violet-50 hover:text-violet-700"
            >
              <SlidersHorizontal className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex items-center justify-between gap-2 sm:hidden">
          <LanguageSwitcher />
          <a
            href="https://kar-agri-prices.duckdns.org/"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex min-h-[40px] cursor-pointer items-center gap-1.5 rounded-xl border border-emerald-300 bg-emerald-50 px-3 text-xs font-bold text-emerald-800 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition-all hover:border-emerald-400 hover:bg-emerald-100"
          >
            <span>{t("dailyPricesLink")}</span>
            <ExternalLink className="h-3.5 w-3.5 shrink-0" />
          </a>
        </div>

        <div className="flex items-center justify-between gap-2">
          <nav
            aria-label="Role switcher"
            className="grid w-full grid-cols-3 gap-1.5 rounded-xl border border-slate-200 bg-slate-100 p-1.5 sm:w-auto"
          >
            {roleItems.map(({ id, primary, secondary, shortLabel, icon: Icon }) => {
              const active = activeRole === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => onSelectRole(id)}
                  className={`tap-target flex cursor-pointer items-center justify-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs transition-all sm:px-3.5 sm:text-sm ${
                    active
                      ? "border-violet-800 bg-violet-700 font-semibold text-white shadow-md ring-2 ring-violet-300/60"
                      : "border-violet-300 bg-violet-100/80 font-medium text-violet-900 hover:bg-violet-200/80"
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span className="flex flex-col items-center leading-tight">
                    <span className="sm:hidden">{shortLabel}</span>
                    <span className="hidden sm:inline">{primary}</span>
                    {secondary && <span>{secondary}</span>}
                  </span>
                </button>
              );
            })}
          </nav>

          <div className="hidden items-center gap-2 sm:flex">
            <LanguageSwitcher />
            <a
              href="https://kar-agri-prices.duckdns.org/"
              target="_blank"
              rel="noopener noreferrer"
              className="tap-target inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-emerald-300 bg-emerald-50 px-3 text-xs font-bold text-emerald-800 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition-all hover:border-emerald-400 hover:bg-emerald-100"
            >
              <span>{t("dailyPricesLink")}</span>
              <ExternalLink className="h-3.5 w-3.5 shrink-0" />
            </a>
            <button
              type="button"
              onClick={onOpenPolicies}
              className="tap-target flex cursor-pointer items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 text-xs font-semibold text-slate-700 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition-all hover:border-violet-300 hover:bg-violet-50 hover:text-violet-700"
            >
              <BookOpen className="h-4 w-4 text-violet-600" />
              <span>{t("policies")}</span>
            </button>
            <button
              type="button"
              onClick={onOpenConfig}
              className="tap-target flex cursor-pointer items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 text-xs font-semibold text-slate-700 shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition-all hover:border-violet-300 hover:bg-violet-50 hover:text-violet-700"
            >
              <SlidersHorizontal className="h-4 w-4 text-violet-600" />
              <span>{t("config")}</span>
            </button>
          </div>
        </div>
      </div>
    </header>
  );
}
