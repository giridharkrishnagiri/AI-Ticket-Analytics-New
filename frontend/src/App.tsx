import { useState } from "react";

import HealthDashboard from "./HealthDashboard";
import UploadCenter from "./UploadCenter";

type Tab = "health" | "upload";

const TABS: { id: Tab; label: string }[] = [
  { id: "upload", label: "Upload Center" },
  { id: "health", label: "System Health" },
];

function App() {
  const [tab, setTab] = useState<Tab>("upload");

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <p className="brand-eyebrow">AI Ticket Analytics</p>
          <h1>AMS Ticket Analytics Platform</h1>
        </div>
        <nav className="tab-nav">
          {TABS.map((item) => (
            <button
              key={item.id}
              type="button"
              className={tab === item.id ? "tab active" : "tab"}
              onClick={() => setTab(item.id)}
            >
              {item.label}
            </button>
          ))}
        </nav>
      </header>

      <main className="app-main">
        {tab === "upload" ? <UploadCenter /> : <HealthDashboard />}
      </main>
    </div>
  );
}

export default App;
