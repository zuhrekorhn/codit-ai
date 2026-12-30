// Denetim kaydının satırlarını okunacak cümlelere çevirir.
import type { AdminModel, AuditLog, PriceAmounts } from "@codit/api-client";

import { BLOCK_REASONS, type BlockReason } from "./block-user";
import { rateText } from "./credit-rate";
import { creditText } from "./credit-text";
import { FIELD_TEXT } from "./field-text";
import { type Level, LEVEL_TEXT } from "./moderation-text";
import { CAPABILITIES, isKnownCapability } from "./model-form";
import { type ImageOption, optionText } from "./image-options";
import { effortText, KIND_TEXT, NO_EFFORT, PROVIDER_TEXT, STATUS_TEXT } from "./model-text";
import { priceText, usdText } from "./price-text";
import { dayText, timeText } from "./time-text";

const TOPIC_UPDATED = "moderation_topic.updated";

const ACTIONS: Record<string, string> = {
  "model.created": "Model eklendi",
  "model.updated": "Model düzenlendi",
  "model.activated": "Model açıldı",
  "model.deactivated": "Model kapatıldı",
  "model.image_options_changed": "Boyut tablosu değişti",
  "provider.key_saved": "Sağlayıcının anahtarı kaydedildi",
  "provider.key_renamed": "Anahtarın adı değişti",
  "provider.key_opened": "Anahtar açıldı",
  "provider.key_closed": "Anahtar kapatıldı",
  "provider.key_removed": "Sağlayıcının anahtarı silindi",
  "provider.key_model_opened": "Model bir anahtarda açıldı",
  "provider.key_model_closed": "Model bir anahtarda kapatıldı",
  "provider.key_change_failed": "Anahtar değişikliği tamamlanamadı",
  "model.price_created": "Fiyat eklendi",
  "model.price_deleted": "Planlanan fiyat silindi",
  "model.price_rejected": "Listedeki fiyat reddedildi",
  [TOPIC_UPDATED]: "Denetim ayarı değişti",
  "routing_rule.created": "Kural eklendi",
  "routing_rule.updated": "Kural değişti",
  "routing_rule.deleted": "Kural silindi",
  "user.blocked": "Üye engellendi",
  "user.unblocked": "Üyenin engeli kaldırıldı",
  "user.admin_added": "Yönetici eklendi",
  "user.admin_removed": "Yönetici yetkisi kaldırıldı",
  "user.admin_phone_reset": "Yöneticinin telefonu sıfırlandı",
  "user.admin_change_failed": "Yönetici işlemi tamamlanamadı",
  "trial_settings.updated": "Misafir ayarı değişti",
  "signup_settings.updated": "Üyelik ayarı değişti",
  "user_report.downloaded": "Kullanıcı raporu indirildi",
  "report.reviewed": "Şikâyete bakıldı",
  "guest_settings.updated": "Misafirin mesaj sınırı değişti",
  "upload_settings.updated": "Saatlik yükleme sınırı değişti",
  "credit.granted": "Kredi verildi",
  "credit.revoked": "Kredi geri alındı",
  "plan.created": "Plan eklendi",
  "plan.updated": "Plan değişti",
  "credit_pack.created": "Ek paket eklendi",
  "credit_pack.updated": "Ek paket değişti",
  "credit_rate.updated": "Kredi oranı değişti",
  "welcome_credit.updated": "Hoş geldin kredisi değişti",
  "spending_limits.updated": "Günlük harcama sınırları değişti",
  "system_prompt.created": "Sistem promptu sürümü eklendi",
  "system_prompt.eval_noted": "Soru seti sonucu yazıldı",
  "system_prompt.published": "Sistem promptu yayına alındı",
  "eval_run.started": "Soru seti başlatıldı",
  "eval_run.cancelled": "Soru seti durduruldu",
  "eval_reading.started": "Cevap okuması başlatıldı",
  "eval_reading.finished": "Cevap okuması bitirildi",
};

// Yarıda kalan yönetici işleminin kaydındaki değerler.
const ADMIN_CHANGES: Record<string, string> = {
  "user.admin_added": "Yönetici ekleme",
  "user.admin_removed": "Yetki kaldırma",
  "user.admin_phone_reset": "Telefon sıfırlama",
};
const ADMIN_OUTCOMES: Record<string, string> = {
  not_changed: "Yarıda kaldı, yeniden denenebilir",
  unknown: "Bilinmiyor, Yöneticiler sayfasına bak",
};

// Panelin tanımadığı işlem kaybolmaz, servisteki adıyla görünür.
export const actionText = (action: string) => ACTIONS[action] ?? action;

type Format = (value: never, nameOf: NameOf, rate: number | null) => string;
// Modelin kimliğinden adını bulur.
export type NameOf = (modelId: string) => string;

const NUMBER = new Intl.NumberFormat("tr");
const asWritten = (value: unknown) => (typeof value === "string" ? value : JSON.stringify(value));
const countText = (count: number) => NUMBER.format(count);
const modelName: Format = (id: string, nameOf) => nameOf(id);

