export function formatCountdown(expiresAtSeconds, nowMs) {
  if (!expiresAtSeconds) return "--:--";
  const remainingSec = Math.max(0, Math.floor(expiresAtSeconds - nowMs / 1000));
  if (remainingSec === 0) return "00:00 (expired)";
  const mins = String(Math.floor(remainingSec / 60)).padStart(2, "0");
  const secs = String(remainingSec % 60).padStart(2, "0");
  return `${mins}:${secs}`;
}
