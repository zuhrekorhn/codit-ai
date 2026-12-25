// Kullanıcının mesajına yazdığı boyut: küçük önizleme ve o boyutta indirme (ADR 0022).
import type { ImageOptions } from "@codit/api-client";
import { Download } from "lucide-react";
import { useState } from "react";

import { Button } from "@codit/ui/components/button";

import { fileUrl } from "@/lib/files";
import type { ImageSize } from "@/lib/turns";

// Üretilen görsellerin ölçüsü. Bundan büyük istenen görsel büyütülerek hazırlanır.
const ORIGINALS: Record<ImageOptions["aspect"], ImageSize> = {
  square: { width: 1024, height: 1024 },
  landscape: { width: 1536, height: 1024 },
  portrait: { width: 1024, height: 1536 },
  wide: { width: 1536, height: 512 },
  tall: { width: 512, height: 1536 },
};
const PREVIEW_SIDE = 96;
// En büyük dosya birkaç saniyede hazırlanır. Yavaş bağlantıda inmesi de sürer.
const DOWNLOAD_TIMEOUT_MS = 120_000;

type Props = {
  workspaceId: string;
  fileId: string;
  aspect: ImageOptions["aspect"];
  size: ImageSize;
};

export function SizedImage({ workspaceId, fileId, aspect, size }: Props) {
  const [state, setState] = useState<"ready" | "loading" | "failed">("ready");
  const original = ORIGINALS[aspect];
  const isEnlarged = size.width > original.width || size.height > original.height;
  const scale = Math.min(1, PREVIEW_SIDE / Math.max(size.width, size.height));
  const url = fileUrl(workspaceId, fileId);

  async function download() {
    setState("loading");
    try {
      const response = await fetch(`${url}?width=${size.width}&height=${size.height}`, {
        signal: AbortSignal.timeout(DOWNLOAD_TIMEOUT_MS),
      });
      if (!response.ok) throw new Error(`status ${response.status}`);
      save(await response.blob(), `gorsel-${size.width}x${size.height}`);
      setState("ready");
    } catch {
      setState("failed");
    }
  }

  return (
    <div className="flex w-full max-w-sm items-center gap-3">
      {/* Sunucu da ortadan kırpar, bu yüzden özgün görsel burada dosyayla aynı görünür. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={url}
        alt=""
        className="shrink-0 rounded-sm bg-muted object-cover"
        style={{ width: size.width * scale, height: size.height * scale }}
      />
      <div className="flex min-w-0 flex-col items-start gap-1">
        <Button
          type="button"
          variant="secondary"
          size="sm"
          disabled={state === "loading"}
          onClick={() => void download()}
        >
          <Download />
          {state === "loading" ? "Hazırlanıyor…" : `${size.width} × ${size.height} indir`}
        </Button>
        {isEnlarged && (
          <p className="text-xs text-muted-foreground">Görsel büyütülür, ayrıntısı artmaz.</p>
        )}
        {state === "failed" && (
          <p role="alert" className="text-xs text-destructive">
            Dosya hazırlanamadı. Biraz sonra yeniden dene.
          </p>
        )}
      </div>
    </div>
  );
}

// Bağlantı yerine istek atılır. Bağlantıyla inen dosyada hatayı yalnızca tarayıcı görürdü.
function save(file: Blob, name: string) {
  const address = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = address;
  link.download = `${name}.${file.type.split("/")[1] ?? "png"}`;
  link.click();
  // Tarayıcı dosyayı almaya başlamadan adres kapanmasın.
  setTimeout(() => URL.revokeObjectURL(address), 10_000);
}
