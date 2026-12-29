// Panelin ilk adresi. Admin Dashboard'a, giriş yapmamış kişi parola sayfasına gider.
import { redirect } from "next/navigation";

import { loadAdmin } from "@/lib/admin";

import { Entrance } from "./entrance";

export default async function Page({ searchParams }: PageProps<"/">) {
  const { access } = await loadAdmin();
  if (access === "ready") redirect("/dashboard");
  const { giris } = await searchParams;
  // Üye olmayan ve olamayan kişi. Yetkisi olmayan üyeyle aynı yazıyı görür.
  const isRejected = giris === "izin-yok";
  return <Entrance access={access} loginFailed={giris === "hata"} isRejected={isRejected} />;
}
