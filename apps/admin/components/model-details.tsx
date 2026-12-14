// Modelin bütün bilgileri, konularına göre kartlarda.
import type { ReactNode } from "react";

import type { AdminModel } from "@codit/api-client";

import { CHANGE_RULES_FIRST } from "@/lib/change-status";
import { CAPABILITIES, isKnownCapability } from "@/lib/model-form";
import { KIND_TEXT, PROVIDER_TEXT } from "@/lib/model-text";
import { shortPriceText, usdText } from "@/lib/price-text";

import { Tags } from "./tags";

const NUMBER = new Intl.NumberFormat("tr");
const TIME = new Intl.DateTimeFormat("tr", {
  dateStyle: "long",
  timeStyle: "short",
  timeZone: "Europe/Istanbul",
});

export function ModelDetails({ model }: { model: AdminModel }) {
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[1fr_22rem]">
      <div className="grid gap-4">
        <PriceCard price={model.current_price} />
        <Card title={model.kind === "text" ? "Sınırlar ve yetenekler" : "Yetenekler"}>
          {model.kind === "text" && (
            <Figures>
              <Figure name="Bağlam penceresi">{tokens(model.context_window)}</Figure>
              <Figure name="En uzun cevap">{tokens(model.max_output_tokens)}</Figure>
            </Figures>
          )}
          {model.capabilities.length > 0 ? (
            <Tags names={model.capabilities.map(capabilityText)} />
          ) : (
            <p className="text-muted-foreground">Yetenek seçilmemiş.</p>
          )}
        </Card>
      </div>
      <div className="grid gap-4">
        <Card title="Yönlendirme kuralları">
          {model.used_in_rules.length > 0 ? (
            <>
              <Tags names={model.used_in_rules} />
              <p className="text-muted-foreground">{CHANGE_RULES_FIRST}</p>
            </>
          ) : (
            <p className="text-muted-foreground">Hiçbir kuralda kullanılmıyor.</p>
          )}
        </Card>
        <Card title="Bağlantı">
          <dl className="grid gap-3">
            <Row name="Sağlayıcı">{PROVIDER_TEXT[model.provider]}</Row>
            <Row name="Geçit">{model.gateway === "litellm" ? "LiteLLM" : "fal.ai"}</Row>
            <Row name="Geçit adı">{model.gateway_model_name}</Row>
            <Row name="Tür">{KIND_TEXT[model.kind]}</Row>
          </dl>
        </Card>
        <Card title="Geçmiş">
          <dl className="grid gap-3">
            <Row name="Eklenme">{time(model.created_at)}</Row>
            <Row name="Son değişiklik">{time(model.updated_at)}</Row>
            <Row name="İlk açılış">{time(model.activated_at)}</Row>
            {model.deactivated_at && <Row name="Kapanış">{time(model.deactivated_at)}</Row>}
          </dl>
        </Card>
      </div>
    </div>
  );
}

function PriceCard({ price }: { price: AdminModel["current_price"] }) {
  if (price.unit !== null) {
    return (
      <Card title="Fiyat">
        <Figures>
          <Figure name="Birim fiyat">{shortPriceText(price)}</Figure>
        </Figures>
      </Card>
    );
  }
  return (
    <Card title="Fiyat" note="1 milyon token için">
      <Figures>
        <Figure name="Giriş">{usdText(price.input_per_mtok)}</Figure>
        <Figure name="Çıkış">{usdText(price.output_per_mtok)}</Figure>
        <Figure name="Önbellekten okuma">{cachePrice(price.cache_read_per_mtok)}</Figure>
        <Figure name="Önbelleğe yazma">{cachePrice(price.cache_write_per_mtok)}</Figure>
      </Figures>
    </Card>
  );
}

type CardProps = { title: string; note?: string; children: ReactNode };

function Card({ title, note, children }: CardProps) {
  return (
    <section className="flex min-w-0 flex-col gap-4 rounded-xl border bg-card p-5 text-sm text-card-foreground">
      <div>
        <h2 className="text-base font-semibold">{title}</h2>
        {note && <p className="text-muted-foreground">{note}</p>}
      </div>
      {children}
    </section>
  );
}

const Figures = ({ children }: { children: ReactNode }) => (
  <dl className="grid grid-cols-2 gap-x-6 gap-y-4">{children}</dl>
);

function Figure({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-muted-foreground">{name}</dt>
      <dd className="text-lg font-semibold wrap-anywhere tabular-nums">{children}</dd>
    </div>
  );
}

function Row({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="shrink-0 text-muted-foreground">{name}</dt>
      <dd className="text-right wrap-anywhere">{children}</dd>
    </div>
  );
}

function capabilityText(name: string) {
  return isKnownCapability(name) ? CAPABILITIES[name as keyof typeof CAPABILITIES] : name;
}

function cachePrice(amount: number | null) {
  if (amount === null) return <span className="font-normal text-muted-foreground">Yok</span>;
  return usdText(amount);
}

function tokens(count: number | null) {
  return count === null ? "Yok" : `${NUMBER.format(count)} token`;
}

function time(value: string | null) {
  return value ? TIME.format(new Date(value)) : "Henüz açılmadı";
}
