// Hesap silme sayfası. Onay vermemiş kullanıcı da açabilir.
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { getSession } from "@/lib/bff";
import { loadVisitor } from "@/lib/profile";

import { DeleteAccount, type Notice } from "./delete-account";

export default async function Page({ searchParams }: PageProps<"/hesap/sil">) {
  const { accessToken } = await getSession(await cookies());
  const { giris, silme } = await searchParams;

  const visitor = await loadVisitor(accessToken);
  if (visitor.status !== "ready" && visitor.status !== "consent") redirect("/");

  let notice: Notice = null;
  if (silme === "hata") notice = "delete_failed";
  else if (silme === "son-yonetici") notice = "last_admin";
  else if (giris === "hata") notice = "login_failed";
  else if (giris === "tamam") notice = "verified";
  return <DeleteAccount name={visitor.name} notice={notice} />;
}
