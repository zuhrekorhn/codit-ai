// Denetim kaydını servislerden sayfa sayfa okur. Sunucuda çalışır.
import type { AuditLog } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import type { DateRange } from "./date-range";
import type { ACCOUNT_TOPICS, BILLING_TOPICS, CHAT_TOPICS, MODEL_TOPICS } from "./list-filters";
import { type LoadFailure, loadFailureOf } from "./load-failure";
import { loadMenus, OFFERS_HREF } from "./offers";
import { loadUser } from "./user-account";
import { readOwners } from "./workspace-owners";

const PAGE_SIZE = 50;

type Client = ReturnType<typeof gatewayClient>;
// Her servis kendi kaydını tutar (ADR 0008).
// actor: yalnızca bu yöneticinin yaptıkları.
export type AuditQuery = { range?: DateRange; actor?: string } & (
  | { source: "model"; topic?: (typeof MODEL_TOPICS)[number]["value"] }
  | { source: "billing"; topic?: (typeof BILLING_TOPICS)[number]["value"] }
  | { source: "account"; topic?: (typeof ACCOUNT_TOPICS)[number]["value"] }
  | { source: "chat"; topic?: (typeof CHAT_TOPICS)[number]["value"] }
  | { source: "media-jobs" }
);

type Page = { logs: AuditLog[]; nextCursor: string | null };
// bad-cursor: adresteki imleç bozuk.
type LoadedLogs = ({ status: "ready" } & Page) | { status: LoadFailure | "bad-cursor" };

export async function loadAuditLogs(
  client: Client,
  wanted: AuditQuery,
  cursor?: string,
): Promise<LoadedLogs> {
  const page = { limit: PAGE_SIZE, cursor, actor_user_id: wanted.actor, ...wanted.range };
  try {
    const { data, response } = await readPage(client, wanted, page);
    if (data) return { status: "ready", logs: data.items, nextCursor: data.next_cursor };
    if (response.status === 422) return { status: "bad-cursor" };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("audit_logs_load_failed", error);
    return { status: "unavailable" };
  }
}

type PageQuery = { limit: number; cursor?: string; actor_user_id?: string };

function readPage(client: Client, wanted: AuditQuery, page: PageQuery) {
  if (wanted.source === "account") {
    const query = { ...page, topic: wanted.topic };
    return client.GET("/v1/admin/account/audit-logs", { params: { query } });
  }
  if (wanted.source === "chat") {
    const query = { ...page, topic: wanted.topic };
    return client.GET("/v1/admin/chat/audit-logs", { params: { query } });
  }
  if (wanted.source === "media-jobs") {
    return client.GET("/v1/admin/media-jobs/audit-logs", { params: { query: page } });
  }
  if (wanted.source === "billing") {
    const query = { ...page, topic: wanted.topic };
    return client.GET("/v1/admin/billing/audit-logs", { params: { query } });
  }
  const query = { ...page, topic: wanted.topic };
  return client.GET("/v1/admin/model/audit-logs", { params: { query } });
}

// Kaydın neye ait olduğu. Adı okunamayan hedefin yerinde kimliği yazar.
export type Targets = Map<string, { name: string; href?: string }>;

// Kredi servisinin kayıtlarındaki üyelerin, planların ve ek paketlerin adları.
export async function loadBillingTargets(client: Client, logs: AuditLog[]): Promise<Targets> {
  const hasOffer = logs.some((log) => ["plan", "credit_pack"].includes(log.target_type));
  const [owners, offers] = await Promise.all([
    loadOwners(client, logs),
    hasOffer ? loadOffers(client) : [],
  ]);
  return new Map([...owners, ...offers]);
}

// Hesap servisinin kayıtlarındaki üyelerin adları. Sayfada az sayıda üye olur, tek tek okunur.
export async function loadUserTargets(client: Client, logs: AuditLog[]): Promise<Targets> {
  // Ayar değişikliğinin hedefi bir üye değildir.
  const aboutUsers = logs.filter((log) => log.target_type === "user");
  const ids = [...new Set(aboutUsers.map((log) => log.target_id))];
  const users = await readUsers(client, ids);
  return new Map([...users].map(([id, { display_name: name }]) => [id, { name }]));
}

// İşlemleri yapan yöneticilerin adları. Bakan kişinin yerinde "Sen" yazar, adı okunmaz.
// Hesabını silen herkesin adı aynıdır. Karışmasınlar diye onlarda kısa kimlik kalır.
export async function loadActorNames(
  client: Client,
  logs: AuditLog[],
  selfId: string,
): Promise<Map<string, string>> {
  const ids = new Set(logs.map((log) => log.actor_user_id).filter((id) => id !== null));
  ids.delete(selfId);
  const users = [...(await readUsers(client, [...ids]))];
  return new Map(
    users
      .filter(([, user]) => user.deleted_at === null)
      .map(([id, user]) => [id, user.display_name]),
  );
}

// Okunamayan kişi sonuçta olmaz.
async function readUsers(client: Client, ids: string[]) {
  const found = await Promise.all(ids.map((id) => loadUser(client, id)));
  return new Map(
    found.flatMap((loaded, index) =>
      loaded.status === "ready" ? [[ids[index]!, loaded.user] as const] : [],
    ),
  );
}

async function loadOffers(client: Client): Promise<Targets> {
  const { plans, packs } = await loadMenus(client);
  const offers = [...(plans?.items ?? []), ...(packs?.items ?? [])];
  return new Map(offers.map(({ id, name }) => [id, { name, href: OFFERS_HREF }]));
}

// Kredi kaydında üyenin adı değil çalışma alanının kimliği durur, adını account bilir.
async function loadOwners(client: Client, logs: AuditLog[]): Promise<Targets> {
  const workspaces = logs.filter((log) => log.target_type === "workspace");
  const id = [...new Set(workspaces.map((log) => log.target_id))];
  if (id.length === 0) return new Map();
  const owners = await readOwners(client, id);
  return new Map(
    [...(owners ?? [])].map(([id, { user_id: user, display_name: name }]) => [
      id,
      { name, href: `/kullanicilar/${user}` },
    ]),
  );
}
