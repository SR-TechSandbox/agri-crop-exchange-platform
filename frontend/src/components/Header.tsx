import {
  BarChart3,
  BookOpen,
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
    label: string;
    shortLabel: string;
    icon: typeof Sprout;
  }[] = [
    {
      id: "farmer",
      label: t("roleFarmer"),
      shortLabel: t("roleFarmerShort"),
      icon: Sprout,
    },
    {
      id: "buyer",
      label: t("roleBuyer"),
      shortLabel: t("roleBuyerShort"),
      icon: Store,
    },
    {
      id: "dashboard",
      label: t("roleDashboard"),
      shortLabel: t("roleDashboardShort"),
      icon: BarChart3,
    },
  ];

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 text-slate-900 shadow-sm backdrop-blur-md">
      <div className="mx-auto flex max-w-6xl flex-col gap-2.5 px-3 py-2.5 sm:flex-row sm:items-center sm:justify-between sm:px-6">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-600 text-white shadow-sm">
              <Sprout className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base font-extrabold tracking-tight text-slate-900 sm:text-lg">
                  {t("appTitle")}
                </h1>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-500" />
                  <span className="hidden xs:inline">{t("liveSimulator")}</span>
                </span>
              </div>
              <p className="text-[11px] text-slate-500">
                {t("appSubtitle")}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5 sm:hidden">
            <LanguageSwitcher />
            <button
              type="button"
              onClick={onOpenPolicies}
              aria-label={t("policies")}
              className="tap-target flex items-center justify-center rounded-xl border border-slate-200 bg-slate-100 px-2.5 text-slate-700 hover:bg-slate-200"
            >
              <BookOpen className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={onOpenConfig}
              aria-label={t("config")}
              className="tap-target flex items-center justify-center rounded-xl border border-slate-200 bg-slate-100 px-2.5 text-slate-700 hover:bg-slate-200"
            >
              <SlidersHorizontal className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex items-center justify-between gap-2">
          <nav
            aria-label="Role switcher"
            className="grid w-full grid-cols-3 gap-1 rounded-xl border border-slate-200 bg-slate-100 p-1 sm:w-auto"
          >
            {roleItems.map(({ id, label, shortLabel, icon: Icon }) => {
              const active = activeRole === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => onSelectRole(id)}
                  className={`tap-target flex items-center justify-center gap-1.5 rounded-lg px-2.5 py-2 text-xs font-semibold transition sm:px-3.5 sm:text-sm ${
                    active
                      ? "bg-emerald-600 text-white shadow-sm"
                      : "text-slate-600 hover:bg-white hover:text-slate-900"
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span className="sm:hidden">{shortLabel}</span>
                  <span className="hidden sm:inline">{label}</span>
                </button>
              );
            })}
          </nav>

          <div className="hidden items-center gap-2 sm:flex">
            <LanguageSwitcher />
            <button
              type="button"
              onClick={onOpenPolicies}
              className="tap-target flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-100 px-3 text-xs font-semibold text-slate-700 hover:bg-slate-200"
            >
              <BookOpen className="h-4 w-4 text-slate-600" />
              <span>{t("policies")}</span>
            </button>
            <button
              type="button"
              onClick={onOpenConfig}
              className="tap-target flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-100 px-3 text-xs font-semibold text-slate-700 hover:bg-slate-200"
            >
              <SlidersHorizontal className="h-4 w-4 text-slate-600" />
              <span>{t("config")}</span>
            </button>
          </div>
        </div>
      </div>
    </header>
  );
}
