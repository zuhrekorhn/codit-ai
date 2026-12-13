// Bilgisayarda solda ince bir çubuk, telefonda üstte bir satır. Sohbet listesi dilim B'de buraya gelecek.
import { LogOut, SquarePen } from "lucide-react";

import { Button } from "@codit/ui/components/button";

export function Rail({ name }: { name: string }) {
  return (
    <header className="flex shrink-0 items-center gap-2 bg-sidebar px-3 py-2 text-sidebar-foreground md:w-16 md:flex-col md:border-r md:px-0 md:py-4">
      <span
        aria-hidden
        className="flex size-9 items-center justify-center rounded-lg bg-primary font-semibold text-primary-foreground"
      >
        C
      </span>
      <span className="font-semibold md:hidden">Codit AI</span>
      <Button asChild variant="ghost" size="icon" className="ml-auto md:mt-2 md:ml-0">
        {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- Link sayfayı baştan açmaz, ekrandaki sohbet kalırdı. */}
        <a href="/" aria-label="Yeni sohbet" title="Yeni sohbet">
          <SquarePen />
        </a>
      </Button>
      <span
        role="img"
        aria-label={`Hesap: ${name}`}
        title={name}
        className="flex size-8 items-center justify-center rounded-full bg-accent text-sm font-medium text-accent-foreground md:mt-auto"
      >
        {name.trim().charAt(0).toLocaleUpperCase("tr")}
      </span>
      <form action="/auth/logout" method="post">
        <Button type="submit" variant="ghost" size="icon" aria-label="Çıkış yap" title="Çıkış yap">
          <LogOut />
        </Button>
      </form>
    </header>
  );
}
