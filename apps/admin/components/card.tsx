// Aynı konudaki bilgilerin ya da alanların durduğu başlıklı kutu.
import type { ReactNode } from "react";

type Props = { title: string; note?: string; children: ReactNode };

export function Card({ title, note, children }: Props) {
  return (
    <section className="flex min-w-0 flex-col gap-4 rounded-xl border bg-card p-5 text-sm text-card-foreground">
      <div>
        <h2 className="text-base font-semibold">{title}</h2>
        {note && <p className="text-muted-foreground">{note}</p>}
      </div>
      {children}
    </section>
  );
}
