// Uzun sohbetin en üstünde duran düğme. Ekrandakilerden daha eski mesajları yükler.
import { Button } from "@codit/ui/components/button";

import type { OlderMessages as Older } from "@/lib/use-older-messages";

export function OlderMessages({ older }: { older: Older }) {
  return (
    <div className="flex flex-col items-center gap-2">
      {older.error && (
        <p role="alert" className="text-center text-sm text-destructive">
          {older.error}
        </p>
      )}
      {/* Yüklenirken kapatılmaz, yoksa klavyeyle gezen kullanıcı yerini kaybederdi. */}
      <Button variant="outline" size="sm" onClick={() => void older.load()}>
        {older.isLoading ? "Yükleniyor" : "Daha eski mesajları göster"}
      </Button>
    </div>
  );
}
