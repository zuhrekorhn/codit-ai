"use client";
// Saatlik yükleme sınırını değiştiren düğme.
import { readUploadLimit, saveUploadLimit } from "@/lib/count-settings";

import { EditCount } from "./edit-count";

export function EditUploadLimit() {
  return (
    <EditCount
      title="Saatlik yükleme sınırını değiştir"
      description="Her üyeye ayrı uygulanır. Son bir saatte yüklediği görseller sayılır."
      label="Bir saatte en fazla görsel"
      min={5}
      max={300}
      load={readUploadLimit}
      save={saveUploadLimit}
    />
  );
}
