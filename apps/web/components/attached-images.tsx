// Kullanıcının mesajına eklediği görseller. Metnin üstünde küçük durur, basınca büyür.
import { useState } from "react";

import { fileUrl } from "@/lib/files";

import { ImageDialog } from "./image-dialog";

type Props = { workspaceId: string; fileIds: string[] };

export function AttachedImages({ workspaceId, fileIds }: Props) {
  const isOnly = fileIds.length === 1;
  return (
    <div className="flex max-w-[85%] flex-wrap justify-end gap-2 self-end">
      {fileIds.map((fileId, index) => (
        <Thumbnail
          key={fileId}
          url={fileUrl(workspaceId, fileId)}
          alt={isOnly ? "Eklenen görsel" : `Eklenen görsel ${index + 1}`}
          size={isOnly ? "h-56 max-w-full min-w-28" : "size-28"}
        />
      ))}
    </div>
  );
}

// Yüksekliği baştan bellidir, görsel sonradan gelince mesajlar yer değiştirmez. Tek görselin
// genişliği kendi oranındadır, geniş ekran görüntüsünün yazıları kesilmesin.
function Thumbnail({ url, alt, size }: { url: string; alt: string; size: string }) {
  const [isLarge, setIsLarge] = useState(false);
  return (
    <>
      <button
        type="button"
        aria-label={`${alt}, büyüt`}
        className={`${size} cursor-zoom-in overflow-hidden rounded-2xl border bg-muted text-xs text-muted-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring`}
        onClick={() => setIsLarge(true)}
      >
        {/* Görsel kendi sitemizden, oturumla gelir. next/image'ın sunucusu bu isteği yapamaz. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={url} alt={alt} loading="lazy" className="size-full object-cover" />
      </button>
      <ImageDialog url={url} alt={alt} isOpen={isLarge} onOpenChange={setIsLarge} />
    </>
  );
}
