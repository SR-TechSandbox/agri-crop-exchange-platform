import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { AppRole, PortalMetrics } from "../types/api";

interface PortalMetricsFooterProps {
  activeRole: AppRole;
}

let initialVisitRecorded = false;

export function PortalMetricsFooter({ activeRole }: PortalMetricsFooterProps) {
  const [metrics, setMetrics] = useState<PortalMetrics>({
    page_hits: 0,
    requests_served: 0,
    unique_visitors: 0,
  });

  // Record a single visit on initial app load
  useEffect(() => {
    if (initialVisitRecorded) return;
    initialVisitRecorded = true;
    api
      .recordPortalVisit()
      .then(setMetrics)
      .catch(() => {
        // Non-blocking fallback
      });
  }, []);

  // Poll every 30s and refresh on major tab switches
  useEffect(() => {
    let active = true;
    const refresh = () => {
      api
        .getPortalMetrics()
        .then((data) => {
          if (active) setMetrics(data);
        })
        .catch(() => {});
    };

    const initialDelay = setTimeout(refresh, 400);
    const timer = setInterval(refresh, 30000);
    return () => {
      active = false;
      clearTimeout(initialDelay);
      clearInterval(timer);
    };
  }, [activeRole]);

  return (
    <footer className="mt-8 border-t border-violet-900 bg-violet-950 px-3 py-3 text-center text-[11px] font-semibold tracking-wider text-violet-200 sm:px-6 sm:text-xs">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-center gap-x-3 gap-y-1">
        <span>
          PAGE HITS:{" "}
          <strong className="font-bold text-white">
            {metrics.page_hits.toLocaleString("en-IN")}
          </strong>
        </span>
        <span aria-hidden="true" className="text-violet-400">
          •
        </span>
        <span>
          REQUESTS SERVED:{" "}
          <strong className="font-bold text-white">
            {metrics.requests_served.toLocaleString("en-IN")}
          </strong>
        </span>
        <span aria-hidden="true" className="text-violet-400">
          •
        </span>
        <span>
          UNIQUE VISITORS:{" "}
          <strong className="font-bold text-white">
            {metrics.unique_visitors.toLocaleString("en-IN")}
          </strong>
        </span>
      </div>
    </footer>
  );
}
