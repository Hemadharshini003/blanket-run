import { useEffect, useState } from "react";
import {
  createRequest,
  createShelter,
  deliverClaim,
  getRequestClaims,
  getRequests,
  getShelters,
  updateRequestNeed,
} from "../api";
import QrScanner, { parseQrPayload } from "./QrScanner";
import UrgencyBadge from "./UrgencyBadge";
import { formatCountdown } from "../utils";

export default function ShelterScreen({ initialShelterId, initialShelterName, demoTemp, onToast }) {
  const [activeShelterId, setActiveShelterId] = useState(initialShelterId);
  const [shelters, setShelters] = useState([]);
  const [requests, setRequests] = useState([]);
  const [activeClaimsByReq, setActiveClaimsByReq] = useState({});
  const [isDemoMode, setIsDemoMode] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // Register new shelter form
  const [regName, setRegName] = useState("");
  const [regPhone, setRegPhone] = useState("+91");
  const [regPeople, setRegPeople] = useState("40");
  const [regLat, setRegLat] = useState("11.0168");
  const [regLng, setRegLng] = useState("76.9558");
  const [registering, setRegistering] = useState(false);

  // Post request form
  const [itemType, setItemType] = useState("blankets");
  const [needed, setNeeded] = useState("25");
  const [postingReq, setPostingReq] = useState(false);

  // Inline edit needed values per requestId
  const [editNeeds, setEditNeeds] = useState({});
  const [savingReqId, setSavingReqId] = useState("");

  // QR delivery confirmation state
  const [deliveringClaim, setDeliveringClaim] = useState(null);
  const [receivedQtyInput, setReceivedQtyInput] = useState("");
  const [deliveringBusy, setDeliveringBusy] = useState(false);

  async function loadData({ silent = false } = {}) {
    if (!silent) setLoading(true);
    try {
      const [shelterData, reqData] = await Promise.all([getShelters(), getRequests(demoTemp)]);
      setShelters(shelterData.shelters || []);
      const allReqs = reqData.requests || [];
      setRequests(allReqs);
      setIsDemoMode(Boolean(reqData.demo));

      const mine = allReqs.filter((r) => r.shelterId === activeShelterId);
      const claimEntries = await Promise.all(
        mine.map(async (r) => {
          const res = await getRequestClaims(r.requestId);
          const active = (res.claims || []).filter(
            (c) => c.status === "claimed" || c.status === "picked_up"
          );
          return [r.requestId, active];
        })
      );
      setActiveClaimsByReq(Object.fromEntries(claimEntries));

      const nextEdits = {};
      for (const r of allReqs) {
        nextEdits[r.requestId] = String(r.needed);
      }
      setEditNeeds((prev) => (silent ? { ...nextEdits, ...prev } : nextEdits));
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  // Initial load + 10-second polling paused when tab is hidden so Incoming Deliveries stays fresh.
  useEffect(() => {
    loadData();
    let timerId = null;

    const startPolling = () => {
      if (timerId !== null) return;
      timerId = window.setInterval(() => {
        if (!document.hidden) {
          loadData({ silent: true });
        }
      }, 10000);
    };

    const handleVisibility = () => {
      if (document.hidden) {
        if (timerId !== null) {
          window.clearInterval(timerId);
          timerId = null;
        }
      } else {
        loadData({ silent: true });
        startPolling();
      }
    };

    if (!document.hidden) startPolling();
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      if (timerId !== null) window.clearInterval(timerId);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [demoTemp, activeShelterId]);

  useEffect(() => {
    const tick = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(tick);
  }, []);

  const activeShelter = shelters.find((s) => s.shelterId === activeShelterId);
  const activeStatus = activeShelter ? activeShelter.status : "UNKNOWN";
  const myRequests = requests.filter((r) => r.shelterId === activeShelterId);
  const incomingDeliveries = myRequests.flatMap((r) =>
    (activeClaimsByReq[r.requestId] || []).map((c) => ({ ...c, itemType: r.itemType }))
  );

  async function handleRegister(e) {
    e.preventDefault();
    setRegistering(true);
    try {
      const res = await createShelter({
        name: regName,
        phone: regPhone,
        peopleCount: Number(regPeople),
        lat: Number(regLat),
        lng: Number(regLng),
      });
      const created = res.shelter;
      setShelters((prev) => [...prev, created]);
      setActiveShelterId(created.shelterId);
      setRegName("");
      onToast("success", `Registered ${created.name} (status: ${created.status}).`);
    } catch (err) {
      onToast("error", err.message);
    } finally {
      setRegistering(false);
    }
  }

  async function handleCreateRequest(e) {
    e.preventDefault();
    setPostingReq(true);
    try {
      await createRequest({
        shelterId: activeShelterId,
        itemType,
        needed: Number(needed),
      });
      onToast("success", "Request posted.");
      await loadData();
    } catch (err) {
      // Displays the 403 message from backend if shelter is PENDING.
      onToast("error", err.message);
    } finally {
      setPostingReq(false);
    }
  }

  async function handleSaveNeed(requestId) {
    const val = Number(editNeeds[requestId]);
    if (!Number.isInteger(val) || val < 0) {
      onToast("error", "Needed quantity must be a whole number >= 0.");
      return;
    }
    setSavingReqId(requestId);
    try {
      const res = await updateRequestNeed(requestId, val);
      const flagged = res.flaggedClaims && res.flaggedClaims.length > 0;
      onToast(
        "success",
        flagged
          ? `Need updated to ${val}. Flagged ${res.flaggedClaims.length} claim(s) for review.`
          : `Need updated to ${val}.`
      );
      await loadData();
    } catch (err) {
      onToast("error", err.message);
    } finally {
      setSavingReqId("");
    }
  }

  async function handleDeliverScan(claim, rawQrText) {
    const { token, error: parseErr } = parseQrPayload(rawQrText, claim.claimId);
    if (parseErr) {
      onToast("error", parseErr);
      return;
    }
    const qtyNum = Number(receivedQtyInput);
    if (!Number.isInteger(qtyNum) || qtyNum <= 0) {
      onToast("error", "Received count must be a positive whole number.");
      return;
    }

    setDeliveringBusy(true);
    try {
      await deliverClaim(claim.claimId, { qrToken: token, received_qty: qtyNum });
      setDeliveringClaim(null);
      onToast("success", `Confirmed delivery of ${qtyNum} items.`);
      await loadData();
    } catch (err) {
      onToast("error", err.message);
    } finally {
      setDeliveringBusy(false);
    }
  }

  return (
    <div>
      <section className="section">
        <div className="card">
          <div className="section-header">
            <h2>
              {activeShelter ? activeShelter.name : initialShelterName}
            </h2>
            <span className={`badge ${activeStatus.toLowerCase()}`}>{activeStatus}</span>
          </div>

          {shelters.length > 0 && (
            <div>
              <label htmlFor="active-shelter-switch">Active shelter</label>
              <select
                id="active-shelter-switch"
                value={activeShelterId}
                onChange={(e) => setActiveShelterId(e.target.value)}
              >
                {shelters.map((s) => (
                  <option key={s.shelterId} value={s.shelterId}>
                    {s.name} ({s.status})
                  </option>
                ))}
              </select>
            </div>
          )}

          {activeStatus === "PENDING" && (
            <div className="state-box error" style={{ marginTop: "10px" }}>
              Waiting for approval from an organiser before posting requests.
            </div>
          )}
        </div>
      </section>

      <section className="section">
        <div className="section-header">
          <h2>Post a Request</h2>
        </div>
        <form className="card form-grid" onSubmit={handleCreateRequest}>
          <div className="row-2">
            <div>
              <label htmlFor="req-item">Item type</label>
              <select
                id="req-item"
                value={itemType}
                onChange={(e) => setItemType(e.target.value)}
              >
                <option value="blankets">blankets</option>
                <option value="jackets">jackets</option>
              </select>
            </div>
            <div>
              <label htmlFor="req-needed">Needed</label>
              <input
                id="req-needed"
                type="number"
                min="1"
                step="1"
                value={needed}
                onChange={(e) => setNeeded(e.target.value)}
              />
            </div>
          </div>
          <button type="submit" disabled={postingReq}>
            {postingReq ? "Posting..." : "Post Request"}
          </button>
        </form>
      </section>

      <section className="section">
        <div className="section-header">
          <h2>Incoming Deliveries</h2>
        </div>
        {loading && <div className="state-box">Checking incoming deliveries...</div>}
        {!loading && error && <div className="state-box error">{error}</div>}
        {!loading && !error && incomingDeliveries.length === 0 && (
          <div className="state-box">No active volunteer deliveries right now.</div>
        )}
        {!loading &&
          !error &&
          incomingDeliveries.map((c) => (
            <div className="card" key={`alert-${c.claimId}`}>
              <div className="section-header">
                <span className="card-title">
                  {c.notice || `${c.volunteerName} is delivering ${c.quantity} ${c.itemType}`}
                </span>
                <span className={`badge ${c.status}`}>{c.status}</span>
              </div>
              <div className="meta">
                Window countdown: <strong>{formatCountdown(c.expiresAt, nowMs)}</strong>
              </div>
            </div>
          ))}
      </section>

      <section className="section">
        <div className="section-header">
          <h2>My Requests</h2>
          <button type="button" className="secondary" onClick={() => loadData()} disabled={loading}>
            Refresh
          </button>
        </div>
        {isDemoMode && <div className="demo-banner">Demo: simulated cold night</div>}
        {loading && <div className="state-box">Loading shelter requests...</div>}
        {!loading && error && <div className="state-box error">{error}</div>}
        {!loading && !error && myRequests.length === 0 && (
          <div className="state-box">No requests yet for this shelter.</div>
        )}
        {!loading &&
          !error &&
          myRequests.map((r) => {
            const incomingClaims = (activeClaimsByReq[r.requestId] || []).filter(
              (c) => c.status === "picked_up"
            );
            return (
              <div className="card" key={r.requestId}>
                <div className="card-title">{r.itemType}</div>
                <div className="meta">
                  Remaining: <strong>{r.remaining}</strong> · On the way: {r.onTheWay} · Delivered:{" "}
                  {r.delivered}
                </div>
                <UrgencyBadge urgency={r.urgency} />
                <div className="inline-edit">
                  <input
                    type="number"
                    min="0"
                    step="1"
                    aria-label="Edit needed quantity"
                    value={editNeeds[r.requestId] ?? ""}
                    onChange={(e) =>
                      setEditNeeds((prev) => ({ ...prev, [r.requestId]: e.target.value }))
                    }
                  />
                  <button
                    type="button"
                    disabled={savingReqId === r.requestId}
                    onClick={() => handleSaveNeed(r.requestId)}
                  >
                    {savingReqId === r.requestId ? "Saving..." : "Update Need"}
                  </button>
                </div>

                {incomingClaims.map((claim) => (
                  <div className="qr-panel" key={claim.claimId}>
                    <div className="meta" style={{ marginTop: 0 }}>
                      <strong>{claim.volunteerName}</strong> picked up{" "}
                      <strong>{claim.quantity}</strong> {r.itemType}.
                    </div>
                    <div className="btn-row">
                      <button
                        type="button"
                        disabled={deliveringBusy}
                        onClick={() => {
                          setDeliveringClaim(claim);
                          setReceivedQtyInput(String(claim.quantity));
                        }}
                      >
                        Scan QR to confirm delivery
                      </button>
                    </div>

                    {deliveringClaim?.claimId === claim.claimId && (
                      <div style={{ marginTop: "10px" }}>
                        <label htmlFor={`recv-qty-${claim.claimId}`}>Received count</label>
                        <input
                          id={`recv-qty-${claim.claimId}`}
                          type="number"
                          min="1"
                          step="1"
                          value={receivedQtyInput}
                          onChange={(e) => setReceivedQtyInput(e.target.value)}
                          disabled={deliveringBusy}
                        />
                        <QrScanner
                          title="Scan Volunteer QR"
                          disabled={deliveringBusy}
                          onClose={() => setDeliveringClaim(null)}
                          onResult={(raw) => handleDeliverScan(claim, raw)}
                        />
                      </div>
                    )}
                  </div>
                ))}
              </div>
            );
          })}
      </section>

      <section className="section">
        <div className="section-header">
          <h2>Register New Shelter</h2>
        </div>
        <form className="card form-grid" onSubmit={handleRegister}>
          <div>
            <label htmlFor="sh-name">Shelter name</label>
            <input
              id="sh-name"
              type="text"
              placeholder="e.g. RS Puram Night Shelter"
              value={regName}
              onChange={(e) => setRegName(e.target.value)}
              required
            />
          </div>
          <div className="row-2">
            <div>
              <label htmlFor="sh-phone">Phone</label>
              <input
                id="sh-phone"
                type="text"
                value={regPhone}
                onChange={(e) => setRegPhone(e.target.value)}
                required
              />
            </div>
            <div>
              <label htmlFor="sh-people">People count</label>
              <input
                id="sh-people"
                type="number"
                min="1"
                step="1"
                value={regPeople}
                onChange={(e) => setRegPeople(e.target.value)}
                required
              />
            </div>
          </div>
          <div className="row-2">
            <div>
              <label htmlFor="sh-lat">Latitude</label>
              <input
                id="sh-lat"
                type="number"
                step="any"
                value={regLat}
                onChange={(e) => setRegLat(e.target.value)}
                required
              />
            </div>
            <div>
              <label htmlFor="sh-lng">Longitude</label>
              <input
                id="sh-lng"
                type="number"
                step="any"
                value={regLng}
                onChange={(e) => setRegLng(e.target.value)}
                required
              />
            </div>
          </div>
          <button type="submit" disabled={registering}>
            {registering ? "Registering..." : "Register Shelter"}
          </button>
        </form>
      </section>
    </div>
  );
}
