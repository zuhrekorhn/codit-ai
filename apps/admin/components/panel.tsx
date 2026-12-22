// Panelin içindeki sayfaların çerçevesi. Menü panel-menu.tsx dosyasında.
// Sayfanın düğmeleri her sayfada aynı yerde, başlığın sağında çıkar.
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { type PageHref, PanelMenu } from "./panel-menu";

export type { PageHref };

type Props = {
  current: PageHref;
  // Bir üst sayfaya dönen bağlantı.
  back?: { href: string; name: string };
  title: string;
  // Başlığın yanındaki etiket.
  badge?: ReactNode;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
};

export function Panel({ current, back, title, badge, description, actions, children }: Props) {
  return (
    <div className="min-h-dvh md:grid md:grid-cols-[16rem_1fr]">
      <PanelMenu current={current} />
      <main className="min-w-0 px-4 py-6 md:px-8 md:py-8">
        <div className="mx-auto flex max-w-6xl flex-col gap-6">
          <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
            <div className="min-w-0">
              {back && (
                <Link
                  href={back.href}
                  className="mb-3 inline-flex items-center gap-1.5 rounded-sm text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50"
                >
                  <ArrowLeft aria-hidden className="size-4" />
                  {back.name}
                </Link>
              )}
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <h1 className="text-2xl font-semibold tracking-tight wrap-anywhere">{title}</h1>
                {badge}
              </div>
              {description && (
                <p className="max-w-3xl text-sm text-muted-foreground">{description}</p>
              )}
            </div>
            {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
          </div>
          {children}
        </div>
      </main>
    </div>
  );
}