// Alanlar ekranda bu sırayla görünür.
// empty: düzenlemede boş değerin yerine yazılır, verilmezse "Yok" yazar.
const FIELDS: Record<string, { label: string; format: Format; empty?: string }> = {
  display_name: { label: FIELD_TEXT.display_name.label, format: asWritten },
  code: { label: FIELD_TEXT.code.label, format: asWritten },
  status: { label: "Durum", format: (value: AdminModel["status"]) => STATUS_TEXT[value] },
  closed_with_provider: {
    label: "Sağlayıcısıyla birlikte kapatıldı",
    format: (value: boolean) => (value ? "Evet" : "Hayır"),
  },
  kind: { label: "Tür", format: (value: AdminModel["kind"]) => KIND_TEXT[value] },
  provider: {
    label: FIELD_TEXT.provider.label,
    format: (value: AdminModel["provider"]) => PROVIDER_TEXT[value],
  },
  key_name: { label: "Anahtarın adı", format: asWritten },
  model_name: { label: "Model", format: asWritten },
  gateway: { label: "Geçit", format: asWritten },
  gateway_model_name: { label: FIELD_TEXT.gateway_model_name.label, format: asWritten },
  context_window: {
    label: FIELD_TEXT.context_window.label,
    format: (count: number) => NUMBER.format(count),
  },
  max_output_tokens: {
    label: FIELD_TEXT.max_output_tokens.label,
    format: (count: number) => NUMBER.format(count),
  },
  reasoning_effort: {
    label: FIELD_TEXT.reasoning_effort.label,
    format: effortText,
    empty: NO_EFFORT,
  },
  capabilities: { label: "Yetenekler", format: capabilitiesText },
  image_options: { label: "Boyut tablosu", format: imageOptionsText },
  price: { label: "Fiyat", format: (value: PriceAmounts) => priceText(value) },
  valid_from: { label: "Başlangıç", format: timeText },
  input_per_mtok: { label: FIELD_TEXT.input_per_mtok.label, format: usdText },
  output_per_mtok: { label: FIELD_TEXT.output_per_mtok.label, format: usdText },
  cache_read_per_mtok: { label: FIELD_TEXT.cache_read_per_mtok.label, format: usdText },
  cache_write_per_mtok: { label: FIELD_TEXT.cache_write_per_mtok.label, format: usdText },
  web_search_per_call: { label: FIELD_TEXT.web_search_per_call.label, format: usdText },
  long_above_tokens: {
    label: FIELD_TEXT.long_above_tokens.label,
    format: (count: number) => NUMBER.format(count),
  },
  long_input_per_mtok: { label: FIELD_TEXT.long_input_per_mtok.label, format: usdText },
  long_output_per_mtok: { label: FIELD_TEXT.long_output_per_mtok.label, format: usdText },
  long_cache_read_per_mtok: { label: FIELD_TEXT.long_cache_read_per_mtok.label, format: usdText },
  long_cache_write_per_mtok: { label: FIELD_TEXT.long_cache_write_per_mtok.label, format: usdText },
  primary_model_id: { label: "Model", format: modelName },
  fallback_model_id: { label: "Yedek model", format: modelName },
  is_enabled: {
    label: "Yeni üyeye veriliyor",
    format: (value: boolean) => (value ? "Evet" : "Hayır"),
  },
  level: { label: "Hassasiyet", format: (level: Level) => LEVEL_TEXT[level] ?? level },
  amount_millicredits: { label: "Miktar", format: amountText },
  name: { label: "Ad", format: asWritten },
  price_usd_cents: { label: "Fiyat", format: (cents: number) => usdText(cents * 1_000_000) },
  millicredits: { label: "Kredi", format: amountText },
  features: {
    label: "Görsel dahil",
    format: (names: string[]) => (names.includes("image") ? "Evet" : "Hayır"),
  },
  is_active: { label: "Satışa açık", format: (value: boolean) => (value ? "Evet" : "Hayır") },
  credits_per_usd: { label: "Oran", format: rateText },
  expires_at: { label: "Son kullanma", format: timeText },
  total_limit_cost: { label: "Genel sınır", format: usdText },
  free_limit_cost: { label: "Ücretsiz kullanım sınırı", format: usdText },
  free_workspace_limit_cost: { label: "Üye başına ücretsiz sınır", format: usdText },
  max_open_answers: { label: "Bir üyenin aynı anda alabileceği cevap", format: countText },
  workspace_share_percent: {
    label: "Bir üyenin genel sınırdan günlük payı",
    format: (percent: number) => `%${percent}`,
  },
  open_to: {
    label: "Kimler üye olabilir",
    format: (value: string) => (value === "domains" ? "Belirli alan adları" : "Herkes"),
  },
  domains: {
    label: "Alan adları",
    format: (names: string[]) => names.join(", ") || "yok",
  },
  is_open: { label: "Misafir sohbeti", format: (value: boolean) => (value ? "Açık" : "Kapalı") },
  messages_per_device: { label: "Bir cihazın günlük mesajı", format: countText },
  messages_per_ip: { label: "Bir IP adresinin günlük mesajı", format: countText },
  daily_cap: { label: "Bütün misafirlerin günlük mesajı", format: countText },
  max_characters: { label: "Bir mesajda en fazla karakter", format: countText },
  images_per_hour: { label: "Bir saatte en fazla görsel", format: countText },
  note: { label: "Not", format: asWritten },
  eval_note: { label: "Soru seti sonucu", format: asWritten },
  version: { label: "Yayındaki sürüm", format: asWritten },
  model_id: { label: "Model", format: modelName },
  eval_set: { label: "Set", format: asWritten },
  system_prompt_version: { label: "Sistem promptu", format: asWritten },
  reason: {
    label: "Neden",
    format: (reason: BlockReason) => BLOCK_REASONS[reason] ?? reason,
  },
  change: { label: "İşlem", format: (name: string) => ADMIN_CHANGES[name] ?? name },
  outcome: { label: "Sonuç", format: (name: string) => ADMIN_OUTCOMES[name] ?? name },
  from: { label: "İlk gün", format: dayText },
  to: { label: "Son gün", format: dayText },
  max_cost: { label: "Üst sınır", format: usdText },
  decision_count: { label: "Karar sayısı", format: asWritten },
};

