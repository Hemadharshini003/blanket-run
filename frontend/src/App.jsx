import { useState } from "react";
import CollectionPointScreen from "./components/CollectionPointScreen";
import OrganiserScreen from "./components/OrganiserScreen";
import RoleSelect from "./components/RoleSelect";
import ShelterScreen from "./components/ShelterScreen";
import VolunteerScreen from "./components/VolunteerScreen";

export default function App() {
  const [role, setRole] = useState(null);
  const [toast, setToast] = useState(null);
  // Stored in React state only so Organiser can simulate a cold night for demos.
  const [demoTemp, setDemoTemp] = useState("");

  function showToast(type, message) {
    setToast({ type, message });
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <h1>Blanket Run</h1>
          <p className="subtitle">
            {role ? `${role.type.toUpperCase()} · ${role.name}` : "Select your role"}
          </p>
        </div>
        {role && (
          <button
            type="button"
            className="secondary"
            onClick={() => {
              setRole(null);
              setToast(null);
            }}
          >
            Switch Role
          </button>
        )}
      </header>

      {toast && (
        <div className={`toast ${toast.type}`} role="alert">
          <span>{toast.message}</span>
          <button
            type="button"
            className="secondary"
            style={{ minHeight: "34px", padding: "4px 10px" }}
            onClick={() => setToast(null)}
          >
            Dismiss
          </button>
        </div>
      )}

      {!role && <RoleSelect onSelect={setRole} />}

      {role?.type === "volunteer" && (
        <VolunteerScreen volunteerName={role.name} demoTemp={demoTemp} onToast={showToast} />
      )}

      {role?.type === "shelter" && (
        <ShelterScreen
          initialShelterId={role.shelterId}
          initialShelterName={role.name}
          demoTemp={demoTemp}
          onToast={showToast}
        />
      )}

      {role?.type === "collection" && (
        <CollectionPointScreen collectionPoint={role.name} onToast={showToast} />
      )}

      {role?.type === "organiser" && (
        <OrganiserScreen
          demoTemp={demoTemp}
          onChangeDemoTemp={setDemoTemp}
          onToast={showToast}
        />
      )}
    </div>
  );
}
