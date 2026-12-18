import { useState } from "react";

const SHELTERS = [
  { shelterId: "shelter-a", name: "Shelter A" },
  { shelterId: "shelter-b", name: "Shelter B" },
  { shelterId: "shelter-c", name: "Shelter C" },
];

export default function RoleSelect({ onSelect }) {
  const [volunteer, setVolunteer] = useState("Ravi");
  const [shelterId, setShelterId] = useState("shelter-a");
  const [collectionPoint, setCollectionPoint] = useState("School");

  const selectedShelter = SHELTERS.find((s) => s.shelterId === shelterId) || SHELTERS[0];

  return (
    <div>
      <div className="card">
        <h2 className="card-title">Volunteer</h2>
        <p className="meta">Claim bundles and deliver them to shelters.</p>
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
          <button type="button" onClick={() => onSelect({ type: "volunteer", name: volunteer })}>
            Continue as {volunteer}
          </button>
        </div>
      </div>

      <div className="card">
        <h2 className="card-title">Shelter</h2>
        <p className="meta">Post or update shelter requests, or register a new shelter.</p>
        <label htmlFor="shelter-select">Choose shelter</label>
        <select
          id="shelter-select"
          value={shelterId}
          onChange={(e) => setShelterId(e.target.value)}
        >
          {SHELTERS.map((s) => (
            <option key={s.shelterId} value={s.shelterId}>
              {s.name}
            </option>
          ))}
        </select>
        <div className="btn-row">
          <button
            type="button"
            onClick={() =>
              onSelect({
                type: "shelter",
                shelterId: selectedShelter.shelterId,
                name: selectedShelter.name,
              })
            }
          >
            Continue as {selectedShelter.name}
          </button>
        </div>
      </div>

      <div className="card">
        <h2 className="card-title">Collection Point</h2>
        <p className="meta">Add donated blankets/jackets and view stock.</p>
        <label htmlFor="cp-select">Choose collection point</label>
        <select
          id="cp-select"
          value={collectionPoint}
          onChange={(e) => setCollectionPoint(e.target.value)}
        >
          <option value="School">School</option>
          <option value="Temple Hall">Temple Hall</option>
          <option value="Shop">Shop</option>
        </select>
        <div className="btn-row">
          <button
            type="button"
            onClick={() => onSelect({ type: "collection", name: collectionPoint })}
          >
            Continue as {collectionPoint}
          </button>
        </div>
      </div>

      <div className="card">
        <h2 className="card-title">Organiser</h2>
        <p className="meta">Review and approve pending shelters.</p>
        <div className="btn-row">
          <button type="button" onClick={() => onSelect({ type: "organiser", name: "Organiser" })}>
            Continue as Organiser
          </button>
        </div>
      </div>
    </div>
  );
}
