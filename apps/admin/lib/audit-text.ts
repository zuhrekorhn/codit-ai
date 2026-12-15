// Denetim kaydının satırlarını okunacak cümlelere çevirir.
import type { AdminModel, AuditLog, PriceAmounts } from "@codit/api-client";

import { CAPABILITIES, isKnownCapability } from "./model-form";
import { KIND_TEXT, PROVIDER_TEXT, STATUS_TEXT } from "./model-text";
import { priceText, usdText } from "./price-text";
import { timeText } from "./time-text";

const ACTIONS: Record<string, string> = {
  "model.created": "Model eklendi",
  "model.updated": "Model düzenlendi",
  "model.activated": "Model açıldı",
  "model.deactivated": "Model kapatıldı",
  "model.price_created": "Fiyat eklendi",
  "model.price_deleted": "Planlanan fiyat silindi",
  "routing_rule.created": "Kural eklendi",
  "routing_rule.updated": "Kural değişti",
  "routing_rule.deleted": "Kural silindi",
};

// Panelin tanımadığı işlem kaybolmaz, servisteki adıyla görünür.
export const actionText = (action: string) => ACTIONS[action] ?? action;

type Format = (value: never, nameOf: NameOf) => string;
// Modelin kimliğinden adını bulur.
export type NameOf = (modelId: string) => string;

const NUMBER = new Intl.NumberFormat("tr");
const asWritten = (value: unknown) => (typeof value === "string" ? value : JSON.stringify(value));
const modelName: Format = (id: string, nameOf) => nameOf(id);

// Alanlar ekranda bu sırayla görünür.
const FIELDS: Record<string, { label: string; format: Format }> = {
  display_name: { label: "Görünen ad", format: asWritten },
  code: { label: "Kod", format: asWritten },
  status: { label: "Durum", format: (value: AdminModel["status"]) => STATUS_TEXT[value] },
  kind: { label: "Tür", format: (value: AdminModel["kind"]) => KIND_TEXT[value] },
  provider: {
    label: "Sağlayıcı",
    format: (value: AdminModel["provider"]) => PROVIDER_TEXT[value],
  },
  gateway: { label: "Geçit", format: asWritten },
  gateway_model_name: { label: "Geçit adı", format: asWritten },
  context_window: { label: "Bağlam penceresi", format: (count: number) => NUMBER.format(count) },
  max_output_tokens: { label: "En uzun cevap", format: (count: number) => NUMBER.format(count) },
  capabilities: { label: "Yetenekler", format: capabilitiesText },
  price: { label: "Fiyat", format: (value: PriceAmounts) => priceText(value) },
  valid_from: { label: "Başlangıç", format: timeText },
  input_per_mtok: { label: "Giriş", format: usdText },
  output_per_mtok: { label: "Çıkış", format: usdText },
  cache_read_per_mtok: { label: "Önbellekten okuma", format: usdText },
  cache_write_per_mtok: { label: "Önbelleğe yazma", format: usdText },
  primary_model_id: { label: "Model", format: modelName },
  fallback_model_id: { label: "Yedek model", format: modelName },
};

// Ekranda işe yaramayan alanlar.
const HIDDEN = ["price_id"];

// before ya da after yoksa alan o tarafta boştur.
export type Change = { label: string; before?: string; after?: string };

export function changesOf({ before, after }: AuditLog, nameOf: NameOf): Change[] {
  // Düzenlemede boş değer de bilgidir: yedek model kaldırılmış olabilir.
  const isUpdate = before !== null && after !== null;
  const changed = new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})]);
  const known = Object.keys(FIELDS).filter((name) => changed.has(name));
  const unknown = [...changed].filter((name) => !(name in FIELDS) && !HIDDEN.includes(name));
  return [...known, ...unknown]
    .map((name) => {
      const { label, format } = FIELDS[name] ?? { label: name, format: asWritten };
      const text = (values: AuditLog["before"]) => {
        const value = values?.[name];
        if (value != null) return format(value as never, nameOf);
        return isUpdate ? "Yok" : undefined;
      };
      return { label, before: text(before), after: text(after) };
    })
    .filter((change) => change.before !== undefined || change.after !== undefined);
}

function capabilitiesText(names: string[]) {
  if (names.length === 0) return "yok";
  return names
    .map((name) => (isKnownCapability(name) ? CAPABILITIES[name as never] : name))
    .join(", ");
}
