// Panelin ilk adresi. Admin model listesine, giriş yapmamış kişi parola sayfasına gider.
import { redirect } from "next/navigation";

import { loadAdmin } from "@/lib/admin";

import { Entrance } from "./entrance";

export default async function Page({ searchParams }: PageProps<"/">) {
  const { access } = await loadAdmin();
  if (access === "ready") redirect("/modeller");
  const { giris } = await searchParams;
  return <Entrance access={access} loginFailed={giris === "hata"} />;
}
