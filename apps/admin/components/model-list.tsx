// Katalogdaki modeller. Geniş ekranda sütunlar yan yana, telefonda alt alta durur.
import Link from "next/link";

import type { AdminModel } from "@codit/api-client";

import { PROVIDER_TEXT, STATUS_TEXT } from "@/lib/model-text";
import { priceText } from "@/lib/price-text";

import { Field } from "./field";

export function ModelList({ models }: { models: AdminModel[] }) {
  if (models.length === 0) return <p>Katalogda henüz model yok.</p>;
  return (
    // role: Safari, işareti kaldırılmış listeyi ekran okuyucuya liste olarak söylemiyor.
    <ul role="list" className="divide-y rounded-xl border bg-card text-card-foreground">
      {models.map((model) => (
        <li key={model.id} className="grid gap-4 p-4 md:grid-cols-[2fr_5fr]">
          <div className="min-w-0">
            <h2 className="font-medium wrap-anywhere">
              <Link
                href={`/modeller/${model.id}`}
                className="rounded-sm underline-offset-4 outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50"
              >
                {model.display_name}
              </Link>
            </h2>
            <p className="text-sm wrap-anywhere text-muted-foreground">{model.code}</p>
          </div>
          <dl className="grid grid-cols-2 gap-4 text-sm md:grid-cols-[1fr_1fr_2fr_2fr]">
            <Field name="Durum">{STATUS_TEXT[model.status]}</Field>
            <Field name="Sağlayıcı">{PROVIDER_TEXT[model.provider]}</Field>
            <Field name="Fiyat">{priceText(model.current_price)}</Field>
            <Field name="Kurallar">{model.used_in_rules.join(", ") || "Yok"}</Field>
          </dl>
        </li>
      ))}
    </ul>
  );
}
