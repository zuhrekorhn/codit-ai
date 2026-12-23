// İstek listesinin süzgeçleri. Form yeni adrese gider, bu yüzden liste baştan başlar.
import type { AdminModel } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { COST_NOTES } from "@/lib/cost-notes";
import { PEOPLE, REAL_MODELS, type RequestFilters, RESULTS } from "@/lib/request-filters";

import { Choice, optionsOf } from "./choice";

// rangeParams: seçili tarihler, süzgeç değişince kaybolmasın diye formla birlikte gider.
type Props = {
  href: string;
  filters: RequestFilters;
  rangeParams: Record<string, string>;
  models: AdminModel[];
};

export function RequestFilter({ href, filters, rangeParams, models }: Props) {
  const options = [
    { value: REAL_MODELS, name: "Gerçek modeller" },
    ...models.map(({ id, display_name: name }) => ({ value: id, name })),
  ];
  // Model adları okunamadıysa seçili model yine listede durur.
  if (filters.model && !options.some(({ value }) => value === filters.model)) {
    options.push({ value: filters.model, name: filters.model });
  }
  return (
    <form action={href} className="flex flex-wrap items-end gap-3 text-sm">
      {Object.entries(rangeParams).map(([name, value]) => (
        <input key={name} type="hidden" name={name} value={value} />
      ))}
      <Choice
        name="sonuc"
        label="Sonuç"
        all="Bütün sonuçlar"
        value={filters.result}
        options={optionsOf(RESULTS)}
      />
      <Choice
        name="model"
        label="Model"
        all="Bütün modeller"
        value={filters.model}
        options={options}
      />
      {filters.run && (
        <Choice
          name="olcum"
          label="Ölçüm"
          all="Bütün ölçümler"
          value={filters.run}
          options={[{ value: filters.run, name: filters.run }]}
        />
      )}
      <Button type="submit" variant="outline">
        Uygula
      </Button>
      {/* Seçili bir süzgeç kapalı bölümde gizli kalmasın diye bölüm açık gelir. */}
      <details
        key={`${filters.person} ${filters.note}`}
        open={!!(filters.person || filters.note)}
        className="basis-full"
      >
        <summary className="w-fit cursor-pointer rounded-sm py-1 text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50">
          Diğer süzgeçler
        </summary>
        <div className="flex flex-wrap gap-3 pt-1">
          <Choice
            name="kisi"
            label="İsteği yapan"
            all="Herkes"
            value={filters.person}
            options={optionsOf(PEOPLE)}
          />
          <Choice
            name="not"
            label="Tutar notu"
            all="Bütün tutarlar"
            value={filters.note}
            options={optionsOf(COST_NOTES)}
          />
        </div>
      </details>
    </form>
  );
}
