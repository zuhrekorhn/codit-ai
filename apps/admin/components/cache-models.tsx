// Modele göre önbellekten okunan metin ve kazanç.
import Link from "next/link";

import type { AdminModel, ModelUsage } from "@codit/api-client";

import { cacheShareText, savingText } from "@/lib/cache-text";
import { tokenCountText } from "@/lib/token-count";

import { Card } from "./card";
import { SimpleRow, SimpleTable } from "./simple-table";

const LINK =
  "rounded-sm font-medium underline-offset-2 outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50";

// catalog null ise modeller okunamadı, adların yerinde kimlik yazar.
type Props = { models: ModelUsage[]; catalog: AdminModel[] | null };

export function CacheModels({ models, catalog }: Props) {
  const known = new Map(catalog?.map((model) => [model.id, model]));
  // Görsel modellerinin ve önbellek sayısı bilinmeyen kayıtların satırı çıkmaz.
  const rows = models
    .filter((row) => row.cacheable_input_tokens > 0)
    .sort((one, other) => other.cacheable_input_tokens - one.cacheable_input_tokens);
  return (
    <Card
      title="Modele göre"
      note="Kazanç, modelin sayfasındaki önbellek fiyatıyla hesaplanır. İndirim oranı modelden modele değişir."
    >
      <SimpleTable
        label="Modele göre önbellek tablosu"
        heads={["Model", "Gönderilen token", "Önbellekten", "Net kazanç"]}
      >
        {rows.map((row) => {
          const model = known.get(row.model_id ?? "");
          return (
            <SimpleRow
              key={row.model_id}
              name={
                model ? (
                  <>
                    <Link href={`/modeller/${model.id}`} className={LINK}>
                      {model.display_name}
                    </Link>
                    {!hasCachePrice(model) && (
                      <p className="text-warning">
                        Önbellek fiyatı girilmemiş, kazanç hesaplanamıyor.
                      </p>
                    )}
                  </>
                ) : (
                  row.model_id
                )
              }
              cells={[
                tokenCountText(row.cacheable_input_tokens),
                cacheShareText(row),
                // Fiyat sonradan silinmişse eski kayıtların kazancı yine yazar.
                row.cache_saving === 0 && model && !hasCachePrice(model)
                  ? "—"
                  : savingText(row.cache_saving),
              ]}
            />
          );
        })}
      </SimpleTable>
    </Card>
  );
}

const hasCachePrice = ({ current_price: price }: AdminModel) => price.cache_read_per_mtok !== null;
