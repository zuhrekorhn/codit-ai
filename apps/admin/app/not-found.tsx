// Olmayan bir adres açılınca görünür.
import { LinkButton } from "@codit/ui/components/link-button";

export default function NotFound() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-6 p-6 text-center">
      <h1 className="text-2xl font-semibold tracking-tight">Aradığın sayfa yok</h1>
      <LinkButton href="/">Panele dön</LinkButton>
    </main>
  );
}
