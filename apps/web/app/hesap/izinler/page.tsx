// İzinler sayfası. Zorunlu onayı eksik olan kullanıcı da açabilir, izin her zaman geri alınabilmeli.
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { Home } from "@/app/home";
import { loadConsents } from "@/lib/profile";
import { getSession } from "@/lib/session";

import { Permissions } from "./permissions";

export default async function Page({ searchParams }: PageProps<"/hesap/izinler">) {
  const { accessToken } = await getSession(await cookies());
  if (!accessToken) redirect("/");
  const { kaydedildi, izin } = await searchParams;

  const records = await loadConsents(accessToken);
  if (!records) {
    return (
      <Home visitor={{ status: "unavailable" }} loginFailed={false} retryHref="/hesap/izinler" />
    );
  }
  return (
    <Permissions
      records={records}
      savedType={typeof kaydedildi === "string" ? kaydedildi : undefined}
      saveFailed={izin === "hata"}
    />
  );
}
