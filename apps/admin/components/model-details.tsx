// Modelin bütün bilgileri, konularına göre kartlarda.
import Link from "next/link";
import type { ReactNode } from "react";

import type { AdminModel, Price } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { CHANGE_RULES_FIRST } from "@/lib/change-status";
import { FIELD_TEXT, IMAGE_PRICE_NOTE, TOKEN_PRICE_NOTE } from "@/lib/field-text";
import { CAPABILITIES, isKnownCapability } from "@/lib/model-form";
import { effortText, KIND_TEXT, PROVIDER_TEXT } from "@/lib/model-text";
import { longPriceText, shortPriceText, usdText } from "@/lib/price-text";
import { ruleName } from "@/lib/rule-text";
import { thinkingNote } from "@/lib/thinking-text";
import { timeText } from "@/lib/time-text";

import { Card } from "./card";
import { ImageOptionsCard } from "./image-options-card";
import { PriceHistory } from "./price-history";
import { Tags } from "./tags";

const NUMBER = new Intl.NumberFormat("tr");

type Props = { model: AdminModel; prices: Price[] | null };

export function ModelDetails({ model, prices }: Props) {
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[1fr_22rem]">
      <div className="grid gap-4">
        <PriceCard model={model} />
        {/* fal görseli görsel başına ücretlendirir, tutarı tablodan hesaplanmaz. */}
        {model.kind === "image" && model.gateway === "litellm" && (
          <ImageOptionsCard model={model} />
        )}
        <PriceHistory prices={prices} />
        <Card title={model.kind === "text" ? "Sınırlar ve yetenekler" : "Yetenekler"}>
          {model.kind === "text" && (
            <Figures>
              <Figure name={FIELD_TEXT.context_window.label}>{tokens(model.context_window)}</Figure>
              <Figure name={FIELD_TEXT.max_output_tokens.label}>
                {tokens(model.max_output_tokens)}
              </Figure>
              <Figure name={FIELD_TEXT.reasoning_effort.label}>
                {effortText(model.reasoning_effort)}
              </Figure>
              {model.thinking && (
                <Figure name="Bir cevapta ortalama düşünme">
                  {model.thinking.average_tokens === null
                    ? "Henüz bilinmiyor"
                    : tokens(model.thinking.average_tokens)}
                </Figure>
              )}
            </Figures>
          )}
          {model.thinking && (
            <p className="text-muted-foreground">{thinkingNote(model.thinking)}</p>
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
              <Tags names={model.used_in_rules.map(ruleName)} />
              <p className="text-muted-foreground">{CHANGE_RULES_FIRST}</p>
              <Link href="/kurallar" className="underline">
                Kurallara git
              </Link>
            </>
          ) : (
            <p className="text-muted-foreground">Hiçbir kuralda kullanılmıyor.</p>
          )}
        </Card>
        <Card title="Bağlantı">
          <dl className="grid gap-3">
            <Row name={FIELD_TEXT.provider.label}>{PROVIDER_TEXT[model.provider]}</Row>
            <Row name="Geçit">{model.gateway === "litellm" ? "LiteLLM" : "fal.ai"}</Row>
            <Row name={FIELD_TEXT.gateway_model_name.label}>{model.gateway_model_name}</Row>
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

function PriceCard({ model }: { model: AdminModel }) {
  const price = model.current_price;
  if (price.unit !== null) {
    return (
      <Card title="Fiyat">
        <Figures>
          <Figure name="Birim fiyat">{shortPriceText(price)}</Figure>
        </Figures>
      </Card>
    );
  }
  // Görselin token fiyatında önbellek ve uzun giriş fiyatı yoktur.
  const isText = model.kind === "text";
  return (
    <Card
      title="Fiyat"
      note={isText ? TOKEN_PRICE_NOTE : IMAGE_PRICE_NOTE}
      action={
        <Button asChild variant="outline" size="sm">
          <Link href={`/modeller/${model.id}/yeni-fiyat`}>Yeni fiyat</Link>
        </Button>
      }
    >
      <Figures>
        <Figure name={FIELD_TEXT.input_per_mtok.label}>{usdText(price.input_per_mtok)}</Figure>
        <Figure name={FIELD_TEXT.output_per_mtok.label}>{usdText(price.output_per_mtok)}</Figure>
        {isText && (
          <>
            <Figure name={FIELD_TEXT.cache_read_per_mtok.label}>
              {cachePrice(price.cache_read_per_mtok)}
            </Figure>
            <Figure name={FIELD_TEXT.cache_write_per_mtok.label}>
              {cachePrice(price.cache_write_per_mtok)}
            </Figure>
            <Figure name={FIELD_TEXT.web_search_per_call.label}>
              {price.web_search_per_call == null
                ? "Fiyatı girilmedi"
                : `${usdText(price.web_search_per_call)} (arama başına)`}
            </Figure>
          </>
        )}
      </Figures>
      {isText && (
        <p className="text-muted-foreground">
          {longPriceText(price) ?? "Uzun girişte zam tanımlı değil."}
        </p>
      )}
    </Card>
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
  return value ? timeText(value) : "Henüz açılmadı";
}
