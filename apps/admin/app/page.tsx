// Panelin ilk sayfası. Yetkisi olmayan ziyaretçi giriş ekranında kalır.
import { LogoutButton } from "@codit/ui/components/logout-button";

import { loadAccess } from "@/lib/admin";

import { Entrance } from "./entrance";

export default async function Page({ searchParams }: PageProps<"/">) {
  const access = await loadAccess();
  if (access !== "ready") {
    const { giris } = await searchParams;
    return <Entrance access={access} loginFailed={giris === "hata"} />;
  }
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-6 p-6 text-center">
      <h1 className="text-4xl font-semibold tracking-tight">Yönetim paneli</h1>
      <p className="text-muted-foreground">Giriş yaptın. Model ekranları buraya gelecek.</p>
      <LogoutButton />
    </main>
  );
}
