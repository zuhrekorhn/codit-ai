// Panelin yöneticilerini servisten okur. Sunucuda çalışır.
import type { AdminAccount } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import { type LoadFailure, loadFailureOf } from "./load-failure";

type LoadedAdmins = { status: "ready"; admins: AdminAccount[] } | { status: LoadFailure };

export async function loadAdmins(client: ReturnType<typeof gatewayClient>): Promise<LoadedAdmins> {
  try {
    const { data, response } = await client.GET("/v1/admin/account/admins");
    if (data) return { status: "ready", admins: data.items };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("admins_load_failed", error);
    return { status: "unavailable" };
  }
}
