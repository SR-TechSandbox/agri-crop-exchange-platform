import { useState } from "react";
import { ConfigDrawer } from "./components/ConfigDrawer";
import { Header } from "./components/Header";
import { PoliciesModal } from "./components/PoliciesModal";
import { PortalMetricsFooter } from "./components/PortalMetricsFooter";
import { BuyerSimulatorView } from "./components/buyer/BuyerSimulatorView";
import { ExchangeDashboard } from "./components/dashboard/ExchangeDashboard";
import { FarmerFlow } from "./components/farmer/FarmerFlow";
import { I18nProvider } from "./i18n/I18nContext";
import type { AppRole } from "./types/api";

export function App() {
  const [activeRole, setActiveRole] = useState<AppRole>("farmer");
  const [policiesOpen, setPoliciesOpen] = useState(false);
  const [configOpen, setConfigOpen] = useState(false);

  return (
    <I18nProvider>
      <div className="flex min-h-screen flex-col bg-[#F8FAFC] text-slate-900">
        <Header
          activeRole={activeRole}
          onSelectRole={setActiveRole}
          onOpenPolicies={() => setPoliciesOpen(true)}
          onOpenConfig={() => setConfigOpen(true)}
        />

        <main className="mx-auto w-full max-w-6xl flex-1 px-3 py-4 sm:px-6 sm:py-6">
          {activeRole === "farmer" && <FarmerFlow />}
          {activeRole === "buyer" && (
            <BuyerSimulatorView
              onSwitchToFarmer={() => setActiveRole("farmer")}
            />
          )}
          {activeRole === "dashboard" && <ExchangeDashboard />}
        </main>

        <PortalMetricsFooter activeRole={activeRole} />

        <PoliciesModal
          open={policiesOpen}
          onClose={() => setPoliciesOpen(false)}
        />
        <ConfigDrawer open={configOpen} onClose={() => setConfigOpen(false)} />
      </div>
    </I18nProvider>
  );
}

export default App;
