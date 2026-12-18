import { useEffect, useState } from "react";
import { getBundles, getShelters } from "../api";
import { Button, Card } from "./ui";

const FALLBACK_SHELTERS = [
  { shelterId: "shelter-a", name: "Shelter A" },
  { shelterId: "shelter-b", name: "Shelter B" },
  { shelterId: "shelter-c", name: "Shelter C" },
];

const FALLBACK_POINTS = ["School", "Temple Hall", "Shop"];

export default function RoleSelect({ onSelect }) {
  const [donor, setDonor] = useState("Ananya");
  const [volunteer, setVolunteer] = useState("Ravi");
  const [shelters, setShelters] = useState(FALLBACK_SHELTERS);
  const [shelterId, setShelterId] = useState("shelter-a");
  const [collectionPoints, setCollectionPoints] = useState(FALLBACK_POINTS);
  const [collectionPoint, setCollectionPoint] = useState("School");

  // Populate shelters and collection points from live DynamoDB data when reachable.
  useEffect(() => {
    let active = true;
    Promise.all([getShelters(), getBundles()])
      .then(([shRes, bRes]) => {
        if (!active) return;
        const liveShelters = shRes.shelters || [];
        if (liveShelters.length > 0) {
          setShelters(liveShelters);
          setShelterId((prev) =>
            liveShelters.some((s) => s.shelterId === prev) ? prev : liveShelters[0].shelterId
          );
        }
        const livePoints = Array.from(
          new Set((bRes.bundles || []).map((b) => b.collectionPoint).filter(Boolean))
        );
        if (livePoints.length > 0) {
          setCollectionPoints(livePoints);
          setCollectionPoint((prev) => (livePoints.includes(prev) ? prev : livePoints[0]));
        }
      })
      .catch(() => {
        // Keep fallback selectors if offline so the user can still enter a role and see error details.
      });
    return () => {
      active = false;
    };
  }, []);

  const selectedShelter = shelters.find((s) => s.shelterId === shelterId) || shelters[0];

  return (
    <div>
      <div className="hero-banner">
        <h2>❄️ Cold Night Dispatch</h2>
        <p>
          Serve the neediest shelter first — every donated blanket and jacket is atomically reserved
          so no item is ever promised twice.
        </p>
      </div>

      <div className="grid-2">
        <Card
          title="Donor"
          subtitle="Pledge blankets or jackets and drop them off at a nearby collection point."
          pill={
            <span className="icon-chip" aria-hidden="true">
              🎁
            </span>
          }
        >
          <label htmlFor="donor-select">Choose donor</label>
          <select id="donor-select" value={donor} onChange={(e) => setDonor(e.target.value)}>
            <option value="Ananya">Ananya</option>
            <option value="Karthik">Karthik</option>
          </select>
          <div className="btn-row">
            <Button onClick={() => onSelect({ type: "donor", name: donor })}>
              Continue as {donor}
            </Button>
          </div>
        </Card>

        <Card
          title="Volunteer"
          subtitle="Pick up donated stock and deliver to the neediest shelters first."
          pill={
            <span className="icon-chip" aria-hidden="true">
              🚚
            </span>
          }
        >
          <label htmlFor="vol-select">Choose volunteer</label>
          <select
            id="vol-select"
            value={volunteer}
            onChange={(e) => setVolunteer(e.target.value)}
          >
            <option value="Ravi">Ravi</option>
            <option value="Priya">Priya</option>
          </select>
          <div className="btn-row">
            <Button onClick={() => onSelect({ type: "volunteer", name: volunteer })}>
              Continue as {volunteer}
            </Button>
          </div>
        </Card>

        <Card
          title="Shelter"
          subtitle="Post requests, track incoming deliveries, and confirm receipts."
          pill={
            <span className="icon-chip" aria-hidden="true">
              🏠
            </span>
          }
        >
          <label htmlFor="shelter-select">Choose shelter</label>
          <select
            id="shelter-select"
            value={shelterId}
            onChange={(e) => setShelterId(e.target.value)}
          >
            {shelters.map((s) => (
              <option key={s.shelterId} value={s.shelterId}>
                {s.name}
              </option>
            ))}
          </select>
          <div className="btn-row">
            <Button
              onClick={() =>
                onSelect({
                  type: "shelter",
                  shelterId: selectedShelter.shelterId,
                  name: selectedShelter.name,
                })
              }
            >
              Continue as {selectedShelter.name}
            </Button>
          </div>
        </Card>

        <Card
          title="Collection Point"
          subtitle="Log donated blankets or jackets and display pickup QR codes."
          pill={
            <span className="icon-chip" aria-hidden="true">
              🧣
            </span>
          }
        >
          <label htmlFor="cp-select">Choose collection point</label>
          <select
            id="cp-select"
            value={collectionPoint}
            onChange={(e) => setCollectionPoint(e.target.value)}
          >
            {collectionPoints.map((cp) => (
              <option key={cp} value={cp}>
                {cp}
              </option>
            ))}
          </select>
          <div className="btn-row">
            <Button onClick={() => onSelect({ type: "collection", name: collectionPoint })}>
              Continue as {collectionPoint}
            </Button>
          </div>
        </Card>

        <Card
          title="Organiser"
          subtitle="Approve shelters and toggle the cold-night demo temperature."
          pill={
            <span className="icon-chip" aria-hidden="true">
              🛡️
            </span>
          }
        >
          <p className="meta">Verify new shelter registrations before they appear to volunteers.</p>
          <div className="btn-row">
            <Button onClick={() => onSelect({ type: "organiser", name: "Organiser" })}>
              Continue as Organiser
            </Button>
          </div>
        </Card>
      </div>
    </div>
  );
}
