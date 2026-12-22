"use client";
// İki modelin cevabını adları gizliyken okuma ekranı. Her karar hemen kaydedilir, sayfa kapanırsa
// okuma kaldığı yerden sürer.
import type { EvalDecision, EvalReading as Reading, EvalReadingItem } from "@codit/api-client";
import { useRouter } from "next/navigation";
import { useEffect, useEffectEvent, useRef, useState } from "react";

import { Markdown } from "@codit/markdown";
import { Button } from "@codit/ui/components/button";

import { CHOICES, decideReading, finishReading } from "@/lib/eval-reading";
import type { Failure } from "@/lib/failure";

import { FailureText } from "./failure";

export function EvalReading({ reading }: { reading: Reading }) {
  const router = useRouter();
  const [items, setItems] = useState(reading.items);
  // Uzunluğa eşitse bitirme kutusu görünür.
  const [position, setPosition] = useState(() => nextOpen(reading.items, 0));
  const [isSaving, setIsSaving] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const topRef = useRef<HTMLDivElement>(null);
  const item = items[position];
  const decidedCount = items.filter(({ decision }) => decision !== null).length;

  function go(to: number) {
    setPosition(to);
    setFailure(null);
    // Yeni soru uzun cevabın ortasından değil, başından okunur.
    topRef.current?.focus();
    topRef.current?.scrollIntoView();
  }

  async function decide(decision: EvalDecision) {
    if (isSaving || !item) return;
    setIsSaving(true);
    setFailure(null);
    const failed = await decideReading(reading.id, item.id, decision);
    setIsSaving(false);
    if (failed) return setFailure(failed);
    const next = items.map((other) => (other === item ? { ...item, decision } : other));
    setItems(next);
    go(nextOpen(next, position + 1));
  }

  async function finish() {
    if (isSaving) return;
    setIsSaving(true);
    setFailure(null);
    const failed = await finishReading(reading.id);
    setIsSaving(false);
    if (failed) return setFailure(failed);
    router.refresh();
  }

  const onKey = useEffectEvent((event: KeyboardEvent) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.repeat) return;
    const choice = item && CHOICES[item.kind][Number(event.key) - 1];
    if (choice) void decide(choice.decision);
  });
  useEffect(() => {
    const listen = (event: KeyboardEvent) => onKey(event);
    window.addEventListener("keydown", listen);
    return () => window.removeEventListener("keydown", listen);
  }, []);

  return (
    <div className="flex flex-col gap-4">
      <div ref={topRef} tabIndex={-1} className="scroll-mt-4 text-sm outline-none">
        <p aria-live="polite">
          {item ? `${position + 1}. cevap, ` : ""}
          {items.length} cevaptan {decidedCount} tanesine karar verdin.
        </p>
      </div>
      {item ? (
        <Item item={item} />
      ) : (
        <p className="text-sm">
          Bütün cevapları okudun. Okumayı bitirince sonuç görünür ve kararlar artık değişmez.
          Bitirmeden önce geri dönüp değiştirebilirsin.
        </p>
      )}
      <div className="sticky bottom-0 flex flex-wrap items-center gap-2 border-t bg-background py-3">
        <Button
          variant="ghost"
          aria-disabled={position === 0 || isSaving}
          className="mr-auto aria-disabled:opacity-50"
          onClick={() => position > 0 && !isSaving && go(position - 1)}
        >
          Önceki
        </Button>
        {item ? (
          CHOICES[item.kind].map(({ decision, name }, index) => (
            <Button
              key={decision}
              variant="outline"
              aria-pressed={item.decision === decision}
              aria-disabled={isSaving}
              className="aria-disabled:opacity-50 aria-pressed:border-primary"
              onClick={() => void decide(decision)}
            >
              {name}
              <kbd className="font-mono text-xs text-muted-foreground">{index + 1}</kbd>
            </Button>
          ))
        ) : (
          <Button
            aria-disabled={isSaving}
            className="aria-disabled:opacity-50"
            onClick={() => void finish()}
          >
            Okumayı bitir
          </Button>
        )}
        <div role="alert" className="w-full text-sm empty:hidden">
          {failure && <FailureText failure={failure} inNewTab />}
        </div>
      </div>
    </div>
  );
}

// from'dan sonraki kararsız cevap. Sonda kalmadıysa baştan aranır, hiç yoksa liste biter.
function nextOpen(items: EvalReadingItem[], from: number) {
  const isOpen = ({ decision }: EvalReadingItem) => decision === null;
  const later = items.findIndex((item, index) => index >= from && isOpen(item));
  if (later !== -1) return later;
  const earlier = items.findIndex(isOpen);
  return earlier === -1 ? items.length : earlier;
}

function Item({ item }: { item: EvalReadingItem }) {
  return (
    <>
      <section
        aria-label="Soru"
        className="max-h-[40vh] overflow-y-auto rounded-xl bg-muted p-4 text-sm"
        tabIndex={0}
      >
        <p className="wrap-anywhere whitespace-pre-wrap">{item.prompt}</p>
      </section>
      {item.expected.length > 0 && (
        <p className="text-sm">Beklenen cevap: {item.expected.join(" ya da ")}</p>
      )}
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Answer name={item.right === null ? "Cevap" : "A"} text={item.left} />
        {item.right !== null && <Answer name="B" text={item.right} />}
      </div>
    </>
  );
}

function Answer({ name, text }: { name: string; text: string }) {
  return (
    <section aria-label={name} className="min-w-0 rounded-xl border bg-card p-5">
      <h2 className="mb-3 text-sm font-semibold text-muted-foreground">{name}</h2>
      <Markdown text={text} isStreaming={false} />
    </section>
  );
}
