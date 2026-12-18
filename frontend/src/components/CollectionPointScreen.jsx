import { useEffect, useState } from "react";
import { createBundle, getBundleClaims, getBundles } from "../api";
import QrCodeCanvas from "./QrCodeCanvas";

const DEFAULT_COORDS = {
  School: { lat: "11.0168", lng: "76.9558" },
  "Temple Hall": { lat: "11.0045", lng: "76.9616" },
  Shop: { lat: "11.0242", lng: "76.9701" },
};

export default function CollectionPointScreen({ collectionPoint, onToast }) {
  const coords = DEFAULT_COORDS[collectionPoint] || { lat: "11.0168", lng: "76.9558" };

  const [bundles, setBundles] = useState([]);
  const [claimsByBundle, setClaimsByBundle] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [itemType, setItemType] = useState("blankets");
  const [total, setTotal] = useState("20");
  const [lat, setLat] = useState(coords.lat);
  const [lng, setLng] = useState(coords.lng);
  const [submitting, setSubmitting] = useState(false);

  async function loadBundles() {
    setLoading(true);
    try {
      const data = await getBundles();
      const allBundles = data.bundles || [];
      setBundles(allBundles);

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
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadBundles();
  }, [collectionPoint]);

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
      await loadBundles();
    } catch (err) {
      onToast("error", err.message);
    } finally {
      setSubmitting(false);
    }
  }

  const myBundles = bundles.filter(
    (b) => String(b.collectionPoint).toLowerCase() === collectionPoint.toLowerCase()
  );

  return (
    <div>
      <section className="section">
        <div className="section-header">
          <h2>Add Donated Stock ({collectionPoint})</h2>
        </div>
        <form className="card form-grid" onSubmit={handleAddStock}>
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

          <button type="submit" disabled={submitting}>
            {submitting ? "Adding..." : "Add Stock"}
          </button>
        </form>
      </section>

      <section className="section">
        <div className="section-header">
          <h2>{collectionPoint} Bundles</h2>
          <button type="button" className="secondary" onClick={loadBundles} disabled={loading}>
            Refresh
          </button>
        </div>

        {loading && <div className="state-box">Loading bundles...</div>}
        {!loading && error && <div className="state-box error">{error}</div>}
        {!loading && !error && myBundles.length === 0 && (
          <div className="state-box">No bundles logged yet for {collectionPoint}.</div>
        )}
        {!loading &&
          !error &&
          myBundles.map((b) => {
            const activeClaims = (claimsByBundle[b.bundleId] || []).filter(
              (c) => c.status === "claimed"
            );
            return (
              <div className="card" key={b.bundleId}>
                <div className="card-title">
                  {b.itemType} ({b.bundleId})
                </div>
                <div className="meta">
                  Available: <strong>{b.available}</strong> / {b.total}
                </div>

                {activeClaims.length === 0 ? (
                  <div className="placeholder-slot">
                    No active volunteers picking up from this bundle right now.
                  </div>
                ) : (
                  activeClaims.map((c) => (
                    <div className="qr-panel" key={c.claimId}>
                      <div>
                        <strong>
                          {c.volunteerName} picking up {c.quantity} {b.itemType}
                        </strong>
                      </div>
                      <QrCodeCanvas
                        value={JSON.stringify({ claimId: c.claimId, token: c.qrToken })}
                      />
                      <div className="qr-token-text">Manual token: {c.qrToken}</div>
                    </div>
                  ))
                )}
              </div>
            );
          })}
      </section>
    </div>
  );
}
