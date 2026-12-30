"use client";
// Misafirin mesaj uzunluğunu değiştiren düğme.
import { readGuestLimit, saveGuestLimit } from "@/lib/count-settings";

import { EditCount } from "./edit-count";

export function EditGuestLimit() {
  return (
    <EditCount
      title="Misafirin mesaj uzunluğunu değiştir"
      description="Uzun mesaj daha pahalıdır. Misafirin mesajlarını biz ödüyoruz."
      label="Bir mesajda en fazla karakter"
      min={500}
      max={10_000}
      load={readGuestLimit}
      save={saveGuestLimit}
    />
  );
}
