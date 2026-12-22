// İki sürümün satır farkı. Rengin yanında + ve - işaretleri de durur, fark renksiz de okunur.
// Değişikliğin uzağındaki ortak satırlar "… satır aynı" diye tek satıra iner.
import type { SystemPrompt } from "@codit/api-client";
import { Fragment } from "react";

import { aroundChanges, lineDiff } from "@/lib/line-diff";

const LOOK = {
  same: { sign: " ", className: "text-muted-foreground" },
  added: { sign: "+", className: "bg-success-muted text-success" },
  removed: { sign: "-", className: "bg-destructive/10 text-destructive" },
};

const SPOKEN = { same: "", added: "Eklendi: ", removed: "Çıkarıldı: " };

// Değişikliğin üstünde ve altında kalan ortak satır sayısı.
const CONTEXT = 2;

// Sürümün metinlerinin farkı. İki sürümde de olmayan bölüm yazılmaz.
export function VersionDiff({ before, after }: { before: SystemPrompt; after: SystemPrompt }) {
  const sections = [
    { title: "Arama bölümünün farkı", from: before.search_text, to: after.search_text },
    { title: "Görsel bölümünün farkı", from: before.image_text, to: after.image_text },
  ].filter(({ from, to }) => from !== null || to !== null);
  if (sections.length === 0) return <PromptDiff before={before.text} after={after.text} />;
  return (
    <div className="flex flex-col gap-3 text-sm">
      <h3 className="font-medium">Metnin farkı</h3>
      <PromptDiff before={before.text} after={after.text} />
      {sections.map(({ title, from, to }) => (
        <Fragment key={title}>
          <h3 className="font-medium">{title}</h3>
          <PromptDiff before={from ?? ""} after={to ?? ""} />
        </Fragment>
      ))}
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
