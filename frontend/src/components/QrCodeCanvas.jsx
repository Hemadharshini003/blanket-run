import { useEffect, useRef } from "react";
import QRCode from "qrcode";

export default function QrCodeCanvas({ value }) {
  const canvasRef = useRef(null);

  useEffect(() => {
    if (!canvasRef.current || !value) return;
    QRCode.toCanvas(canvasRef.current, value, { width: 170, margin: 1 }).catch(() => {});
  }, [value]);

  return <canvas ref={canvasRef} className="qr-canvas" />;
}
