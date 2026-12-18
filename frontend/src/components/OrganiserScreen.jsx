import { useState } from "react";
import { approveShelter, getOrganiserSummary, getShelters, rejectShelter } from "../api";
import { formatUpdatedLabel, useVisibilityPoll } from "../utils";
import { Button, Card, EmptyState, SkeletonList, StatusPill } from "./ui";

const DEMO_OPTIONS = [
  { label: "Off (Live)", value: "" },
  { label: "4 °C", value: "4" },
  { label: "10 °C", value: "10" },
];

export default function OrganiserScreen({ demoTemp, onChangeDemoTemp, onToast }) {
  const [pendingShelters, setPendingShelters] = useState([]);
  const [stats, setStats] = useState({
    totalDonated: 0,
    totalDelivered: 0,
    openRequests: 0,
    activeClaims: 0,
  });
  const [mismatches, setMismatches] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busyShelterId, setBusyShelterId] = useState("");
  const [updatedAt, setUpdatedAt] = useState(0);

  async function loadDashboard({ silent = false } = {}) {
    if (!silent) setLoading(true);
    try {
      const [shelterData, summaryData] = await Promise.all([
        getShelters("PENDING"),
        getOrganiserSummary(),
      ]);
      setPendingShelters(shelterData.shelters || []);
      setStats(
        summaryData.stats || {
          totalDonated: 0,
          totalDelivered: 0,
          openRequests: 0,
          activeClaims: 0,
        }
      );
      setMismatches(summaryData.mismatches || []);
      setUpdatedAt(Date.now());
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useVisibilityPoll(loadDashboard, []);

  async function handleDecision(shelterId, actionFn, label) {
    setBusyShelterId(shelterId);
    try {
      await actionFn(shelterId);
      onToast("success", `Shelter ${label}.`);
      await loadDashboard({ silent: true });
    } catch (err) {
      onToast("error", err.message);
    } finally {
      setBusyShelterId("");
    }
  }

  return (
    <div>
      <section className="section">
        <div className="section-header">
          <div>
            <h2>📊 Overview</h2>
            {updatedAt > 0 && <span className="meta">{formatUpdatedLabel(updatedAt)}</span>}
          </div>
          <Button variant="secondary" onClick={() => loadDashboard()} disabled={loading}>
            Refresh
          </Button>
        </div>

        <div className="stats-grid">
          <div className="stat-tile">
            <div className="stat-value">{loading ? "—" : stats.totalDonated}</div>
            <div className="stat-label">Items Donated</div>
          </div>
          <div className="stat-tile">
            <div className="stat-value">{loading ? "—" : stats.totalDelivered}</div>
            <div className="stat-label">Items Delivered</div>
          </div>
          <div className="stat-tile">
            <div className="stat-value">{loading ? "—" : stats.openRequests}</div>
            <div className="stat-label">Open Requests</div>
          </div>
          <div className="stat-tile">
            <div className="stat-value">{loading ? "—" : stats.activeClaims}</div>
            <div className="stat-label">Active Claims</div>
          </div>
        </div>
      </section>

      <div className="grid-2">
        <div>
          <section className="section">
            <div className="section-header">
              <h2>🛡️ Pending Shelters</h2>
            </div>

            {loading && <SkeletonList count={2} />}
            {!loading && error && <div className="state-box error">{error}</div>}
            {!loading && !error && pendingShelters.length === 0 && (
              <EmptyState
                icon="✅"
                title="All caught up"
                description="No pending shelters awaiting approval."
              />
            )}
            {!loading &&
              !error &&
              pendingShelters.map((s) => {
                const isBusy = busyShelterId === s.shelterId;
                return (
                  <Card
                    key={s.shelterId}
                    title={`🏠 ${s.name}`}
                    subtitle={`People: ${s.peopleCount} · Phone: ${s.phone}`}
                    pill={<StatusPill status={s.status}>{s.status}</StatusPill>}
                  >
                    <div className="meta">
                      📍 Coords: {s.lat}, {s.lng}
                    </div>
                    <div className="btn-row">
                      <Button
                        disabled={isBusy}
                        onClick={() => handleDecision(s.shelterId, approveShelter, "approved")}
                      >
                        {isBusy ? "Working..." : "Approve"}
                      </Button>
                      <Button
                        variant="danger"
                        disabled={isBusy}
                        onClick={() => handleDecision(s.shelterId, rejectShelter, "rejected")}
                      >
                        Reject
                      </Button>
                    </div>
                  </Card>
                );
              })}
          </section>

          <section className="section">
            <div className="section-header">
              <h2>⚠️ Count-Mismatch Alerts</h2>
            </div>

            {loading && <SkeletonList count={1} />}
            {!loading && error && <div className="state-box error">{error}</div>}
            {!loading && !error && mismatches.length === 0 && (
              <EmptyState
                icon="✨"
                title="No count mismatches"
                description="All confirmed deliveries matched their pickup counts."
              />
            )}
            {!loading &&
              !error &&
              mismatches.map((m) => (
                <Card
                  key={m.claimId}
                  title={`${m.volunteerName} · ${m.collectionPoint} → ${m.shelterName}`}
                  subtitle={m.mismatchNote}
                  pill={<StatusPill status="count_mismatch">COUNT MISMATCH</StatusPill>}
                >
                  <div className="meta">
                    Picked up: <strong className="key-num">{m.pickedUpQty}</strong> · Delivered:{" "}
                    <strong className="key-num">{m.deliveredQty}</strong>
                  </div>
                </Card>
              ))}
          </section>
        </div>

        <section className="section">
          <div className="section-header">
            <h2>🌡️ Demo Tools</h2>
          </div>
          <Card
            title="Cold Night Demo Temperature"
            subtitle="Override temperature passed to GET /requests for demo urgency sorting."
          >
            <div className="btn-row">
              {DEMO_OPTIONS.map((opt) => (
                <Button
                  key={opt.label}
                  variant={demoTemp === opt.value ? "primary" : "secondary"}
                  onClick={() => {
                    onChangeDemoTemp(opt.value);
                    onToast(
                      "success",
                      opt.value
                        ? `Demo temperature set to ${opt.label}.`
                        : "Using live Open-Meteo temperatures."
                    );
                  }}
                >
                  {opt.label}
                </Button>
              ))}
            </div>
          </Card>
        </section>
      </div>
    </div>
  );
}
