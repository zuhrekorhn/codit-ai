// Modelin bütün bilgileri.
import type { AdminModel } from "@codit/api-client";

import { KIND_TEXT, PROVIDER_TEXT, STATUS_TEXT } from "@/lib/model-text";
import { priceText, usdText } from "@/lib/price-text";

import { Field } from "./field";

const NUMBER = new Intl.NumberFormat("tr");
const TIME = new Intl.DateTimeFormat("tr", {
  dateStyle: "long",
  timeStyle: "short",
  timeZone: "Europe/Istanbul",
});

export function ModelDetails({ model }: { model: AdminModel }) {
  const { current_price: price } = model;
  return (
    <dl className="grid grid-cols-2 gap-4 rounded-xl border bg-card p-4 text-sm text-card-foreground lg:grid-cols-3">
      <Field name="Durum">{STATUS_TEXT[model.status]}</Field>
      <Field name="Kurallar">{model.used_in_rules.join(", ") || "Yok"}</Field>
      <Field name="Fiyat">{priceText(price)}</Field>
      {model.kind === "text" && (
        <>
          <Field name="Önbellekten okuma">{cachePrice(price.cache_read_per_mtok)}</Field>
          <Field name="Önbelleğe yazma">{cachePrice(price.cache_write_per_mtok)}</Field>
          <Field name="Bağlam penceresi">{tokens(model.context_window)}</Field>
          <Field name="En uzun cevap">{tokens(model.max_output_tokens)}</Field>
        </>
      )}
      <Field name="Yetenekler">{model.capabilities.join(", ") || "Yok"}</Field>
      <Field name="Tür">{KIND_TEXT[model.kind]}</Field>
      <Field name="Sağlayıcı">{PROVIDER_TEXT[model.provider]}</Field>
      <Field name="Kod">{model.code}</Field>
      <Field name="Geçit">{model.gateway === "litellm" ? "LiteLLM" : "fal.ai"}</Field>
      <Field name="Geçit adı">{model.gateway_model_name}</Field>
      <Field name="Eklenme">{time(model.created_at)}</Field>
      <Field name="Son değişiklik">{time(model.updated_at)}</Field>
      <Field name="İlk açılış">{time(model.activated_at)}</Field>
      {model.deactivated_at && <Field name="Kapanış">{time(model.deactivated_at)}</Field>}
    </dl>
  );
}

function cachePrice(amount: number | null) {
  return amount === null ? "Yok" : `${usdText(amount)} (1 milyon token)`;
}

function tokens(count: number | null) {
  return count === null ? "Yok" : `${NUMBER.format(count)} token`;
}

function time(value: string | null) {
  return value ? TIME.format(new Date(value)) : "Henüz açılmadı";
}
