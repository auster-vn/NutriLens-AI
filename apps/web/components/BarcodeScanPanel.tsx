"use client";

import { useEffect, useRef, useState } from "react";

import { Search, Video, VideoOff, ScanBarcode, History, ImageUp } from "lucide-react";
import Link from "next/link";
import { ApiError, apiFetch, toUserMessage, type ProductWithScore } from "@/lib/api";
import { ProductLabelRecovery } from "./ProductLabelRecovery";
import { ProductSummary } from "./ProductSummary";
import { ScanHistoryPanel } from "./ScanHistoryPanel";

export function BarcodeScanPanel() {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const controlsRef = useRef<{ stop: () => void } | null>(null);
  const imageInputRef = useRef<HTMLInputElement | null>(null);
  const [barcode, setBarcode] = useState("");
  const [barcodeFormat, setBarcodeFormat] = useState<string | null>(null);
  const [result, setResult] = useState<ProductWithScore | null>(null);
  const [loading, setLoading] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [decodingImage, setDecodingImage] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [historyVersion, setHistoryVersion] = useState(0);
  const [missingBarcode, setMissingBarcode] = useState<string | null>(null);
  const lookupId = useRef(0);

  const cameraRequest = useRef(0);
  useEffect(
    () => () => {
      cameraRequest.current++;
      controlsRef.current?.stop();
    },
    [],
  );

  useEffect(() => {
    const pending = sessionStorage.getItem("nutrilens.labelBarcode");
    if (pending && sessionStorage.getItem("nutrilens.labelJob." + pending)) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setBarcode(pending);
      setMissingBarcode(pending);
    }
  }, []);

  async function lookup(code = barcode, format = barcodeFormat) {
    const id = ++lookupId.current;
    setLoading(true);
    setError(null);
    setResult(null);
    setMissingBarcode(null);
    try {
      const data = await apiFetch<ProductWithScore>("/api/products/scan", {
        method: "POST",
        body: JSON.stringify({ barcode: code, barcode_format: format }),
      });
      if (id !== lookupId.current) return;
      setResult(data);
      setHistoryVersion((v) => v + 1);
    } catch (err) {
      if (id !== lookupId.current) return;
      if (err instanceof ApiError && err.status === 404) setMissingBarcode(code);
      setError(toUserMessage(err, "Không thể tra cứu mã vạch. Vui lòng thử lại."));
    } finally {
      if (id === lookupId.current) setLoading(false);
    }
  }

  async function startCamera() {
    setError(null);
    const request = ++cameraRequest.current;
    setScanning(true);
    try {
      const [{ BrowserMultiFormatReader }, { BarcodeFormat }] = await Promise.all([
        import("@zxing/browser"),
        import("@zxing/library"),
      ]);
      const reader = new BrowserMultiFormatReader();
      if (request !== cameraRequest.current || !videoRef.current) return;
      const controls = await reader.decodeFromConstraints(
        {
          audio: false,
          video: {
            facingMode: { ideal: "environment" },
            width: { ideal: 1280 },
            height: { ideal: 720 },
          },
        },
        videoRef.current!,
        (scanResult, _error, active) => {
          if (scanResult && request === cameraRequest.current) {
            const code = scanResult.getText();
            const format = BarcodeFormat[scanResult.getBarcodeFormat()];
            setBarcode(code);
            setBarcodeFormat(format);
            cameraRequest.current++;
            active.stop();
            setScanning(false);
            void lookup(code, format);
          }
        },
      );
      if (request !== cameraRequest.current) controls.stop();
      else controlsRef.current = controls;
    } catch {
      if (request !== cameraRequest.current) return;
      setScanning(false);
      setError("Chưa mở được camera. Hãy kiểm tra quyền truy cập, chọn ảnh hoặc nhập mã vạch.");
    }
  }

  async function scanImage(file: File | undefined) {
    if (!file) return;
    setError(null);
    setDecodingImage(true);
    try {
      const bitmap = await createImageBitmap(file);
      const maxSide = 1600;
      const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      const context = canvas.getContext("2d", { willReadFrequently: true });
      try {
        if (!context) throw new Error("Canvas 2D is unavailable");
        context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      } finally {
        bitmap.close();
      }

      const [{ BrowserMultiFormatReader }, { BarcodeFormat }] = await Promise.all([
        import("@zxing/browser"),
        import("@zxing/library"),
      ]);
      const decoded = new BrowserMultiFormatReader().decodeFromCanvas(canvas);
      const code = decoded.getText();
      const format = BarcodeFormat[decoded.getBarcodeFormat()];
      setBarcode(code);
      setBarcodeFormat(format);
      await lookup(code, format);
    } catch (err) {
      setError(toUserMessage(err, "Không tìm thấy mã vạch rõ nét trong ảnh. Hãy chụp gần hơn và đủ sáng."));
    } finally {
      setDecodingImage(false);
      if (imageInputRef.current) imageInputRef.current.value = "";
    }
  }

  function stopCamera() {
    cameraRequest.current++;
    controlsRef.current?.stop();
    setScanning(false);
  }

  return (
    <div className="page scan-page">
      <header>
        <h1>Quét hoặc nhập mã vạch</h1>
        <p className="muted">Xem thành phần, khẩu phần và các số liệu trên nhãn sản phẩm.</p>
      </header>
      <div className="scan-methods">
        <section className="optical-scan">
          <ScanBarcode size={54} strokeWidth={1.4} aria-hidden />
          <h2>Camera hoặc ảnh</h2>
          <p>Đưa mã vạch vào khung hình hoặc chọn ảnh rõ nét của mã.</p>
          <div className="camera-feed" hidden={!scanning}>
            <video ref={videoRef} muted playsInline aria-label="Hình ảnh từ camera" />
          </div>
          <div className="scan-actions">
            <button
              className="button secondary"
              type="button"
              onClick={scanning ? stopCamera : startCamera}
              disabled={decodingImage || loading}
            >
              {scanning ? <VideoOff size={16} /> : <Video size={16} />}
              {scanning ? "Dừng camera" : "Bật camera"}
            </button>

            <input
              ref={imageInputRef}
              type="file"
              accept="image/*"
              aria-label="Chọn ảnh mã vạch"
              hidden
              onChange={(event) => void scanImage(event.target.files?.[0])}
            />
            <button
              className="button secondary"
              type="button"
              onClick={() => imageInputRef.current?.click()}
              disabled={scanning || decodingImage || loading}
            >
              <ImageUp size={16} />
              {decodingImage ? "Đang đọc ảnh…" : "Đọc từ ảnh"}
            </button>
          </div>
        </section>
        <form
          className="manual-scan"
          onSubmit={(event) => {
            event.preventDefault();
            if (scanning) stopCamera();
            if (barcode.trim() && !decodingImage && !loading) void lookup(barcode.trim(), barcodeFormat);
          }}
        >
          <h2>Nhập mã trên bao bì</h2>
          <p>Nhập dãy số in dưới mã vạch hoặc dán liên kết GS1 của sản phẩm.</p>
          <label className="field">
            <span>Mã vạch</span>
            <input
              disabled={decodingImage}
              value={barcode}
              onChange={(e) => {
                lookupId.current++;
                setBarcode(e.target.value);
                setBarcodeFormat(null);
                setMissingBarcode(null);
                setResult(null);
                setError(null);
                setLoading(false);
              }}
              inputMode="text"
              placeholder="Ví dụ 737628064502"
            />
          </label>

          <button className="button" type="submit" disabled={!barcode.trim() || loading || decodingImage}>
            <Search size={16} />
            {loading ? "Đang tìm…" : "Tra cứu"}
          </button>
        </form>
      </div>
      {barcodeFormat && <span className="scan-format">Đã nhận diện: {barcodeFormat.replaceAll("_", "-")}</span>}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {missingBarcode ? (
        <ProductLabelRecovery
          key={missingBarcode}
          barcode={missingBarcode}
          onConfirmed={() => void lookup(missingBarcode, barcodeFormat)}
        />
      ) : null}

      {/* Result */}
      {result ? (
        <>
          <section
            className="card toolbar"
            style={{
              justifyContent: "space-between",
              background: "var(--accent-soft)",
              borderColor: "var(--line-solid)",
            }}
          >
            <div>
              <p className="eyebrow" style={{ marginBottom: 2 }}>
                Quét hoàn tất
              </p>
              <p style={{ margin: 0, fontSize: 13.5, fontWeight: 500, color: "var(--ink-2)" }}>
                Xem khẩu phần, so sánh hoặc hỏi về sản phẩm.
              </p>
            </div>
            <Link
              className="button"
              href={`/product/${result.product.barcode}${result.product.version_id ? "?version=" + result.product.version_id : ""}`}
            >
              Xem chi tiết
            </Link>
          </section>
          <ProductSummary data={result} />
        </>
      ) : null}

      <section className="scan-history">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <History size={16} style={{ color: "var(--accent)" }} />
          <h2 style={{ margin: 0 }}>Lịch sử quét</h2>
        </div>
        <ScanHistoryPanel refreshKey={historyVersion} />
      </section>
    </div>
  );
}
