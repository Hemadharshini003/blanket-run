import { useEffect, useId, useRef, useState } from "react";
import { Html5Qrcode } from "html5-qrcode";
import { Button } from "./ui";

/**
 * Parse a scanned QR payload (`{claimId, token}`) or a raw manually entered token.
 */
export function parseQrPayload(rawText, expectedClaimId) {
  const trimmed = String(rawText || "").trim();
  if (!trimmed) return { error: "Please enter or scan a QR code." };
  try {
    const parsed = JSON.parse(trimmed);
    if (parsed && typeof parsed === "object" && parsed.token) {
      if (expectedClaimId && parsed.claimId && parsed.claimId !== expectedClaimId) {
        return { error: "This QR code belongs to a different claim." };
      }
      return { token: String(parsed.token).trim() };
    }
  } catch {
    // Plain token entered manually.
  }
  return { token: trimmed };
}

function mapCameraError(err) {
  const name = err?.name || "";
  const msg = String(err?.message || err || "");
  if (name === "NotAllowedError" || name === "PermissionDeniedError" || /permission/i.test(msg)) {
    return "Camera permission denied. Allow camera access or enter the code manually below.";
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError" || /no.*camera|notfound/i.test(msg)) {
    return "No camera found on this device. Enter the code manually below.";
  }
  return "Could not start camera. Enter the code manually below.";
}

export default function QrScanner({ onResult, onClose, title = "Scan QR Code", disabled = false }) {
  const readerDomId = useId().replace(/:/g, "-");
  const videoRef = useRef(null);
  const onResultRef = useRef(onResult);
  onResultRef.current = onResult;

  const [cameraStatus, setCameraStatus] = useState("starting");
  const [cameraMessage, setCameraMessage] = useState("Starting rear camera...");
  const [manualCode, setManualCode] = useState("");

  useEffect(() => {
    let cancelled = false;
    let stream = null;
    let pollTimer = null;
    let html5Scanner = null;

    async function start() {
      if (!window.isSecureContext) {
        setCameraStatus("blocked");
        setCameraMessage(
          "Camera needs HTTPS (e.g. your Amplify https:// URL). Opened over plain HTTP, use manual code entry below."
        );
        return;
      }

      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        setCameraStatus("unavailable");
        setCameraMessage("No camera API available on this browser. Enter the code manually below.");
        return;
      }

      // Try native BarcodeDetector first when supported with qr_code.
      let canUseBarcodeDetector = false;
      if ("BarcodeDetector" in window) {
        try {
          const formats =
            typeof window.BarcodeDetector.getSupportedFormats === "function"
              ? await window.BarcodeDetector.getSupportedFormats()
              : ["qr_code"];
          canUseBarcodeDetector = formats.includes("qr_code");
        } catch {
          canUseBarcodeDetector = false;
        }
      }

      if (canUseBarcodeDetector) {
        try {
          stream = await navigator.mediaDevices.getUserMedia({
            video: { facingMode: { ideal: "environment" } },
          });
          if (cancelled) {
            stream.getTracks().forEach((t) => t.stop());
            return;
          }
          if (videoRef.current) {
            videoRef.current.srcObject = stream;
            await videoRef.current.play();
          }
          const detector = new window.BarcodeDetector({ formats: ["qr_code"] });
          setCameraStatus("native");
          setCameraMessage("");

          pollTimer = window.setInterval(async () => {
            if (cancelled || !videoRef.current || videoRef.current.readyState < 2) return;
            try {
              const codes = await detector.detect(videoRef.current);
              if (codes.length > 0 && codes[0].rawValue) {
                cancelled = true;
                window.clearInterval(pollTimer);
                stream.getTracks().forEach((t) => t.stop());
                onResultRef.current(codes[0].rawValue);
              }
            } catch {
              // Ignore single-frame decode misses.
            }
          }, 250);
          return;
        } catch (err) {
          setCameraStatus("error");
          setCameraMessage(mapCameraError(err));
          return;
        }
      }

      // Fallback to html5-qrcode when native BarcodeDetector is missing.
      try {
        setCameraStatus("html5");
        setCameraMessage("");
        html5Scanner = new Html5Qrcode(readerDomId);
        await html5Scanner.start(
          { facingMode: "environment" },
          { fps: 10, qrbox: { width: 220, height: 220 } },
          (decodedText) => {
            if (cancelled) return;
            cancelled = true;
            html5Scanner
              .stop()
              .then(() => html5Scanner.clear())
              .catch(() => {})
              .finally(() => onResultRef.current(decodedText));
          },
          () => {}
        );
      } catch (err) {
        if (!cancelled) {
          setCameraStatus("error");
          setCameraMessage(mapCameraError(err));
        }
      }
    }

    start();

    return () => {
      cancelled = true;
      if (pollTimer !== null) window.clearInterval(pollTimer);
      if (stream) stream.getTracks().forEach((t) => t.stop());
      if (html5Scanner) {
        html5Scanner
          .stop()
          .then(() => html5Scanner.clear())
          .catch(() => {});
      }
    };
  }, [readerDomId]);

  function handleManualSubmit(e) {
    e.preventDefault();
    if (!manualCode.trim()) return;
    onResult(manualCode.trim());
  }

  return (
    <div className="qr-panel">
      <div className="section-header">
        <strong>📷 {title}</strong>
        <Button variant="secondary" onClick={onClose} disabled={disabled}>
          Cancel
        </Button>
      </div>

      {cameraMessage && <div className="state-box">{cameraMessage}</div>}

      {cameraStatus === "native" && (
        <video ref={videoRef} className="qr-video" playsInline muted />
      )}

      {cameraStatus === "html5" && <div id={readerDomId} className="qr-reader-box" />}

      <form className="inline-edit" style={{ marginTop: "10px" }} onSubmit={handleManualSubmit}>
        <input
          type="text"
          style={{ flex: 1 }}
          placeholder="Enter code manually"
          aria-label="Enter code manually"
          value={manualCode}
          onChange={(e) => setManualCode(e.target.value)}
          disabled={disabled}
        />
        <Button type="submit" disabled={disabled || !manualCode.trim()}>
          Submit Code
        </Button>
      </form>
    </div>
  );
}
