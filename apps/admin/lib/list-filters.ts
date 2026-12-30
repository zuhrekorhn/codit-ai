// Kredi hareketlerinin ve işlem geçmişinin süzgeçleri. Adreste dururlar.
import type { CreditEntry } from "@codit/api-client";

import type { DateRange } from "./date-range";

type Query = Record<string, string | string[] | undefined>;

// key adreste, name ekranda, value serviste kullanılır.
export const ENTRY_TYPES = [
  { key: "harcama", name: "Harcama", value: "spend" },
  { key: "verilen", name: "Verilen kredi", value: "grant" },
  { key: "geri-alinan", name: "Geri alınan", value: "revoke" },
  { key: "suresi-dolan", name: "Süresi dolan", value: "expire" },
] as const satisfies { key: string; name: string; value: CreditEntry["type"] }[];

export const MODEL_TOPICS = [
  { key: "modeller", name: "Modeller", value: "models" },
  { key: "fiyatlar", name: "Fiyatlar", value: "prices" },
  { key: "kurallar", name: "Kurallar", value: "rules" },
  { key: "promptlar", name: "Sistem promptları", value: "prompts" },
  { key: "soru-setleri", name: "Soru setleri", value: "evals" },
  { key: "saglayicilar", name: "Sağlayıcılar", value: "providers" },
  { key: "denetim", name: "İçerik denetimi", value: "moderation" },
] as const;

export const BILLING_TOPICS = [
  { key: "krediler", name: "Krediler", value: "credits" },
  { key: "paketler", name: "Paketler", value: "plans" },
  { key: "sinirlar", name: "Sınırlar", value: "limits" },
] as const;

export const ACCOUNT_TOPICS = [
  { key: "uyeler", name: "Üyeler", value: "users" },
  { key: "yoneticiler", name: "Yöneticiler", value: "admins" },
  { key: "ayarlar", name: "Ayarlar", value: "settings" },
  { key: "raporlar", name: "Rapor indirme", value: "reports" },
] as const;

export const CHAT_TOPICS = [
  { key: "sikayetler", name: "Şikâyetler", value: "reports" },
  { key: "ayarlar", name: "Ayarlar", value: "settings" },
] as const;

// Tanınmayan değer yok sayılır, liste o süzgeç olmadan açılır.
export const chosenIn = <T extends { key: string }>(choices: readonly T[], wanted: Query[string]) =>
  choices.find(({ key }) => key === wanted);

export type EntryFilter = { type?: CreditEntry["type"]; range?: DateRange };
