import { useState } from "react";
import CollectionPointScreen from "./components/CollectionPointScreen";
import DonorScreen from "./components/DonorScreen";
import OrganiserScreen from "./components/OrganiserScreen";
import RoleSelect from "./components/RoleSelect";
import ShelterScreen from "./components/ShelterScreen";
import Snowfall from "./components/Snowfall";
import VolunteerScreen from "./components/VolunteerScreen";
import { Button, Toast } from "./components/ui";

export default function App() {
  const [role, setRole] = useState(null);
  const [toast, setToast] = useState(null);
  const [theme, setTheme] = useState("light");
  // Stored in React state only so Organiser can simulate a cold night for demos.
  const [demoTemp, setDemoTemp] = useState("");

  function showToast(type, message) {
    setToast({ type, message });
  }

  return (
    <div className="app-root" data-theme={theme}>
      <Snowfall />

      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <span className="brand-mark" aria-hidden="true">
              ❄️
            </span>
            <div>
              <h1>Blanket Run</h1>
              <p className="subtitle">
                {role ? `${role.type.toUpperCase()} · ${role.name}` : "Select your role to begin"}
              </p>
            </div>
          </div>

          <div className="topbar-actions">
            <Button
              variant="topbar"
              aria-label={`Switch to ${theme === "light" ? "dark" : "light"} theme`}
              onClick={() => setTheme((prev) => (prev === "light" ? "dark" : "light"))}
            >
              {theme === "light" ? "🌙 Night" : "☀️ Ice"}
            </Button>
            {role && (
              <Button
                variant="topbar"
                onClick={() => {
                  setRole(null);
                  setToast(null);
                }}
              >
                Switch Role
              </Button>
            )}
          </div>
        </div>
      </header>

      <main className="app-shell">
        <Toast toast={toast} onDismiss={() => setToast(null)} />

        {!role && <RoleSelect onSelect={setRole} />}

        {role?.type === "donor" && (
          <DonorScreen donorName={role.name} onToast={showToast} />
        )}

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
      </main>
    </div>
  );
}
