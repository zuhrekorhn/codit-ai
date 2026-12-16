// Aynı konudaki bilgilerin ya da alanların durduğu başlıklı kutu.
import type { ReactNode } from "react";

// action: başlığın sağında duran düğme.
type Props = { title: string; note?: string; action?: ReactNode; children: ReactNode };

export function Card({ title, note, action, children }: Props) {
  return (
    <section className="flex min-w-0 flex-col gap-4 rounded-xl border bg-card p-5 text-sm text-card-foreground">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        {/* Uzun not düğmeyi alt satıra itmez, kendi içinde alt satıra geçer. */}
        <div className="min-w-0 flex-1 basis-48">
          <h2 className="text-base font-semibold">{title}</h2>
          {note && <p className="text-muted-foreground">{note}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
