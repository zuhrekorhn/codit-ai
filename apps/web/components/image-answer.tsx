// Görsel cevabı: bekleme kartı, görsel, büyük görünüm ve indirme.
import type { ImageOptions, MediaEstimate } from "@codit/api-client";
import { Maximize2 } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@codit/ui/components/button";

import { fileUrl } from "@/lib/files";
import { spentText } from "@/lib/image-options";
import type { ImageAnswer } from "@/lib/turns";
import { useCredits } from "@/lib/use-credits";

import { DownloadLink, ImageDialog } from "./image-dialog";
import { SizedImage } from "./sized-image";

const FRAMES: Record<ImageOptions["aspect"], string> = {
  square: "max-w-sm aspect-square",
  landscape: "max-w-sm aspect-[3/2]",
  portrait: "max-w-sm aspect-[2/3]",
  wide: "max-w-sm aspect-[3/1]",
  // Uzun görsel ekranı doldurmasın diye daha dardır.
  tall: "max-w-60 aspect-[1/3]",
};
// Ekran okuyucu görseli isteğin bu kadarıyla anlatır.
const ALT_LENGTH = 120;

// Görsel seçilen oranda bir kartta beklenir. Süre created_at'ten sayılır, yenileyince sıfırlanmaz.
export function ImageWaiting({ image }: { image: ImageAnswer }) {
  const seconds = useSecondsSince(image.createdAt);
  return (
    <div className={`w-full ${FRAMES[image.options.aspect]}`}>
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
  const rate = useCredits().credits?.rate;
  // İki indirme düğmesi varken hangisinin özgün görsel olduğu belli olsun.
  const label = image.size ? "Özgünü indir" : undefined;
  const alt = prompt.length > ALT_LENGTH ? `${prompt.slice(0, ALT_LENGTH)}…` : prompt;
  return (
    <>
      {image.fileIds.map((fileId) => {
        const url = fileUrl(workspaceId, fileId);
        return (
          <figure
            key={fileId}
            className={`group relative w-full overflow-hidden rounded-xl bg-muted ${FRAMES[image.options.aspect]}`}
          >
            {/* Görsel kendi sitemizden, oturumla gelir. next/image'ın sunucusu bu isteği yapamaz. */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={url} alt={alt} className="size-full object-cover" />
            <div className="absolute top-2 right-2 flex gap-1 opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 pointer-coarse:opacity-100">
              <DownloadLink url={url} label={label} />
              <Button type="button" variant="secondary" size="sm" onClick={() => setIsLarge(true)}>
                <Maximize2 />
                Büyüt
              </Button>
            </div>
            <ImageDialog
              url={url}
              alt={alt}
              downloadLabel={label}
              isOpen={isLarge}
              onOpenChange={setIsLarge}
            />
          </figure>
        );
      })}
      {image.size &&
        image.fileIds.map((fileId) => (
          <SizedImage
            key={fileId}
            workspaceId={workspaceId}
            fileId={fileId}
            aspect={image.options.aspect}
            size={image.size!}
          />
        ))}
      {image.isResized ? (
        <p className="text-xs text-muted-foreground">Görsel yeniden çizilmedi, kredi harcanmadı.</p>
      ) : (
        estimate &&
        rate && <p className="text-xs text-muted-foreground">{spentText(estimate, rate)}</p>
      )}
    </>
  );
}

function useSecondsSince(start: string) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return Math.max(0, Math.floor((now - Date.parse(start)) / 1000));
}
