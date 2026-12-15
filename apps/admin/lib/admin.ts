// Her sayfa veri okumadan önce bunu kendisi çağırır. Kontrol ortak çerçevede (layout) durmaz,
// çünkü Next sayfalar arasında gezerken çerçeveyi yeniden çalıştırmaz.
import { cookies } from "next/headers";

import { type Access, accessOf, userIdOf } from "./access";
import { gatewayClient, getSession } from "./bff";

// Servislere ulaşan istemci yalnızca admin'e verilir. Kontrolü atlayan sayfa veri okuyamaz.
type Admin =
  | { access: "ready"; client: ReturnType<typeof gatewayClient>; userId: string }
  | { access: Exclude<Access, "ready"> };

export async function loadAdmin(): Promise<Admin> {
  const { accessToken } = await getSession(await cookies());
  const access = accessOf(accessToken);
  // Token'ı olmayan ziyaretçi "anonymous" olarak ayrıldı.
  if (access !== "ready") return { access };
  return { access, client: gatewayClient(accessToken!), userId: userIdOf(accessToken!) };
}