// Bu alanın adı hoş geldin kredisinin kaydında da geçiyor, orada başka bir şey anlatıyor.
const TOPIC_SWITCH: (typeof FIELDS)[string] = {
  label: "Denetim",
  format: (value: boolean) => (value ? "Açık" : "Kapalı"),
};

// Ekranda işe yaramayan alanlar. Okunan sınavlar okumanın sayfasından açılır.
const HIDDEN = ["price_id", "grant_id", "baseline_run_id", "challenger_run_id"];

// before ya da after yoksa alan o tarafta boştur.
export type Change = { label: string; before?: string; after?: string };

type Values = Pick<AuditLog, "before" | "after"> & { action?: string };

// İki fiyatın farklı olan tutarları. Boş tutarın yerinde "Yok" yazar.
export function priceDifference(old: PriceAmounts, now: PriceAmounts) {
  const [before, after]: Record<string, unknown>[] = [{}, {}];
  for (const name of Object.keys(now) as (keyof PriceAmounts)[]) {
    if ((old[name] ?? null) === (now[name] ?? null)) continue;
    before![name] = old[name];
    after![name] = now[name];
  }
  return changesOf({ before: before!, after: after! }, String);
}

// rate: 1 dolar kaç kredi. Okunamadıysa ya da kayıtta kredi yoksa null.
export function changesOf(
  { before, after, action }: Values,
  nameOf: NameOf,
  rate: number | null = null,
): Change[] {
  // Düzenlemede boş değer de bilgidir: yedek model kaldırılmış olabilir.
  const isUpdate = before !== null && after !== null;
  const isTopic = action === TOPIC_UPDATED;
  const changed = new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})]);
  // Denetim kaydı değişmeyen alanı da taşıyor. Üstü çizili "Düşük"ün yanında yine "Düşük" yazmasın.
  if (isTopic) {
    for (const name of [...changed]) if (before?.[name] === after?.[name]) changed.delete(name);
  }
  const known = Object.keys(FIELDS).filter((name) => changed.has(name));
  const unknown = [...changed].filter((name) => !(name in FIELDS) && !HIDDEN.includes(name));
  return [...known, ...unknown]
    .map((name) => {
      const field = isTopic && name === "is_enabled" ? TOPIC_SWITCH : FIELDS[name];
      const { label, format, empty = "Yok" } = field ?? { label: name, format: asWritten };
      const text = (values: AuditLog["before"]) => {
        const value = values?.[name];
        if (value != null) return format(value as never, nameOf, rate);
        return isUpdate ? empty : undefined;
      };
      return { label, before: text(before), after: text(after) };
    })
    .filter((change) => change.before !== undefined || change.after !== undefined);
}

// Eski kayıttaki kredi de bugünkü oranla yazılır. Doları hiç değişmez, bu yüzden yanında durur.
function amountText(millicredits: number, _: NameOf, rate: number | null) {
  const usd = usdText(millicredits * 100);
  return rate === null ? `${usd} değerinde` : `${creditText(millicredits, rate)} (${usd})`;
}

function capabilitiesText(names: string[]) {
  if (names.length === 0) return "yok";
  return names
    .map((name) => (isKnownCapability(name) ? CAPABILITIES[name as never] : name))
    .join(", ");
}

// Örneğin "Kare, düşük kalite: 1024 × 1024, 272 token, ölçüldü".
function imageOptionsText(rows: ImageOption[]) {
  if (rows.length === 0) return "boş";
  return rows
    .map((row) => {
      const tokens =
        row.expected_output_tokens === null
          ? "token yok"
          : `${NUMBER.format(row.expected_output_tokens)} token`;
      const measured = row.measured ? "ölçüldü" : "tahmin";
      return `${optionText(row)}: ${row.width} × ${row.height}, ${tokens}, ${measured}`;
    })
    .join("; ");
}
