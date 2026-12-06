import { AlertTriangle, ShieldCheck, X } from "lucide-react";
import { useState } from "react";

interface PoliciesModalProps {
  open: boolean;
  onClose: () => void;
}

type PolicyTab = "farmer" | "buyer" | "renegotiation";

export function PoliciesModal({ open, onClose }: PoliciesModalProps) {
  const [tab, setTab] = useState<PolicyTab>("farmer");

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/60 p-0 sm:items-center sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="policies-title"
    >
      <div className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-t-2xl bg-white p-5 shadow-2xl sm:rounded-2xl">
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 pb-3">
          <div>
            <h2 id="policies-title" className="text-lg font-bold text-slate-900">
              Platform Policies & Simulator Disclosures
            </h2>
            <p className="text-xs text-slate-500">
              Shift-left marketplace terms for Karnataka Agri Discovery
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close policies modal"
            className="tap-target flex w-12 items-center justify-center rounded-xl text-slate-500 hover:bg-slate-100"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-4 space-y-2.5 rounded-xl border border-amber-200 bg-[#FFFBEB] p-3.5 text-xs text-amber-950">
          <div className="flex items-start gap-2 font-semibold">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#D97706]" />
            <span>
              Quotes are an assurance of interest, not a binding guarantee — subject to
              physical quality checks at pickup or APMC yard.
            </span>
          </div>
          <div className="flex items-start gap-2">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
            <span>
              <strong>Zero-PII Policy:</strong> Never share mobile numbers, email
              addresses, or Aadhaar numbers in lot notes or renegotiations. Ephemeral
              simulator records are auto-purged after 72 hours (4th-day purge).
            </span>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-3 gap-1.5 rounded-xl border border-slate-200 bg-slate-100 p-1.5">
          {(
            [
              ["farmer", "Farmer Policy"],
              ["buyer", "Buyer Policy"],
              ["renegotiation", "Renegotiation & Cancel"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`tap-target cursor-pointer rounded-lg border px-2 text-xs transition-all ${
                tab === id
                  ? "border-violet-800 bg-violet-700 font-semibold text-white shadow-md ring-2 ring-violet-300/60"
                  : "border-violet-300 bg-violet-100/80 font-medium text-violet-900 hover:bg-violet-200/80"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="mt-4 space-y-3 text-sm leading-relaxed text-slate-700">
          {tab === "farmer" && (
            <ul className="list-disc space-y-2 pl-5">
              <li>
                <strong>Price-Free Discovery:</strong> Farmers publish crop, grade
                (A/B/C), quantity, and pincode without an asking price so buyers compete
                upward.
              </li>
              <li>
                <strong>Smart Routing:</strong> Lots above 1,000 kg default to{" "}
                <em>SINGLE (APMC/eNAM)</em>; lots &le; 1,000 kg default to{" "}
                <em>DISTRIBUTED (Local Vendors &amp; ONDC Seller Apps)</em>.
              </li>
              <li>
                <strong>Save Your Event ID:</strong> Zero-login simulator tracks your
                lot via Event ID (e.g. <code>563116_06Dec_01</code>) and auto-splits
                unallocated quantities into linked child lots under the same Root ID.
              </li>
            </ul>
          )}

          {tab === "buyer" && (
            <ul className="list-disc space-y-2 pl-5">
              <li>
                <strong>Price-Time Priority:</strong> Bulk acceptance ranks quotes by
                highest net realization per kg, breaking ties by earliest submission
                (FIFO).
              </li>
              <li>
                <strong>Daily Demand &amp; Surplus Quotes:</strong> Buyer demand
                decrements only when a farmer accepts a quote. Buyers with exhausted
                daily targets may submit discounted <em>Surplus / Warehouse</em> bids.
              </li>
              <li>
                <strong>Transparent Logistics:</strong> Distributed quotes itemize
                buyer pickup handling and distance deductions; APMC quotes display
                indicative farmer yard transport costs.
              </li>
            </ul>
          )}

          {tab === "renegotiation" && (
            <ul className="list-disc space-y-2 pl-5">
              <li>
                <strong>T-5m Freeze Window:</strong> New buyer quotes freeze 5 minutes
                before lot expiry so farmers can review and accept cleanly.
              </li>
              <li>
                <strong>T-2m Validation Window:</strong> After acceptance, buyer and
                farmer have 2 minutes to inspect/renegotiate price or grade, or
                withdraw.
              </li>
              <li>
                <strong>Auto Re-Publish &amp; Root Cancel:</strong> Withdrawing within
                T-2m automatically re-publishes freed kg as a linked child lot. Root
                cancellation closes all open child lots and pending quotes.
              </li>
            </ul>
          )}
        </div>

        <button
          type="button"
          onClick={onClose}
          className="tap-target mt-6 w-full cursor-pointer rounded-xl bg-violet-600 text-sm font-semibold text-white shadow-sm transition hover:bg-violet-700"
        >
          Got It
        </button>
      </div>
    </div>
  );
}
