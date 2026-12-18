import { useEffect, useState } from "react";
import { cancelDonation, getDonations, getNearbyPoints, pledgeDonation } from "../api";
import { formatUpdatedLabel, useVisibilityPoll } from "../utils";
import { Button, Card, EmptyState, SkeletonList, StatusPill } from "./ui";

const DEFAULT_COORDS = { lat: "11.0168", lng: "76.9558" };

export default function DonorScreen({ donorName, onToast }) {
  const [item, setItem] = useState("blankets");
  const [quantity, setQuantity] = useState("5");
  const [lat, setLat] = useState(DEFAULT_COORDS.lat);
  const [lng, setLng] = useState(DEFAULT_COORDS.lng);
  const [usingDefaultLoc, setUsingDefaultLoc] = useState(false);

  const [points, setPoints] = useState([]);
  const [donations, setDonations] = useState([]);
  const [loadingPoints, setLoadingPoints] = useState(true);
  const [loadingDonations, setLoadingDonations] = useState(true);
  const [pointsError, setPointsError] = useState("");
  const [donationsError, setDonationsError] = useState("");
  const [pledgingPointId, setPledgingPointId] = useState("");
  const [cancellingId, setCancellingId] = useState("");
  const [updatedAt, setUpdatedAt] = useState(0);

  useEffect(() => {
    if (!navigator.geolocation) {
      setUsingDefaultLoc(true);
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLat(pos.coords.latitude.toFixed(4));
        setLng(pos.coords.longitude.toFixed(4));
        setUsingDefaultLoc(false);
      },
      () => {
        setLat(DEFAULT_COORDS.lat);
        setLng(DEFAULT_COORDS.lng);
        setUsingDefaultLoc(true);
      },
      { timeout: 5000, maximumAge: 60000 }
    );
  }, []);

  async function loadAllDonorData({ silent = false } = {}) {
    if (!silent) {
      setLoadingPoints(true);
      setLoadingDonations(true);
    }
    const [ptsRes, donRes] = await Promise.allSettled([
      getNearbyPoints(lat, lng),
      getDonations({ donorId: donorName }),
    ]);
    if (ptsRes.status === "fulfilled") {
      setPoints(ptsRes.value.points || []);
      setPointsError("");
    } else {
      setPointsError(ptsRes.reason?.message || "Failed to load nearby points");
    }
    if (donRes.status === "fulfilled") {
      setDonations(donRes.value.donations || []);
      setDonationsError("");
    } else {
      setDonationsError(donRes.reason?.message || "Failed to load donations");
    }
    setUpdatedAt(Date.now());
    setLoadingPoints(false);
    setLoadingDonations(false);
  }

  useVisibilityPoll(loadAllDonorData, [donorName, lat, lng]);

  async function handlePledge(point) {
    const qtyNum = Number(quantity);
    if (!Number.isInteger(qtyNum) || qtyNum <= 0) {
      onToast("error", "Quantity must be a positive whole number.");
      return;
    }

    setPledgingPointId(point.pointId);
    try {
      await pledgeDonation({
        donorId: donorName,
        item,
        quantity: qtyNum,
        pointId: point.pointId,
      });
      onToast(
        "success",
        `Pledged ${qtyNum} ${item} to ${point.collectionPoint}. Drop them off anytime!`
      );
      await loadAllDonorData({ silent: true });
    } catch (err) {
      onToast("error", err.message);
    } finally {
      setPledgingPointId("");
    }
  }

  async function handleCancel(donationId) {
    setCancellingId(donationId);
    try {
      await cancelDonation(donationId);
      onToast("success", "Pledge cancelled.");
      await loadAllDonorData({ silent: true });
    } catch (err) {
      onToast("error", err.message);
    } finally {
      setCancellingId("");
    }
  }

  function handleFindPoints(e) {
    e.preventDefault();
    loadAllDonorData();
  }

  return (
    <div className="grid-2">
      <div>
        <section className="section">
          <div className="section-header">
            <h2>🎁 Step 1: What do you have?</h2>
            {usingDefaultLoc && <StatusPill status="open">Default location</StatusPill>}
          </div>
          <Card>
            <form className="form-grid" onSubmit={handleFindPoints}>
              <div className="row-2">
                <div>
                  <label htmlFor="don-item">Item type</label>
                  <select id="don-item" value={item} onChange={(e) => setItem(e.target.value)}>
                    <option value="blankets">blankets</option>
                    <option value="jackets">jackets</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="don-qty">Quantity</label>
                  <input
                    id="don-qty"
                    type="number"
                    min="1"
                    step="1"
                    value={quantity}
                    onChange={(e) => setQuantity(e.target.value)}
                  />
                </div>
              </div>

              <div className="row-2">
                <div>
                  <label htmlFor="don-lat">Your latitude</label>
                  <input
                    id="don-lat"
                    type="number"
                    step="any"
                    value={lat}
                    onChange={(e) => setLat(e.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor="don-lng">Your longitude</label>
                  <input
                    id="don-lng"
                    type="number"
                    step="any"
                    value={lng}
                    onChange={(e) => setLng(e.target.value)}
                  />
                </div>
              </div>

              <Button type="submit" variant="secondary" disabled={loadingPoints}>
                {loadingPoints ? "Finding points..." : "Update Nearby Points"}
              </Button>
            </form>
          </Card>
        </section>

        <section className="section">
          <div className="section-header">
            <h2>📍 Step 2: Pick a nearby point</h2>
          </div>
          {loadingPoints && <SkeletonList count={2} />}
          {!loadingPoints && pointsError && <div className="state-box error">{pointsError}</div>}
          {!loadingPoints && !pointsError && points.length === 0 && (
            <EmptyState
              icon="📍"
              title="No collection points found"
              description="Try refreshing or checking your coordinates."
            />
          )}
          {!loadingPoints &&
            !pointsError &&
            points.map((pt) => (
              <Card
                key={pt.pointId}
                title={`🧣 ${pt.collectionPoint}`}
                subtitle={`📍 ${pt.distanceKm} km away · Currently ${pt.totalAvailable} items in stock`}
                pill={<StatusPill status="open">{pt.distanceKm} km</StatusPill>}
              >
                <div className="btn-row">
                  <Button
                    disabled={Boolean(pledgingPointId)}
                    onClick={() => handlePledge(pt)}
                  >
                    {pledgingPointId === pt.pointId
                      ? "Pledging..."
                      : `Pledge ${quantity || 0} ${item} here`}
                  </Button>
                </div>
              </Card>
            ))}
        </section>
      </div>

      <div>
        <section className="section">
          <div className="section-header">
            <div>
              <h2>💛 My Donations ({donorName})</h2>
              {updatedAt > 0 && <span className="meta">{formatUpdatedLabel(updatedAt)}</span>}
            </div>
            <Button
              variant="secondary"
              onClick={() => loadAllDonorData()}
              disabled={loadingDonations}
            >
              Refresh
            </Button>
          </div>
          {loadingDonations && <SkeletonList count={2} />}
          {!loadingDonations && donationsError && (
            <div className="state-box error">{donationsError}</div>
          )}
          {!loadingDonations && !donationsError && donations.length === 0 && (
            <EmptyState
              icon="🎁"
              title="No pledges yet"
              description="Choose a collection point on the left to pledge blankets or jackets."
            />
          )}
          {!loadingDonations &&
            !donationsError &&
            donations.map((d) => (
              <Card
                key={d.donationId}
                title={`${d.item === "jackets" ? "🧥" : "🛏️"} ${d.quantity} ${d.item} → ${
                  d.collectionPoint || d.pointId
                }`}
                subtitle={
                  d.status === "RECEIVED" && d.receivedQuantity !== undefined
                    ? `Confirmed received: ${d.receivedQuantity} ${d.item}`
                    : d.status === "PLEDGED"
                    ? "Drop off at the collection point so staff can confirm receipt."
                    : "Pledge cancelled"
                }
                pill={<StatusPill status={d.status}>{d.status}</StatusPill>}
              >
                {d.status === "PLEDGED" && (
                  <div className="btn-row">
                    <Button
                      variant="danger"
                      disabled={cancellingId === d.donationId}
                      onClick={() => handleCancel(d.donationId)}
                    >
                      {cancellingId === d.donationId ? "Cancelling..." : "Cancel Pledge"}
                    </Button>
                  </div>
                )}
              </Card>
            ))}
        </section>
      </div>
    </div>
  );
}
