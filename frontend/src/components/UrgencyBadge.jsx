import { StatusPill } from "./ui";

export default function UrgencyBadge({ urgency }) {
  if (!urgency) return null;
  const label = urgency.label || "NORMAL";
  const tempText = urgency.tempAvailable ? `🌡️ ${urgency.tempC} °C` : "🌡️ temp n/a";

  return (
    <div className="urgency-row">
      <StatusPill status={label}>{label}</StatusPill>
      <span>
        Score: <strong className="key-num">{urgency.score}</strong>
      </span>
      <span>· {tempText}</span>
    </div>
  );
}
