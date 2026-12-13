// Olmayan bir adres ya da silinmiş bir sohbet açılınca görünür.
import Link from "next/link";

import { Button } from "@codit/ui/components/button";

export default function NotFound() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-6 p-6 text-center">
      <h1 className="text-2xl font-semibold tracking-tight">Aradığın sayfa yok</h1>
      <p className="text-muted-foreground">Sohbet silinmiş ya da adres yanlış yazılmış olabilir.</p>
      <Button asChild size="lg">
        <Link href="/">Yeni sohbet aç</Link>
      </Button>
    </main>
  );
}
