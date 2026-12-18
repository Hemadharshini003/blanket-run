import { useEffect, useRef } from "react";

export function formatCountdown(expiresAtSeconds, nowMs) {
  if (!expiresAtSeconds) return "--:--";
  const remainingSec = Math.max(0, Math.floor(expiresAtSeconds - nowMs / 1000));
  if (remainingSec === 0) return "00:00 (expired)";
  const mins = String(Math.floor(remainingSec / 60)).padStart(2, "0");
  const secs = String(remainingSec % 60).padStart(2, "0");
  return `${mins}:${secs}`;
}

export function formatUpdatedLabel(updatedAtMs) {
  if (!updatedAtMs) return "";
  return `Updated ${new Date(updatedAtMs).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  })}`;
}

/**
 * Run `loader({ silent })` immediately, then poll every `intervalMs` while tab is visible.
 */
export function useVisibilityPoll(loader, deps, intervalMs = 10000) {
  const loaderRef = useRef(loader);
  loaderRef.current = loader;

  useEffect(() => {
    loaderRef.current({ silent: false });
    let timerId = null;

    const startPolling = () => {
      if (timerId !== null) return;
      timerId = window.setInterval(() => {
        if (!document.hidden) {
          loaderRef.current({ silent: true });
        }
      }, intervalMs);
    };

    const handleVisibility = () => {
      if (document.hidden) {
        if (timerId !== null) {
          window.clearInterval(timerId);
          timerId = null;
        }
      } else {
        loaderRef.current({ silent: true });
        startPolling();
      }
    };

    if (!document.hidden) startPolling();
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      if (timerId !== null) window.clearInterval(timerId);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, deps);
}
