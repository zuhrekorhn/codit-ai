// Panelin içindeki sayfaların çerçevesi. Menü ve çıkış geniş ekranda solda, dar ekranda üstte durur.
// Sayfanın düğmeleri her sayfada aynı yerde, başlığın sağında çıkar.
import Link from "next/link";
import type { ReactNode } from "react";

import { LogoutButton } from "@codit/ui/components/logout-button";

const PAGES = [{ href: "/modeller", name: "Modeller" }] as const;

type Props = {
  current: (typeof PAGES)[number]["href"];
  title: string;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
};

export function Panel({ current, title, description, actions, children }: Props) {
  return (
    <div className="min-h-dvh md:grid md:grid-cols-[14rem_1fr]">
      <header className="flex flex-wrap items-center gap-2 border-b bg-sidebar px-3 py-2 text-sidebar-foreground md:sticky md:top-0 md:h-dvh md:flex-col md:items-stretch md:gap-6 md:border-r md:border-b-0 md:py-5">
        <p className="px-3 font-semibold text-foreground">
          Codit AI
          <span className="hidden text-sm font-normal text-muted-foreground md:block">
            Yönetim paneli
          </span>
        </p>
        <nav aria-label="Panel" className="flex flex-1 gap-1 md:flex-col">
          {PAGES.map(({ href, name }) => (
            <Link
              key={href}
              href={href}
              aria-current={href === current ? "page" : undefined}
              className="rounded-md px-3 py-2 text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-[current=page]:bg-accent aria-[current=page]:font-medium aria-[current=page]:text-accent-foreground"
            >
              {name}
            </Link>
          ))}
        </nav>
        <LogoutButton variant="ghost" size="default" />
      </header>
      <main className="min-w-0 px-4 py-6 md:px-8 md:py-8">
        <div className="mx-auto flex max-w-6xl flex-col gap-6">
          <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-4">
            <div className="min-w-0">
              <h1 className="text-2xl font-semibold tracking-tight wrap-anywhere">{title}</h1>
              {description && <p className="text-sm text-muted-foreground">{description}</p>}
            </div>
            {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
          </div>
          {children}
        </div>
      </main>
    </div>
  );
}
