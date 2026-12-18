import { useState } from "react";
import {
  confirmDonation,
  createBundle,
  getBundleClaims,
  getBundles,
  getDonations,
} from "../api";
import QrCodeCanvas from "./QrCodeCanvas";
import { formatUpdatedLabel, useVisibilityPoll } from "../utils";
import { Button, Card, EmptyState, ProgressBar, SkeletonList, StatusPill } from "./ui";

const DEFAULT_COORDS = {
  School: { lat: "11.0168", lng: "76.9558" },
  "Temple Hall": { lat: "11.0045", lng: "76.9616" },
  Shop: { lat: "11.0242", lng: "76.9701" },
};

export default function CollectionPointScreen({ collectionPoint, onToast }) {
  const coords = DEFAULT_COORDS[collectionPoint] || { lat: "11.0168", lng: "76.9558" };

  const [bundles, setBundles] = useState([]);
  const [claimsByBundle, setClaimsByBundle] = useState({});
  const [pledges, setPledges] = useState([]);
  const [receivedInputs, setReceivedInputs] = useState({});
  const [dirtyReceived, setDirtyReceived] = useState({});
  const [confirmingId, setConfirmingId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [updatedAt, setUpdatedAt] = useState(0);

  const [itemType, setItemType] = useState("blankets");
  const [total, setTotal] = useState("20");
  const [lat, setLat] = useState(coords.lat);
  const [lng, setLng] = useState(coords.lng);
  const [submitting, setSubmitting] = useState(false);

  async function loadBundles({ silent = false } = {}) {
    if (!silent) setLoading(true);
    try {
      const [data, donData] = await Promise.all([
        getBundles(),
        getDonations({ collectionPoint }),
      ]);
      const allBundles = data.bundles || [];
      setBundles(allBundles);

      const allPledges = donData.donations || [];
      setPledges(allPledges);
      setReceivedInputs((prev) => {
        const nextRec = {};
        for (const d of allPledges) {
          nextRec[d.donationId] = dirtyReceived[d.donationId]
            ? prev[d.donationId]
            : String(d.quantity);
        }
        return nextRec;
      });

      const mine = allBundles.filter(
        (b) => String(b.collectionPoint).toLowerCase() === collectionPoint.toLowerCase()
      );
      const claimEntries = await Promise.all(
        mine.map(async (b) => {
          const res = await getBundleClaims(b.bundleId);
          return [b.bundleId, res.claims || []];
        })
      );
      setClaimsByBundle(Object.fromEntries(claimEntries));
      setUpdatedAt(Date.now());
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleConfirmPledge(donation) {
    const qtyNum = Number(receivedInputs[donation.donationId]);
    if (!Number.isInteger(qtyNum) || qtyNum <= 0) {
      onToast("error", "Received count must be a positive whole number.");
      return;
    }
    setConfirmingId(donation.donationId);
    try {
      await confirmDonation(donation.donationId, qtyNum);
      setDirtyReceived((prev) => ({ ...prev, [donation.donationId]: false }));
      onToast("success", `Confirmed ${qtyNum} ${donation.item} added to stock.`);
      await loadBundles({ silent: true });
    } catch (err) {
      onToast("error", err.message);
    } finally {
      setConfirmingId("");
    }
  }

  useVisibilityPoll(loadBundles, [collectionPoint]);

  async function handleAddStock(e) {
    e.preventDefault();
    setSubmitting(true);
    try {
      await createBundle({
        collectionPoint,
        itemType,
        total: Number(total),
        lat: Number(lat),
        lng: Number(lng),
      });
      onToast("success", `Added ${total} ${itemType} at ${collectionPoint}.`);
      await loadBundles({ silent: true });
    } catch (err) {
      onToast("error", err.message);
    } finally {
      setSubmitting(false);
    }
  }

  const myBundles = bundles.filter(
    (b) => String(b.collectionPoint).toLowerCase() === collectionPoint.toLowerCase()
  );
  const incomingPledges = pledges.filter((d) => d.status === "PLEDGED");

  return (
    <div className="grid-2">
      <div>
        <section className="section">
          <div className="section-header">
            <h2>🎁 Incoming Pledges</h2>
          </div>
          {loading && <SkeletonList count={1} />}
          {!loading && error && <div className="state-box error">{error}</div>}
          {!loading && !error && incomingPledges.length === 0 && (
            <EmptyState
              icon="🎁"
              title="No pending donor pledges"
              description="Donor pledges for this point will appear here for confirmation."
            />
          )}
          {!loading &&
            !error &&
            incomingPledges.map((d) => (
              <Card
                key={d.donationId}
                title={`${d.donorId} pledged ${d.quantity} ${d.item}`}
                subtitle="Stock increases only after you enter the received count and tap Received."
                pill={<StatusPill status={d.status}>{d.status}</StatusPill>}
              >
                <div className="inline-edit">
                  <input
                    type="number"
                    min="1"
                    step="1"
                    aria-label="Received donation count"
                    value={receivedInputs[d.donationId] ?? ""}
                    onChange={(e) => {
                      setDirtyReceived((prev) => ({ ...prev, [d.donationId]: true }));
                      setReceivedInputs((prev) => ({
                        ...prev,
                        [d.donationId]: e.target.value,
                      }));
                    }}
                    disabled={confirmingId === d.donationId}
                  />
                  <Button
                    disabled={confirmingId === d.donationId}
                    onClick={() => handleConfirmPledge(d)}
                  >
                    {confirmingId === d.donationId ? "Confirming..." : "Received"}
                  </Button>
                </div>
              </Card>
            ))}
        </section>

        <section className="section">
          <div className="section-header">
            <h2>🧣 Add Donated Stock ({collectionPoint})</h2>
          </div>
          <Card>
            <form className="form-grid" onSubmit={handleAddStock}>
              <div className="row-2">
                <div>
                  <label htmlFor="cp-item">Item type</label>
                  <select
                    id="cp-item"
                    value={itemType}
                    onChange={(e) => setItemType(e.target.value)}
                  >
                    <option value="blankets">blankets</option>
                    <option value="jackets">jackets</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="cp-total">Total quantity</label>
                  <input
                    id="cp-total"
                    type="number"
                    min="1"
                    step="1"
                    value={total}
                    onChange={(e) => setTotal(e.target.value)}
                  />
                </div>
              </div>

              <div className="row-2">
                <div>
                  <label htmlFor="cp-lat">Latitude</label>
                  <input
                    id="cp-lat"
                    type="number"
                    step="any"
                    value={lat}
                    onChange={(e) => setLat(e.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor="cp-lng">Longitude</label>
                  <input
                    id="cp-lng"
                    type="number"
                    step="any"
                    value={lng}
                    onChange={(e) => setLng(e.target.value)}
                  />
                </div>
              </div>

              <Button type="submit" disabled={submitting}>
                {submitting ? "Adding..." : "Add Stock"}
              </Button>
            </form>
          </Card>
        </section>
      </div>

      <section className="section">
        <div className="section-header">
          <div>
            <h2>{collectionPoint} Bundles</h2>
            {updatedAt > 0 && <span className="meta">{formatUpdatedLabel(updatedAt)}</span>}
          </div>
          <Button variant="secondary" onClick={() => loadBundles()} disabled={loading}>
            Refresh
          </Button>
        </div>

        {loading && <SkeletonList count={2} />}
        {!loading && error && <div className="state-box error">{error}</div>}
        {!loading && !error && myBundles.length === 0 && (
          <EmptyState
            icon="🧣"
            title={`No bundles yet at ${collectionPoint}`}
            description="Add donated blankets or jackets on the left to make them claimable."
          />
        )}
        {!loading &&
          !error &&
          myBundles.map((b) => {
            const activeClaims = (claimsByBundle[b.bundleId] || []).filter(
              (c) => c.status === "claimed"
            );
            return (
              <Card
                key={b.bundleId}
                title={`${b.itemType === "jackets" ? "🧥" : "🛏️"} ${b.itemType}`}
                subtitle={`Bundle ID: ${b.bundleId}`}
                pill={
                  <StatusPill status={Number(b.available) > 0 ? "OPEN" : "CLAIMED"}>
                    {Number(b.available) > 0 ? "IN STOCK" : "EMPTY"}
                  </StatusPill>
                }
              >
                <ProgressBar
                  value={b.available}
                  max={b.total}
                  label="Available stock"
                  variant="green"
                />

                {activeClaims.length === 0 ? (
                  <p className="meta" style={{ marginTop: "10px" }}>
                    No volunteers waiting for pickup on this bundle.
                  </p>
                ) : (
                  activeClaims.map((c) => (
                    <div className="qr-panel" key={c.claimId}>
                      <div>
                        <strong>
                          🚚 {c.volunteerName} picking up {c.quantity} {b.itemType}
                        </strong>
                      </div>
                      <QrCodeCanvas
                        value={JSON.stringify({ claimId: c.claimId, token: c.qrToken })}
                      />
                      <div className="qr-token-text">Manual token: {c.qrToken}</div>
                    </div>
                  ))
                )}
              </Card>
            );
          })}
      </section>
    </div>
  );
}
