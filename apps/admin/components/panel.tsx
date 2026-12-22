// Panelin içindeki sayfaların çerçevesi. Menü ve çıkış geniş ekranda solda, dar ekranda üstte durur.
// Sayfanın düğmeleri her sayfada aynı yerde, başlığın sağında çıkar.
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { LogoutButton } from "@codit/ui/components/logout-button";

const PAGES = [
  { href: "/dashboard", name: "Dashboard" },
  { href: "/istekler", name: "API istek kayıtları" },
  { href: "/kullanicilar", name: "Kullanıcılar" },
  { href: "/saglayicilar", name: "Sağlayıcılar" },
  { href: "/modeller", name: "Modeller" },
  { href: "/kurallar", name: "Kurallar" },
  { href: "/sistem-promptlari", name: "Sistem promptları" },
  { href: "/soru-setleri", name: "Soru setleri" },
  { href: "/limitler", name: "Kota ve limitler" },
  { href: "/islemler", name: "İşlem geçmişi" },
] as const;

export type PageHref = (typeof PAGES)[number]["href"];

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
    <div className="min-h-dvh md:grid md:grid-cols-[14rem_1fr]">
      <header className="flex flex-wrap items-center gap-2 border-b bg-sidebar px-3 py-2 text-sidebar-foreground md:sticky md:top-0 md:h-dvh md:flex-col md:items-stretch md:gap-6 md:border-r md:border-b-0 md:py-5">
        <p className="flex-1 px-3 font-semibold text-foreground md:flex-none">
          Codit AI
          <span className="hidden text-sm font-normal text-muted-foreground md:block">
            Yönetim paneli
          </span>
        </p>
        {/* Telefonda menü ikinci satırda, adın ve çıkış düğmesinin altında durur. */}
        <nav
          aria-label="Panel"
          className="order-last flex basis-full flex-wrap gap-1 md:order-none md:flex-1 md:flex-col"
        >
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
