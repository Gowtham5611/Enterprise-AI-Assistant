"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { AlertTriangle, Camera, Check, Copy, ExternalLink, MessageSquare, Upload } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";

const SHORTENER_HOSTS = new Set([
  "bit.ly",
  "tinyurl.com",
  "t.co",
  "goo.gl",
  "ow.ly",
  "is.gd",
  "buff.ly",
  "rebrand.ly",
  "cutt.ly",
  "shorturl.at",
  "rb.gy",
]);

interface ParsedQrClient {
  raw: string;
  type: string;
  domain: string | null;
  safetyNotes: string[];
  internalPath: string | null;
}

function classifyQrClient(rawText: string): ParsedQrClient {
  const raw = rawText.trim();
  const low = raw.toLowerCase();
  const notes: string[] = [];
  let type = "Text";
  let domain: string | null = null;
  let internalPath: string | null = null;

  if (low.startsWith("http://") || low.startsWith("https://")) {
    type = "URL";
    try {
      const u = new URL(raw);
      domain = u.hostname.toLowerCase();
      if (u.protocol === "http:") notes.push("Uses unencrypted HTTP instead of HTTPS.");
      if (domain.startsWith("xn--") || domain.includes(".xn--")) {
        notes.push("Punycode domain detected; verify spelling carefully.");
      }
      if (/^\d{1,3}(\.\d{1,3}){3}$/.test(domain) || domain.includes(":")) {
        notes.push("Points to a raw IP host instead of a domain name.");
      }
      if (SHORTENER_HOSTS.has(domain)) {
        notes.push(`URL shortener (${domain}) hides final destination.`);
      }
      if (
        typeof window !== "undefined" &&
        u.origin === window.location.origin &&
        (u.pathname.startsWith("/documents") || u.pathname.startsWith("/chat"))
      ) {
        internalPath = `${u.pathname}${u.search}`;
      }
    } catch {
      notes.push("Malformed URL syntax.");
    }
  } else if (raw.startsWith("/documents") || raw.startsWith("/chat")) {
    type = "App Link";
    internalPath = raw;
  } else if (low.startsWith("mailto:")) {
    type = "Email";
  } else if (low.startsWith("tel:")) {
    type = "Phone";
  } else if (raw.toUpperCase().startsWith("WIFI:")) {
    type = "Wi-Fi";
    notes.push("Contains wireless network configuration.");
  } else if (raw.toUpperCase().includes("BEGIN:VCARD")) {
    type = "vCard";
  } else if (low.startsWith("geo:")) {
    type = "Geo Location";
  } else if (low.startsWith("upi://") || low.startsWith("bitcoin:") || low.startsWith("payto://")) {
    type = "Payment URI";
    notes.push("Verify payment recipient independently before approving.");
  }

  return { raw, type, domain, safetyNotes: notes, internalPath };
}

