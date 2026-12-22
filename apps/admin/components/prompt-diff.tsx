// İki sürümün satır farkı. Rengin yanında + ve - işaretleri de durur, fark renksiz de okunur.
// Değişikliğin uzağındaki ortak satırlar "… satır aynı" diye tek satıra iner.
import type { SystemPrompt } from "@codit/api-client";

import { aroundChanges, lineDiff } from "@/lib/line-diff";

const LOOK = {
  same: { sign: " ", className: "text-muted-foreground" },
  added: { sign: "+", className: "bg-success-muted text-success" },
  removed: { sign: "-", className: "bg-destructive/10 text-destructive" },
};

const SPOKEN = { same: "", added: "Eklendi: ", removed: "Çıkarıldı: " };

// Değişikliğin üstünde ve altında kalan ortak satır sayısı.
const CONTEXT = 2;

// Sürümün iki metninin farkı. Arama bölümü iki sürümde de yoksa yazılmaz.
export function VersionDiff({ before, after }: { before: SystemPrompt; after: SystemPrompt }) {
  const hasSearch = before.search_text !== null || after.search_text !== null;
  if (!hasSearch) return <PromptDiff before={before.text} after={after.text} />;
  return (
    <div className="flex flex-col gap-3 text-sm">
      <h3 className="font-medium">Metnin farkı</h3>
      <PromptDiff before={before.text} after={after.text} />
      <h3 className="font-medium">Arama bölümünün farkı</h3>
      <PromptDiff before={before.search_text ?? ""} after={after.search_text ?? ""} />
    </div>
  );
}

function PromptDiff({ before, after }: { before: string; after: string }) {
  const diff = lineDiff(before, after);
  if (diff.every(({ kind }) => kind === "same")) return <p>Metinler aynı.</p>;
  return (
    <ol className="overflow-x-auto rounded-md border font-mono text-sm leading-relaxed">
      {aroundChanges(diff, CONTEXT).map((line, index) =>
        line.kind === "skipped" ? (
          <li key={index} className="bg-muted px-3 py-0.5 font-sans text-muted-foreground">
            … {line.count} satır aynı
          </li>
        ) : (
          <li
            key={index}
            className={`flex gap-3 px-3 whitespace-pre-wrap ${LOOK[line.kind].className}`}
          >
            <span aria-hidden className="select-none">
              {LOOK[line.kind].sign}
            </span>
            <span className="min-w-0 wrap-anywhere">
              <span className="sr-only">{SPOKEN[line.kind]}</span>
              {line.text || " "}
            </span>
          </li>
        ),
      )}
    </ol>
  );
}
