// İki sürümün satır farkı. Rengin yanında + ve - işaretleri de durur, fark renksiz de okunur.
import { lineDiff } from "@/lib/line-diff";

const LOOK = {
  same: { sign: " ", className: "text-muted-foreground" },
  added: { sign: "+", className: "bg-success-muted text-success" },
  removed: { sign: "-", className: "bg-destructive/10 text-destructive" },
};

const SPOKEN = { same: "", added: "Eklendi: ", removed: "Çıkarıldı: " };

export function PromptDiff({ before, after }: { before: string; after: string }) {
  const diff = lineDiff(before, after);
  if (diff.every(({ kind }) => kind === "same")) return <p>Metinler aynı.</p>;
  return (
    <ol className="overflow-x-auto rounded-md border font-mono text-sm leading-relaxed">
      {diff.map(({ kind, text }, index) => (
        <li key={index} className={`flex gap-3 px-3 whitespace-pre-wrap ${LOOK[kind].className}`}>
          <span aria-hidden className="select-none">
            {LOOK[kind].sign}
          </span>
          <span className="min-w-0 wrap-anywhere">
            <span className="sr-only">{SPOKEN[kind]}</span>
            {text || " "}
          </span>
        </li>
      ))}
    </ol>
  );
}
