import { useEffect, useState } from "react";
import { approveShelter, getShelters } from "../api";

const DEMO_OPTIONS = [
  { label: "Off (Live)", value: "" },
  { label: "4 °C", value: "4" },
  { label: "10 °C", value: "10" },
];

export default function OrganiserScreen({ demoTemp, onChangeDemoTemp, onToast }) {
  const [pendingShelters, setPendingShelters] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [approvingId, setApprovingId] = useState("");

  async function loadPending() {
    setLoading(true);
    try {
      const data = await getShelters("PENDING");
      setPendingShelters(data.shelters || []);
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadPending();
  }, []);

  async function handleApprove(shelterId) {
    setApprovingId(shelterId);
    try {
      await approveShelter(shelterId);
      onToast("success", "Shelter approved.");
      await loadPending();
    } catch (err) {
      onToast("error", err.message);
    } finally {
      setApprovingId("");
    }
  }

  return (
    <div>
      <section className="section">
        <div className="card">
          <div className="section-header">
            <h2>Cold Night Demo Temperature</h2>
          </div>
          <p className="meta">
            Override temperature passed to <code>GET /requests</code> for testing urgency sorting.
          </p>
          <div className="btn-row">
            {DEMO_OPTIONS.map((opt) => (
              <button
                key={opt.label}
                type="button"
                className={demoTemp === opt.value ? "" : "secondary"}
                onClick={() => {
                  onChangeDemoTemp(opt.value);
                  onToast(
                    "success",
                    opt.value ? `Demo temperature set to ${opt.label}.` : "Using live Open-Meteo temperatures."
                  );
                }}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>
      </section>

      <section className="section">
        <div className="section-header">
          <h2>Pending Shelters</h2>
          <button type="button" className="secondary" onClick={loadPending} disabled={loading}>
            Refresh
          </button>
        </div>

        {loading && <div className="state-box">Loading pending shelters...</div>}
        {!loading && error && <div className="state-box error">{error}</div>}
        {!loading && !error && pendingShelters.length === 0 && (
          <div className="state-box">No pending shelters awaiting approval.</div>
        )}
        {!loading &&
          !error &&
          pendingShelters.map((s) => (
            <div className="card" key={s.shelterId}>
              <div className="section-header">
                <span className="card-title">{s.name}</span>
                <span className="badge pending">{s.status}</span>
              </div>
              <div className="meta">
                People: {s.peopleCount} · Phone: {s.phone}
              </div>
              <div className="meta">
                Coords: {s.lat}, {s.lng}
              </div>
              <div className="btn-row">
                <button
                  type="button"
                  disabled={approvingId === s.shelterId}
                  onClick={() => handleApprove(s.shelterId)}
                >
                  {approvingId === s.shelterId ? "Approving..." : "Approve"}
                </button>
              </div>
            </div>
          ))}
      </section>
    </div>
  );
}
