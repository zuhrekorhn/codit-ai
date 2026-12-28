// Yazı kutusunda, gönderilmeyi bekleyen görseller. Her biri kaldırılabilir.
import { LoaderCircle, TriangleAlert, X } from "lucide-react";

import { uploadFailedText } from "@/lib/problem-text";
import { type Attachment, MAX_IMAGES } from "@/lib/use-attachments";

import { HelpLine } from "./help-line";

type Props = {
  items: Attachment[];
  isOverLimit: boolean;
  isUploading: boolean;
  onRemove: (key: string) => void;
};

export function AttachmentTray({ items, isOverLimit, isUploading, onRemove }: Props) {
  if (items.length === 0) return null;
  const errorCode = items.find((item) => item.errorCode)?.errorCode;
  return (
    <div className="flex flex-col gap-1.5 px-1 pt-1">
      <ul aria-label="Eklenen görseller" className="flex flex-wrap gap-2">
        {items.map((item, index) => (
          <li
            key={item.key}
            className={`relative size-16 rounded-xl border bg-muted ${item.errorCode ? "border-destructive" : ""}`}
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={item.url}
              alt={`Görsel ${index + 1}`}
              className={`size-full rounded-xl object-cover ${item.fileId ? "" : "opacity-40"}`}
            />
            {!item.fileId && (
              <span className="absolute inset-0 flex items-center justify-center [&_svg]:size-5">
                {item.errorCode ? (
                  <TriangleAlert aria-hidden className="text-destructive" />
                ) : (
                  <LoaderCircle aria-hidden className="motion-safe:animate-spin" />
                )}
              </span>
            )}
            <button
              type="button"
              aria-label={`Görsel ${index + 1}, kaldır`}
              title="Kaldır"
              className="absolute -top-1.5 -right-1.5 flex size-6 items-center justify-center rounded-full border bg-card text-card-foreground shadow-sm outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring [&_svg]:size-3.5"
              onClick={() => onRemove(item.key)}
            >
              <X />
            </button>
          </li>
        ))}
      </ul>
      {errorCode && (
        <p role="alert" className="text-xs text-destructive">
          {uploadFailedText(errorCode)}
        </p>
      )}
      {/* Satırda yalnızca ilk hata yazar, numara ise hangi görselde olursa olsun çıkar. */}
      {items.some((item) => item.errorCode === "content_blocked_self_harm") && <HelpLine />}
      {isOverLimit && (
        <p role="alert" className="text-xs text-destructive">
          Bir mesaja en fazla {MAX_IMAGES} görsel ekleyebilirsin.
        </p>
      )}
      {/* Gönder düğmesinin neden kapalı olduğu. */}
      <p role="status" className="text-xs text-muted-foreground empty:hidden">
        {isUploading && "Görsel yükleniyor, bitince gönderebilirsin."}
      </p>
    </div>
  );
}
