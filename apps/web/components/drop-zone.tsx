// Pencereye sürüklenen dosyalar. Nereye bırakılırsa bırakılsın mesaja eklenir. Yakalanmasaydı
// tarayıcı dosyayı açar ve kullanıcı sohbetten çıkardı.
import { ImagePlus } from "lucide-react";
import { useEffect, useEffectEvent, useState } from "react";

export function DropZone({ onDrop }: { onDrop: (files: File[]) => void }) {
  const [isOver, setIsOver] = useState(false);
  const drop = useEffectEvent(onDrop);

  useEffect(() => {
    const listeners = new AbortController();
    const listen = (type: "dragover" | "dragleave" | "drop", run: (event: DragEvent) => void) =>
      window.addEventListener(type, run, { signal: listeners.signal });

    listen("dragover", (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      setIsOver(true);
    });
    listen("dragleave", (event) => {
      // Sayfanın içinde bir öğeden ötekine geçerken de gelir. Pencereden çıkınca hedef boştur.
      if (!event.relatedTarget) setIsOver(false);
    });
    listen("drop", (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      setIsOver(false);
      drop([...(event.dataTransfer?.files ?? [])]);
    });
    return () => listeners.abort();
  }, []);

  if (!isOver) return null;
  return (
    <div className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center bg-background/80 p-6">
      <p className="flex items-center gap-3 rounded-2xl border-2 border-dashed border-ring bg-card px-8 py-6 font-medium text-card-foreground shadow-lg">
        <ImagePlus aria-hidden />
        Görseli buraya bırak
      </p>
    </div>
  );
}

// Seçilip sürüklenen yazıya dokunulmaz.
function hasFiles(event: DragEvent) {
  return event.dataTransfer?.types.includes("Files") ?? false;
}