export function QrScannerDialog({
  open,
  onClose,
  onAskAbout,
}: {
  open: boolean;
  onClose: () => void;
  onAskAbout?: (payload: string) => void;
}) {
  const router = useRouter();
  const videoRef = React.useRef<HTMLVideoElement | null>(null);
  const canvasRef = React.useRef<HTMLCanvasElement | null>(null);
  const fileRef = React.useRef<HTMLInputElement | null>(null);
  const streamRef = React.useRef<MediaStream | null>(null);
  const rafRef = React.useRef<number | null>(null);

  const [cameraActive, setCameraActive] = React.useState(false);
  const [cameraError, setCameraError] = React.useState<string | null>(null);
  const [result, setResult] = React.useState<ParsedQrClient | null>(null);
  const [copied, setCopied] = React.useState(false);
  const [confirmOpenLink, setConfirmOpenLink] = React.useState(false);

  const stopCamera = React.useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        track.stop();
      }
      streamRef.current = null;
    }
    setCameraActive(false);
  }, []);

  React.useEffect(() => {
    if (!open) {
      stopCamera();
      setResult(null);
      setCameraError(null);
      setConfirmOpenLink(false);
    }
    return () => stopCamera();
  }, [open, stopCamera]);

  const handleDecoded = React.useCallback(
    (text: string) => {
      stopCamera();
      setResult(classifyQrClient(text));
    },
    [stopCamera]
  );

  const startCamera = async () => {
    setCameraError(null);
    setResult(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError("Camera API unavailable in this browser; upload an image instead.");
      return;
    }
    try {
      const [{ default: jsQR }, stream] = await Promise.all([
        import("jsqr"),
        navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } }),
      ]);
      streamRef.current = stream;
      setCameraActive(true);
      const video = videoRef.current;
      if (!video) return;
      video.srcObject = stream;
      await video.play();

      const scanFrame = () => {
        if (!streamRef.current || !videoRef.current || !canvasRef.current) return;
        const v = videoRef.current;
        if (v.readyState >= 2 && v.videoWidth > 0) {
          const canvas = canvasRef.current;
          canvas.width = v.videoWidth;
          canvas.height = v.videoHeight;
          const ctx = canvas.getContext("2d");
          if (ctx) {
            ctx.drawImage(v, 0, 0, canvas.width, canvas.height);
            const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
            const decoded = jsQR(imgData.data, imgData.width, imgData.height);
            if (decoded?.data) {
              handleDecoded(decoded.data);
              return;
            }
          }
        }
        rafRef.current = requestAnimationFrame(scanFrame);
      };
      rafRef.current = requestAnimationFrame(scanFrame);
    } catch (err) {
      setCameraError(
        err instanceof Error ? err.message : "Could not access camera; upload an image file instead."
      );
      stopCamera();
    }
  };

  const handleFilePick = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setCameraError(null);
    try {
      const [{ default: jsQR }, bmp] = await Promise.all([
        import("jsqr"),
        createImageBitmap(file),
      ]);
      const canvas = document.createElement("canvas");
      canvas.width = bmp.width;
      canvas.height = bmp.height;
      const ctx = canvas.getContext("2d");
      if (!ctx) throw new Error("Canvas context unavailable");
      ctx.drawImage(bmp, 0, 0);
      const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
      const code = jsQR(imgData.data, imgData.width, imgData.height);
      bmp.close();
      if (!code?.data) {
        setCameraError("No readable QR code found in that image.");
        return;
      }
      handleDecoded(code.data);
    } catch {
      setCameraError("Could not decode QR code from the selected image.");
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Scan QR Code"
      description="Decodes entirely inside your browser. Links are never fetched automatically."
    >
      <div className="space-y-4">
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            size="sm"
            variant={cameraActive ? "destructive" : "default"}
            onClick={cameraActive ? stopCamera : startCamera}
          >
            <Camera className="h-4 w-4" aria-hidden="true" />
            {cameraActive ? "Stop Camera" : "Start Camera"}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => fileRef.current?.click()}
          >
            <Upload className="h-4 w-4" aria-hidden="true" />
            Choose Image
          </Button>
          <input
            ref={fileRef}
            type="file"
            accept="image/png,image/jpeg,image/webp,image/gif"
            className="hidden"
            onChange={handleFilePick}
          />
        </div>

        <div className={cameraActive ? "overflow-hidden rounded-xl border border-border bg-black" : "hidden"}>
          <video ref={videoRef} className="max-h-64 w-full object-contain" muted playsInline />
          <canvas ref={canvasRef} className="hidden" />
        </div>

        {cameraError && (
          <p role="alert" className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
            {cameraError}
          </p>
        )}

        {result && (
          <div className="space-y-3 rounded-xl border border-border bg-card p-3.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Badge variant="outline">{result.type}</Badge>
                {result.domain && (
                  <span className="font-mono text-[11px] text-muted-foreground">
                    Domain: {result.domain}
                  </span>
                )}
              </div>
              <span className="text-[11px] text-muted-foreground">Untrusted decoded content</span>
            </div>

            <pre className="max-h-36 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-surface-subtle p-2.5 font-mono text-[11px] text-foreground">
              {result.raw}
            </pre>

            {result.safetyNotes.length > 0 && (
              <div className="flex items-start gap-2 rounded-lg border border-amber-300/70 bg-amber-50/70 p-2.5 text-amber-950 dark:border-amber-800/60 dark:bg-amber-950/30 dark:text-amber-100">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <ul className="list-disc pl-4 space-y-0.5">
                  {result.safetyNotes.map((n) => (
                    <li key={n}>{n}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="flex flex-wrap gap-2 pt-1">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={async () => {
                  await navigator.clipboard.writeText(result.raw);
                  setCopied(true);
                  toast.success("Copied QR payload");
                  setTimeout(() => setCopied(false), 1500);
                }}
              >
                {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                Copy
              </Button>
              {onAskAbout && (
                <Button
                  type="button"
                  size="sm"
                  onClick={() => {
                    onAskAbout(result.raw);
                    onClose();
                  }}
                >
                  <MessageSquare className="h-3.5 w-3.5" />
                  Ask about this
                </Button>
              )}
              {result.internalPath && (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    onClose();
                    router.push(result.internalPath!);
                  }}
                >
                  Open in App
                </Button>
              )}
              {result.type === "URL" && !confirmOpenLink && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setConfirmOpenLink(true)}
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  Open link
                </Button>
              )}
              {result.type === "URL" && confirmOpenLink && (
                <a
                  href={result.raw}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={onClose}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-amber-700"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  Confirm opening {result.domain || "external link"}
                </a>
              )}
            </div>
          </div>
        )}
      </div>
    </Dialog>
  );
}
