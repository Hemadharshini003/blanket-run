import { useEffect, useState } from "react";
import {
  createClaim,
  getBundles,
  getRequests,
  getTrip,
  getVolunteerClaims,
  pickupClaim,
  releaseClaim,
} from "../api";
import QrCodeCanvas from "./QrCodeCanvas";
import QrScanner, { parseQrPayload } from "./QrScanner";
import UrgencyBadge from "./UrgencyBadge";
import { formatCountdown } from "../utils";

const DEFAULT_COORDS = { lat: 11.0168, lng: 76.9558 };

export default function VolunteerScreen({ volunteerName, demoTemp, onToast }) {
  const [requests, setRequests] = useState([]);
  const [isDemoMode, setIsDemoMode] = useState(false);
  const [bundles, setBundles] = useState([]);
  const [claims, setClaims] = useState([]);
  const [trip, setTrip] = useState(null);
  const [tripReason, setTripReason] = useState("");
  const [coords, setCoords] = useState(DEFAULT_COORDS);
  const [usingDefaultLocation, setUsingDefaultLocation] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [selectedBundleId, setSelectedBundleId] = useState("");
  const [selectedRequestId, setSelectedRequestId] = useState("");
  const [quantity, setQuantity] = useState("10");

  const [submittingClaim, setSubmittingClaim] = useState(false);
  const [claimingTrip, setClaimingTrip] = useState(false);
  const [busyClaimId, setBusyClaimId] = useState("");
  const [scanClaimId, setScanClaimId] = useState("");
  const [realQtyInput, setRealQtyInput] = useState("");
  const [showQrClaimId, setShowQrClaimId] = useState("");
  const [nowMs, setNowMs] = useState(() => Date.now());

  // Ask browser for GPS coordinates once; fall back cleanly to Coimbatore defaults.
  useEffect(() => {
    if (!navigator.geolocation) {
      setUsingDefaultLocation(true);
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setCoords({
          lat: Number(pos.coords.latitude.toFixed(4)),
          lng: Number(pos.coords.longitude.toFixed(4)),
        });
        setUsingDefaultLocation(false);
      },
      () => {
        setCoords(DEFAULT_COORDS);
        setUsingDefaultLocation(true);
      },
      { timeout: 5000, maximumAge: 60000 }
    );
  }, []);

  async function loadAll({ silent = false } = {}) {
    if (!silent) setLoading(true);
    try {
      const [reqData, bundleData, claimData, tripData] = await Promise.all([
        getRequests(demoTemp),
        getBundles(),
        getVolunteerClaims(volunteerName),
        getTrip(coords.lat, coords.lng, demoTemp),
      ]);
      const nextRequests = reqData.requests || [];
      const nextBundles = bundleData.bundles || [];
      const nextClaims = claimData.claims || [];

      setRequests(nextRequests);
      setIsDemoMode(Boolean(reqData.demo || tripData.demo));
      setBundles(nextBundles);
      setClaims(nextClaims);
      setTrip(tripData.trip || null);
      setTripReason(tripData.reason || "");
      setError("");

      // Pre-select the first available bundle and open request if none chosen yet.
      setSelectedBundleId((prev) => {
        if (prev && nextBundles.some((b) => b.bundleId === prev)) return prev;
        const firstAvail = nextBundles.find((b) => Number(b.available) > 0) || nextBundles[0];
        return firstAvail ? firstAvail.bundleId : "";
      });
      setSelectedRequestId((prev) => {
        if (prev && nextRequests.some((r) => r.requestId === prev)) return prev;
        const firstOpen = nextRequests.find((r) => Number(r.remaining) > 0) || nextRequests[0];
        return firstOpen ? firstOpen.requestId : "";
      });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  // Initial load + 10-second polling that pauses while the browser tab is hidden.
  useEffect(() => {
    loadAll();
    let timerId = null;

    const startPolling = () => {
      if (timerId !== null) return;
      timerId = window.setInterval(() => {
        if (!document.hidden) {
          loadAll({ silent: true });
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
        loadAll({ silent: true });
        startPolling();
      }
    };

    if (!document.hidden) startPolling();
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      if (timerId !== null) window.clearInterval(timerId);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [volunteerName, demoTemp, coords.lat, coords.lng]);

  // 1-second tick for live expiresAt countdowns.
  useEffect(() => {
    const tick = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(tick);
  }, []);

  async function handleClaimSubmit(e) {
    e.preventDefault();
    const qtyNum = Number(quantity);
    if (!selectedBundleId || !selectedRequestId || !Number.isInteger(qtyNum) || qtyNum <= 0) {
      onToast("error", "Pick a bundle, a request, and a positive whole quantity.");
      return;
    }

    setSubmittingClaim(true);
    try {
      await createClaim({
        bundleId: selectedBundleId,
        requestId: selectedRequestId,
        volunteerName,
        quantity: qtyNum,
      });
      onToast("success", `Claimed ${qtyNum} items.`);
      await loadAll({ silent: true });
    } catch (err) {
      // Surfaces 409 conflicts such as "Only 10 left" or network offline errors.
      onToast("error", err.message);
    } finally {
      setSubmittingClaim(false);
    }
  }

  async function handleClaimAll() {
    if (!trip || !trip.stops || trip.stops.length === 0) return;
    setClaimingTrip(true);
    const claimedIds = [];

    try {
      // Execute one atomic POST /claims per stop so every stop uses claims.py conditions.
      for (const stop of trip.stops) {
        const res = await createClaim({
          bundleId: stop.bundleId,
          requestId: trip.request.requestId,
          volunteerName,
          quantity: stop.qty,
        });
        if (res?.claim?.claimId) {
          claimedIds.push(res.claim.claimId);
        }
      }
      onToast(
        "success",
        `Claimed ${trip.totalQty} ${trip.request.itemType} across ${trip.stops.length} stop(s).`
      );
    } catch (err) {
      // Roll back any stops already claimed in this batch so partial trips never stick.
      for (const id of claimedIds) {
        try {
          await releaseClaim(id);
        } catch {
          // Best-effort rollback for each stop; server TTL also protects unpicked claims.
        }
      }
      onToast("error", err.message);
    } finally {
      setClaimingTrip(false);
      await loadAll({ silent: true });
    }
  }

  async function handleReleaseClaim(claimId) {
    setBusyClaimId(claimId);
    try {
      await releaseClaim(claimId);
      onToast("success", "Claim released back to bundle.");
      await loadAll({ silent: true });
    } catch (err) {
      onToast("error", err.message);
    } finally {
      setBusyClaimId("");
    }
  }

  async function handlePickupScan(claim, rawQrText) {
    const { token, error: parseErr } = parseQrPayload(rawQrText, claim.claimId);
    if (parseErr) {
      onToast("error", parseErr);
      return;
    }
    const qtyNum = Number(realQtyInput);
    if (!Number.isInteger(qtyNum) || qtyNum <= 0) {
      onToast("error", "Real count must be a positive whole number.");
      return;
    }

    setBusyClaimId(claim.claimId);
    try {
      await pickupClaim(claim.claimId, { qrToken: token, real_qty: qtyNum });
      setScanClaimId("");
      onToast("success", `Picked up ${qtyNum} items.`);
      await loadAll({ silent: true });
    } catch (err) {
      onToast("error", err.message);
    } finally {
      setBusyClaimId("");
    }
  }

  const bundleById = Object.fromEntries(bundles.map((b) => [b.bundleId, b]));
  const requestById = Object.fromEntries(requests.map((r) => [r.requestId, r]));

  return (
    <div>
      <section className="section">
        <div className="section-header">
          <h2>Suggested Trip</h2>
          {usingDefaultLocation && <span className="badge">Using default location</span>}
        </div>
        {isDemoMode && <div className="demo-banner">Demo: simulated cold night</div>}
        {loading && <div className="state-box">Finding best trip...</div>}
        {!loading && error && <div className="state-box error">{error}</div>}
        {!loading && !error && !trip && (
          <div className="state-box">
            <strong>No trip available.</strong> {tripReason}
          </div>
        )}
        {!loading && !error && trip && (
          <div className="card">
            <div className="card-title">
              Deliver {trip.totalQty} {trip.request.itemType} to {trip.request.shelterName}:{" "}
              {trip.stops
                .map((s) => `${s.qty} at ${s.collectionPoint} (${s.distanceKm} km)`)
                .join(" + ")}
            </div>
            <div className="urgency-row">
              <span className={`badge ${(trip.request.label || "NORMAL").toLowerCase()}`}>
                {trip.request.label}
              </span>
              <span>
                Score: <strong>{trip.request.score}</strong>
              </span>
              <span>
                · Total: <strong>{trip.totalKm} km</strong>
              </span>
            </div>
            <div className="btn-row">
              <button type="button" disabled={claimingTrip} onClick={handleClaimAll}>
                {claimingTrip ? "Claiming stops..." : "Claim All"}
              </button>
            </div>
          </div>
        )}
      </section>

      <section className="section">
        <div className="section-header">
          <h2>Claim Items</h2>
          <button
            type="button"
            className="secondary"
            onClick={() => loadAll({ silent: false })}
            disabled={loading}
          >
            Refresh
          </button>
        </div>

        <form className="card form-grid" onSubmit={handleClaimSubmit}>
          <div>
            <label htmlFor="claim-bundle">Collection bundle</label>
            <select
              id="claim-bundle"
              value={selectedBundleId}
              onChange={(e) => setSelectedBundleId(e.target.value)}
              disabled={bundles.length === 0}
            >
              {bundles.map((b) => (
                <option key={b.bundleId} value={b.bundleId}>
                  {b.collectionPoint} — {b.itemType} ({b.available} left)
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="claim-request">Shelter request</label>
            <select
              id="claim-request"
              value={selectedRequestId}
              onChange={(e) => setSelectedRequestId(e.target.value)}
              disabled={requests.length === 0}
            >
              {requests.map((r) => (
                <option key={r.requestId} value={r.requestId}>
                  {r.shelterName} — {r.itemType} (needs {r.remaining})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="claim-qty">Quantity</label>
            <input
              id="claim-qty"
              type="number"
              min="1"
              step="1"
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
            />
          </div>

          <button
            type="submit"
            disabled={submittingClaim || bundles.length === 0 || requests.length === 0}
          >
            {submittingClaim ? "Claiming..." : "Claim Bundle"}
          </button>
        </form>
      </section>

      <section className="section">
        <div className="section-header">
          <h2>Shelter Requests</h2>
        </div>
        {isDemoMode && <div className="demo-banner">Demo: simulated cold night</div>}
        {loading && <div className="state-box">Loading requests...</div>}
        {!loading && error && <div className="state-box error">{error}</div>}
        {!loading && !error && requests.length === 0 && (
          <div className="state-box">No shelter requests right now.</div>
        )}
        {!loading &&
          !error &&
          requests.map((req) => (
            <div className="card" key={req.requestId}>
              <div className="card-title">
                {req.shelterName} — {req.itemType}
              </div>
              <div className="meta">
                Remaining: <strong>{req.remaining}</strong> (Needed {req.needed} · On the way{" "}
                {req.onTheWay} · Delivered {req.delivered})
              </div>
              <UrgencyBadge urgency={req.urgency} />
            </div>
          ))}
      </section>

      <section className="section">
        <div className="section-header">
          <h2>Available Bundles</h2>
        </div>
        {loading && <div className="state-box">Loading bundles...</div>}
        {!loading && !error && bundles.length === 0 && (
          <div className="state-box">No bundles available.</div>
        )}
        {!loading &&
          !error &&
          bundles.map((b) => (
            <div className="card" key={b.bundleId}>
              <div className="card-title">
                {b.collectionPoint} — {b.itemType}
              </div>
              <div className="meta">
                Available: <strong>{b.available}</strong> / {b.total}
              </div>
            </div>
          ))}
      </section>

      <section className="section">
        <div className="section-header">
          <h2>My Claims ({volunteerName})</h2>
        </div>
        {loading && <div className="state-box">Loading your claims...</div>}
        {!loading && !error && claims.length === 0 && (
          <div className="state-box">No claims yet for {volunteerName}.</div>
        )}
        {!loading &&
          !error &&
          claims.map((c) => {
            const bundle = bundleById[c.bundleId];
            const req = requestById[c.requestId];
            const isBusy = busyClaimId === c.claimId;
            const isClaimed = c.status === "claimed";
            const isPickedUp = c.status === "picked_up";

            return (
              <div className="card" key={c.claimId}>
                <div className="section-header">
                  <span className="card-title">
                    {bundle ? bundle.collectionPoint : c.bundleId} →{" "}
                    {req ? req.shelterName : c.requestId}
                  </span>
                  <span className={`badge ${c.status}`}>{c.status}</span>
                </div>
                <div className="meta">
                  Qty: <strong>{c.quantity}</strong> · Expires in:{" "}
                  <strong>
                    {isClaimed ? formatCountdown(c.expiresAt, nowMs) : c.status}
                  </strong>
                </div>
                <div className="btn-row">
                  <button
                    type="button"
                    disabled={!isClaimed || isBusy}
                    onClick={() => {
                      setScanClaimId(c.claimId);
                      setRealQtyInput(String(c.quantity));
                    }}
                  >
                    Scan QR at pickup
                  </button>
                  {isPickedUp && (
                    <button
                      type="button"
                      className="secondary"
                      onClick={() =>
                        setShowQrClaimId((prev) => (prev === c.claimId ? "" : c.claimId))
                      }
                    >
                      {showQrClaimId === c.claimId ? "Hide Delivery QR" : "Show Delivery QR"}
                    </button>
                  )}
                  <button
                    type="button"
                    className="danger"
                    disabled={!isClaimed || isBusy}
                    onClick={() => handleReleaseClaim(c.claimId)}
                  >
                    {isBusy ? "..." : "Release"}
                  </button>
                </div>

                {scanClaimId === c.claimId && isClaimed && (
                  <div style={{ marginTop: "10px" }}>
                    <label htmlFor={`real-qty-${c.claimId}`}>Real count picked up</label>
                    <input
                      id={`real-qty-${c.claimId}`}
                      type="number"
                      min="1"
                      step="1"
                      value={realQtyInput}
                      onChange={(e) => setRealQtyInput(e.target.value)}
                      disabled={isBusy}
                    />
                    <QrScanner
                      title="Scan Collection Point QR"
                      disabled={isBusy}
                      onClose={() => setScanClaimId("")}
                      onResult={(raw) => handlePickupScan(c, raw)}
                    />
                  </div>
                )}

                {showQrClaimId === c.claimId && isPickedUp && (
                  <div className="qr-panel">
                    <strong>Show this QR to Shelter at delivery:</strong>
                    <QrCodeCanvas
                      value={JSON.stringify({ claimId: c.claimId, token: c.qrToken })}
                    />
                    <div className="qr-token-text">Manual token: {c.qrToken}</div>
                  </div>
                )}
              </div>
            );
          })}
      </section>
    </div>
  );
}
