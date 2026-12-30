// İşlem geçmişinde yöneticiye göre süzme. Seçilen yöneticinin kimliği adreste durur.
import type { AdminAccount, AuditLog } from "@codit/api-client";

import { UUID } from "./request-filters";

// Tanınmayan değer yok sayılır, liste o süzgeç olmadan açılır.
export const readActor = (wanted: string | string[] | undefined) =>
  typeof wanted === "string" && UUID.test(wanted) ? wanted.toLowerCase() : undefined;

// Adı okunamayan ya da hesabını silmiş yöneticinin yerinde kimliğinin başı yazar.
export const actorName = (id: string, names: Map<string, string>) =>
  names.get(id) ?? `Yönetici ${id.slice(0, 8)}`;

type Known = {
  // Şu anki yöneticiler. Okunamadıysa boştur.
  admins: AdminAccount[];
  // Sayfadaki kayıtlar ve onları yapanların adları.
  logs: AuditLog[];
  names: Map<string, string>;
  selfId: string;
  chosen?: string;
};

// Yetkisi kaldırılan kişi yönetici listesinde yoktur, sayfada kaydı varsa o da seçilebilir.
export function actorChoices({ admins, logs, names, selfId, chosen }: Known) {
  const current = admins.flatMap(({ user_id: id, display_name: name }) =>
    id !== null && id !== selfId ? [[id, name] as const] : [],
  );
  const others = [...logs.map((log) => log.actor_user_id), chosen]
    .filter((id) => id != null && id !== selfId)
    .map((id) => [id!, actorName(id!, names)] as const);
  // Aynı kişi ikisinde de varsa listedeki adı kalır.
  const people = new Map([...others, ...current]);
  const sorted = [...people].sort(([, a], [, b]) => a.localeCompare(b, "tr"));
  return [[selfId, "Sen"] as const, ...sorted].map(([key, name]) => ({ key, name }));
}
