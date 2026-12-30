"use client";

// Panelin menüsü. Geniş ekranda solda durur, dar ekranda düğmeyle soldan açılır.
import {
  Activity,
  Box,
  ChartNoAxesColumn,
  CircleDollarSign,
  DatabaseZap,
  Flag,
  FlaskConical,
  Gauge,
  HeartPulse,
  History,
  LayoutDashboard,
  type LucideIcon,
  Menu,
  Package,
  Plug,
  ScrollText,
  ShieldAlert,
  UserCog,
  Users,
  Waypoints,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Button } from "@codit/ui/components/button";
import { LogoutButton } from "@codit/ui/components/logout-button";
import { Sheet, SheetContent, SheetTrigger } from "@codit/ui/components/sheet";

export type PageHref =
  | "/analitik"
  | "/dashboard"
  | "/modeller"
  | "/saglayicilar"
  | "/kurallar"
  | "/soru-setleri"
  | "/sistem-promptlari"
  | "/onbellek"
  | "/kullanicilar"
  | "/maliyet"
  | "/limitler"
  | "/paketler"
  | "/denetim"
  | "/sikayetler"
  | "/istekler"
  | "/islemler"
  | "/yoneticiler"
  | "/sistem-sagligi";

type Page = { href: PageHref; name: string; icon: LucideIcon };

// Yalnızca hazır sayfalar yazılır, yeni sayfa bitince kendi grubuna eklenir.
const GROUPS: { title: string; pages: Page[] }[] = [
  {
    title: "Genel",
    pages: [
      { href: "/dashboard", name: "Dashboard", icon: LayoutDashboard },
      { href: "/analitik", name: "Analitik ve raporlar", icon: ChartNoAxesColumn },
    ],
  },
  {
    title: "Yapay zekâ yönetimi",
    pages: [
      { href: "/modeller", name: "Modeller", icon: Box },
      { href: "/saglayicilar", name: "Sağlayıcılar", icon: Plug },
      { href: "/kurallar", name: "Yönlendirme kuralları", icon: Waypoints },
      { href: "/soru-setleri", name: "Model test merkezi", icon: FlaskConical },
      { href: "/sistem-promptlari", name: "Sistem promptları", icon: ScrollText },
      { href: "/onbellek", name: "Önbellek yönetimi", icon: DatabaseZap },
    ],
  },
  {
    title: "Ticari yönetim",
    pages: [
      { href: "/kullanicilar", name: "Kullanıcılar", icon: Users },
      { href: "/paketler", name: "Abonelik paketleri", icon: Package },
      { href: "/maliyet", name: "Maliyet", icon: CircleDollarSign },
      { href: "/limitler", name: "Kota ve limitler", icon: Gauge },
    ],
  },
  {
    title: "Sistem yönetimi",
    pages: [
      { href: "/sistem-sagligi", name: "Sistem sağlığı", icon: HeartPulse },
      { href: "/denetim", name: "İçerik denetimi", icon: ShieldAlert },
      { href: "/sikayetler", name: "Şikâyetler", icon: Flag },
      { href: "/istekler", name: "API istek kayıtları", icon: Activity },
      { href: "/islemler", name: "İşlem geçmişi", icon: History },
      { href: "/yoneticiler", name: "Yöneticiler", icon: UserCog },
    ],
  },
];

export function PanelMenu({ current }: { current: PageHref }) {
  const [isOpen, setIsOpen] = useState(false);
  return (
    <>
      <header className="sticky top-0 z-40 flex h-14 items-center gap-2 border-b bg-sidebar px-3 text-sidebar-foreground md:hidden">
        <Sheet open={isOpen} onOpenChange={setIsOpen}>
          <SheetTrigger asChild>
            <Button variant="ghost" size="icon" aria-label="Menüyü aç">
              <Menu aria-hidden />
            </Button>
          </SheetTrigger>
          <SheetContent title="Menü" className="bg-sidebar text-sidebar-foreground">
            <MenuBody current={current} onChoose={() => setIsOpen(false)} />
          </SheetContent>
        </Sheet>
        <p className="font-semibold text-foreground">Codit AI</p>
      </header>
      <aside className="sticky top-0 hidden h-dvh border-r bg-sidebar text-sidebar-foreground md:block">
        <MenuBody current={current} />
      </aside>
    </>
  );
}

function MenuBody({ current, onChoose }: { current: PageHref; onChoose?: () => void }) {
  return (
    <div className="flex h-full flex-col">
      <p className="flex flex-wrap items-center gap-2 px-6 py-5 font-semibold text-foreground">
        Codit AI
        <span className="rounded-md border px-1.5 py-0.5 text-xs font-normal text-muted-foreground">
          Yönetim paneli
        </span>
      </p>
      <nav
        aria-label="Panel"
        className="min-h-0 flex-1 [scrollbar-width:thin] [scrollbar-color:var(--border)_transparent] divide-y overflow-y-auto px-3"
      >
        {GROUPS.map(({ title, pages }) => (
          <section key={title} className="py-3 first:pt-0">
            <h2 className="px-3 pb-1.5 text-xs font-medium tracking-wide text-muted-foreground uppercase">
              {title}
            </h2>
            <ul className="flex flex-col gap-0.5">
              {pages.map(({ href, name, icon: Icon }) => (
                <li key={href}>
                  <Link
                    href={href}
                    onClick={onChoose}
                    aria-current={href === current ? "page" : undefined}
                    className="flex items-center gap-3 rounded-md px-3 py-2 text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-[current=page]:bg-accent aria-[current=page]:font-medium aria-[current=page]:text-accent-foreground"
                  >
                    <Icon aria-hidden strokeWidth={1.5} className="size-4 shrink-0" />
                    {name}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </nav>
      <div className="flex flex-col border-t p-3">
        <LogoutButton variant="ghost" size="default" />
      </div>
    </div>
  );
}
