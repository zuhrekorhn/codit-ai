// Her sayfa veri okumadan önce bunu kendisi çağırır. Kontrol ortak çerçevede (layout) durmaz,
// çünkü Next sayfalar arasında gezerken çerçeveyi yeniden çalıştırmaz.
import { cookies } from "next/headers";

import { accessOf } from "./access";
import { getSession } from "./bff";

export async function loadAccess() {
  const { accessToken } = await getSession(await cookies());
  return accessOf(accessToken);
}
