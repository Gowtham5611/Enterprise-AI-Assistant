"use client";

import * as React from "react";
import { Check, Copy, Download, QrCode } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";

export function QrShareDialog({
  open,
  onClose,
  title,
  deepLinkPath,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  deepLinkPath: string;
}) {
  const [pngUrl, setPngUrl] = React.useState<string | null>(null);
  const [svgMarkup, setSvgMarkup] = React.useState<string>("");
  const [copied, setCopied] = React.useState(false);

  const fullUrl = React.useMemo(() => {
    if (typeof window === "undefined") return deepLinkPath;
    if (deepLinkPath.startsWith("http")) return deepLinkPath;
    return `${window.location.origin}${deepLinkPath}`;
  }, [deepLinkPath]);

  React.useEffect(() => {
    if (!open) return;
    let active = true;
    import("qrcode")
      .then(async (QRCode) => {
        const [dataUrl, svg] = await Promise.all([
          QRCode.toDataURL(fullUrl, { width: 280, margin: 2 }),
          QRCode.toString(fullUrl, { type: "svg", margin: 2 }),
        ]);
        if (active) {
          setPngUrl(dataUrl);
          setSvgMarkup(svg);
        }
      })
      .catch(() => {
        // ignore qr generation errors
      });
    return () => {
      active = false;
    };
  }, [open, fullUrl]);

  const downloadFile = (content: BlobPart | string, filename: string, isDataUrl: boolean) => {
    const a = document.createElement("a");
    if (isDataUrl) {
      a.href = String(content);
    } else {
      const blob = new Blob([content], { type: "image/svg+xml" });
      a.href = URL.createObjectURL(blob);
    }
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Share QR — ${title}`}
      description="Encodes only the workspace deep link. Opening requires valid sign-in and document permissions."
    >
      <div className="flex flex-col items-center gap-4">
        <div className="rounded-xl border border-border bg-white p-3">
          {pngUrl ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={pngUrl} alt={`QR code linking to ${title}`} className="h-52 w-52" />
          ) : (
            <div className="flex h-52 w-52 items-center justify-center text-muted-foreground">
              <QrCode className="h-8 w-8 animate-pulse" />
            </div>
          )}
        </div>

        <div className="w-full rounded-lg border border-border bg-surface-subtle px-3 py-2 font-mono text-[11px] text-foreground break-all">
          {fullUrl}
        </div>

        <div className="flex flex-wrap justify-center gap-2">
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={async () => {
              await navigator.clipboard.writeText(fullUrl);
              setCopied(true);
              toast.success("Deep link copied");
              setTimeout(() => setCopied(false), 1500);
            }}
          >
            {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
            Copy Link
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={!pngUrl}
            onClick={() => pngUrl && downloadFile(pngUrl, `${title}-qr.png`, true)}
          >
            <Download className="h-3.5 w-3.5" />
            Download PNG
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={!svgMarkup}
            onClick={() => svgMarkup && downloadFile(svgMarkup, `${title}-qr.svg`, false)}
          >
            <Download className="h-3.5 w-3.5" />
            Download SVG
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
