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
import { formatCountdown, formatUpdatedLabel, useVisibilityPoll } from "../utils";
import { Button, Card, EmptyState, ProgressBar, SkeletonList, StatusPill } from "./ui";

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
  const [dirtyNeeds, setDirtyNeeds] = useState({});
  const [savingReqId, setSavingReqId] = useState("");
  const [updatedAt, setUpdatedAt] = useState(0);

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

      setEditNeeds((prev) => {
        const nextEdits = {};
        for (const r of allReqs) {
          nextEdits[r.requestId] = dirtyNeeds[r.requestId]
            ? prev[r.requestId]
            : String(r.needed);
        }
        return nextEdits;
      });
      setUpdatedAt(Date.now());
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useVisibilityPoll(loadData, [demoTemp, activeShelterId]);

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
      setDirtyNeeds((prev) => ({ ...prev, [requestId]: false }));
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
    <div className="grid-2">
      <div>
        <section className="section">
          <Card
            title={`🏠 ${activeShelter ? activeShelter.name : initialShelterName}`}
            pill={<StatusPill status={activeStatus}>{activeStatus}</StatusPill>}
          >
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
          </Card>
        </section>

        <section className="section">
          <div className="section-header">
            <h2>Post a Request</h2>
          </div>
          <Card>
            <form className="form-grid" onSubmit={handleCreateRequest}>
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
              <Button type="submit" disabled={postingReq}>
                {postingReq ? "Posting..." : "Post Request"}
              </Button>
            </form>
          </Card>
        </section>

        <section className="section">
          <div className="section-header">
            <h2>Register New Shelter</h2>
          </div>
          <Card>
            <form className="form-grid" onSubmit={handleRegister}>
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
              <Button type="submit" disabled={registering}>
                {registering ? "Registering..." : "Register Shelter"}
              </Button>
            </form>
          </Card>
        </section>
      </div>

      <div>
        <section className="section">
          <div className="section-header">
            <h2>🚚 Incoming Deliveries</h2>
          </div>
          {loading && <SkeletonList count={1} />}
          {!loading && error && <div className="state-box error">{error}</div>}
          {!loading && !error && incomingDeliveries.length === 0 && (
            <EmptyState
              icon="🕒"
              title="No incoming deliveries"
              description="Volunteer ETAs appear here as soon as items are claimed."
            />
          )}
          {!loading &&
            !error &&
            incomingDeliveries.map((c) => (
              <Card
                key={`alert-${c.claimId}`}
                hero
                title={c.notice || `${c.volunteerName} is delivering ${c.quantity} ${c.itemType}`}
                pill={<StatusPill status={c.status} />}
              >
                <div className="meta">
                  🕒 Window countdown: <strong className="key-num">{formatCountdown(c.expiresAt, nowMs)}</strong>
                </div>
              </Card>
            ))}
        </section>

        <section className="section">
          <div className="section-header">
            <div>
              <h2>My Requests</h2>
              {updatedAt > 0 && <span className="meta">{formatUpdatedLabel(updatedAt)}</span>}
            </div>
            <Button variant="secondary" onClick={() => loadData()} disabled={loading}>
              Refresh
            </Button>
          </div>
          {isDemoMode && <div className="demo-banner">Demo: simulated cold night</div>}
          {loading && <SkeletonList count={2} />}
          {!loading && error && <div className="state-box error">{error}</div>}
          {!loading && !error && myRequests.length === 0 && (
            <EmptyState
              icon="🛏️"
              title="No requests yet"
              description="Post a blankets or jackets request for this shelter."
            />
          )}
          {!loading &&
            !error &&
            myRequests.map((r) => {
              const incomingClaims = (activeClaimsByReq[r.requestId] || []).filter(
                (c) => c.status === "picked_up"
              );
              return (
                <Card
                  key={r.requestId}
                  title={`${r.itemType === "jackets" ? "🧥" : "🛏️"} ${r.itemType}`}
                  subtitle={`Remaining: ${r.remaining} · On the way: ${r.onTheWay} · Delivered: ${r.delivered}`}
                  pill={<StatusPill status={r.remaining > 0 ? "OPEN" : "DELIVERED"}>{r.remaining > 0 ? "OPEN" : "FULFILLED"}</StatusPill>}
                >
                  <ProgressBar
                    value={r.delivered}
                    max={r.needed}
                    label="Delivered"
                    variant="green"
                  />
                  <UrgencyBadge urgency={r.urgency} />
                  <div className="inline-edit">
                    <input
                      type="number"
                      min="0"
                      step="1"
                      aria-label="Edit needed quantity"
                      value={editNeeds[r.requestId] ?? ""}
                      onChange={(e) => {
                        setDirtyNeeds((prev) => ({ ...prev, [r.requestId]: true }));
                        setEditNeeds((prev) => ({ ...prev, [r.requestId]: e.target.value }));
                      }}
                    />
                    <Button
                      variant="secondary"
                      disabled={savingReqId === r.requestId}
                      onClick={() => handleSaveNeed(r.requestId)}
                    >
                      {savingReqId === r.requestId ? "Saving..." : "Update Need"}
                    </Button>
                  </div>

                  {incomingClaims.map((claim) => (
                    <div className="qr-panel" key={claim.claimId}>
                      <div className="meta" style={{ marginTop: 0 }}>
                        <strong>{claim.volunteerName}</strong> picked up{" "}
                        <strong className="key-num">{claim.quantity}</strong> {r.itemType}.
                      </div>
                      <div className="btn-row">
                        <Button
                          disabled={deliveringBusy}
                          onClick={() => {
                            setDeliveringClaim(claim);
                            setReceivedQtyInput(String(claim.quantity));
                          }}
                        >
                          Scan QR to confirm delivery
                        </Button>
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
                </Card>
              );
            })}
        </section>
      </div>
    </div>
  );
}
