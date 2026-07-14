import { useCallback, useEffect, useState } from "react";

import { getBackendHealth, type BackendHealth } from "./api/health";

function statusClass(status: string): string {
  if (status === "ok") return "pill pill-ok";
  if (status === "error") return "pill pill-error";
  return "pill pill-warn";
}

function HealthDashboard() {
  const [health, setHealth] = useState<BackendHealth | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const refresh = useCallback(() => {
    const controller = new AbortController();
    setIsLoading(true);
    getBackendHealth(controller.signal)
      .then((result) => {
        setHealth(result);
        setError(null);
      })
      .catch((requestError: unknown) => {
        setError(requestError instanceof Error ? requestError.message : "Unable to load health");
      })
      .finally(() => setIsLoading(false));
    return controller;
  }, []);

  useEffect(() => {
    const controller = refresh();
    return () => controller.abort();
  }, [refresh]);

  return (
    <section className="panel">
      <div className="panel-heading">
        <div>
          <p className="label">System Health</p>
          <h2>Backend, Database &amp; Storage</h2>
        </div>
        <button className="secondary-button" type="button" onClick={() => refresh()} disabled={isLoading}>
          {isLoading ? "Checking..." : "Refresh"}
        </button>
      </div>

      {error ? <p className="error-text">{error}</p> : null}

      {health ? (
        <>
          <div className="summary-grid">
            <div className="info-card">
              <p className="label">Overall</p>
              <span className={statusClass(health.status)}>{health.status.toUpperCase()}</span>
            </div>
            <div className="info-card">
              <p className="label">Service</p>
              <strong>{health.service}</strong>
              <span className="muted-text">v{health.version} · {health.environment}</span>
            </div>
            <div className="info-card">
              <p className="label">Checked At</p>
              <span className="muted-text">{new Date(health.checked_at).toLocaleString()}</span>
            </div>
          </div>

          <div className="table-scroll">
            <table className="details-table">
              <thead>
                <tr>
                  <th>Check</th>
                  <th>Status</th>
                  <th>Message</th>
                  <th>Duration</th>
                </tr>
              </thead>
              <tbody>
                {(health.checks ?? []).map((check) => (
                  <tr key={check.name}>
                    <td>{check.name}</td>
                    <td>
                      <span className={statusClass(check.status)}>{check.status}</span>
                    </td>
                    <td>{check.message}</td>
                    <td>{check.duration_ms == null ? "—" : `${check.duration_ms} ms`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted-text">Storage root: {health.storage_root}</p>
        </>
      ) : (
        !error && <p className="muted-text">Loading health…</p>
      )}
    </section>
  );
}

export default HealthDashboard;
