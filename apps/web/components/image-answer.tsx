// Görsel cevabı: bekleme kartı, görsel, büyük görünüm ve indirme.
import type { ImageOptions, MediaEstimate } from "@codit/api-client";
import { Download, Maximize2 } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@codit/ui/components/button";
import { Dialog, DialogContent } from "@codit/ui/components/dialog";

import { spentText } from "@/lib/image-options";
import type { ImageAnswer } from "@/lib/turns";

const FRAMES: Record<ImageOptions["aspect"], string> = {
  square: "aspect-square",
  landscape: "aspect-[3/2]",
  portrait: "aspect-[2/3]",
};
// Ekran okuyucu görseli isteğin bu kadarıyla anlatır.
const ALT_LENGTH = 120;

// Görsel seçilen oranda bir kartta beklenir. Süre created_at'ten sayılır, yenileyince sıfırlanmaz.
export function ImageWaiting({ image }: { image: ImageAnswer }) {
  const seconds = useSecondsSince(image.createdAt);
  return (
    <div className={`w-full max-w-sm ${FRAMES[image.options.aspect]}`}>
      <div className="flex size-full items-end rounded-xl bg-muted p-3 motion-safe:animate-pulse">
        <p className="text-sm text-muted-foreground">
          Görsel oluşturuluyor… <span className="tabular-nums">{seconds} sn</span>
        </p>
      </div>
    </div>
  );
}

type ResultProps = {
  workspaceId: string;
  image: ImageAnswer;
  prompt: string;
  // Bilinmiyorsa null.
  estimate: MediaEstimate | null;
};

export function ImageResult({ workspaceId, image, prompt, estimate }: ResultProps) {
  const [isLarge, setIsLarge] = useState(false);
  const alt = prompt.length > ALT_LENGTH ? `${prompt.slice(0, ALT_LENGTH)}…` : prompt;
  return (
    <>
      {image.fileIds.map((fileId) => {
        const url = fileUrl(workspaceId, fileId);
        return (
          <figure
            key={fileId}
            className={`group relative w-full max-w-sm overflow-hidden rounded-xl bg-muted ${FRAMES[image.options.aspect]}`}
          >
            {/* Görsel kendi sitemizden, oturumla gelir. next/image'ın sunucusu bu isteği yapamaz. */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={url} alt={alt} className="size-full object-cover" />
            <div className="absolute top-2 right-2 flex gap-1 opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 pointer-coarse:opacity-100">
              <DownloadLink url={url} />
              <Button type="button" variant="secondary" size="sm" onClick={() => setIsLarge(true)}>
                <Maximize2 />
                Büyüt
              </Button>
            </div>
            <Dialog open={isLarge} onOpenChange={setIsLarge}>
              <DialogContent title="Görsel" description={alt} className="max-w-3xl">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={url}
                  alt={alt}
                  className="max-h-[75vh] w-full rounded-md object-contain"
                />
                <div className="flex justify-end">
                  <DownloadLink url={url} />
                </div>
              </DialogContent>
            </Dialog>
          </figure>
        );
      })}
      {estimate && <p className="text-xs text-muted-foreground">{spentText(estimate)}</p>}
    </>
  );
}

// Gerçek bir bağlantı: dosya ucu ?download=true ile indirme başlığı gönderir.
function DownloadLink({ url }: { url: string }) {
  return (
    <Button asChild variant="secondary" size="sm">
      <a href={`${url}?download=true`} download>
        <Download />
        İndir
      </a>
    </Button>
  );
}

function fileUrl(workspaceId: string, fileId: string) {
  return `/api/v1/workspaces/${workspaceId}/files/${fileId}/content`;
}

function useSecondsSince(start: string) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return Math.max(0, Math.floor((now - Date.parse(start)) / 1000));
}
