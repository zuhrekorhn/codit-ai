// Panelin içindeki sayfaların çerçevesi: üstte menü ve çıkış, altta sayfanın kendisi.
import Link from "next/link";
import type { ReactNode } from "react";

import { LogoutButton } from "@codit/ui/components/logout-button";

const PAGES = [{ href: "/modeller", name: "Modeller" }] as const;

type Props = { current: (typeof PAGES)[number]["href"]; title: string; children: ReactNode };

export function Panel({ current, title, children }: Props) {
  return (
    <>
      <header className="border-b bg-sidebar text-sidebar-foreground">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
          <span className="font-semibold">Yönetim paneli</span>
          <nav aria-label="Panel" className="mr-auto flex gap-1">
            {PAGES.map(({ href, name }) => (
              <Link
                key={href}
                href={href}
                aria-current={href === current ? "page" : undefined}
                className="rounded-md px-3 py-2 text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-[current=page]:bg-accent aria-[current=page]:font-medium"
              >
                {name}
              </Link>
            ))}
          </nav>
          <LogoutButton />
        </div>
      </header>
      <main className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-8">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {children}
      </main>
    </>
  );
}
