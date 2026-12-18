// İstek listesinin süzgeçleri. Form yeni adrese gider, bu yüzden liste baştan başlar.
import type { AdminModel } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { COST_NOTES } from "@/lib/cost-notes";
import { PEOPLE, type RequestFilters, RESULTS } from "@/lib/request-filters";

// rangeParams: seçili tarihler, süzgeç değişince kaybolmasın diye formla birlikte gider.
type Props = {
  href: string;
  filters: RequestFilters;
  rangeParams: Record<string, string>;
  models: AdminModel[];
};

export function RequestFilter({ href, filters, rangeParams, models }: Props) {
  const options = models.map(({ id, display_name: name }) => ({ value: id, name }));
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

const optionsOf = (choices: readonly { key: string; name: string }[]) =>
  choices.map(({ key, name }) => ({ value: key, name }));

type ChoiceProps = {
  name: string;
  label: string;
  all: string;
  value?: string;
  options: { value: string; name: string }[];
};

function Choice({ name, label, all, value = "", options }: ChoiceProps) {
  return (
    <label className="flex min-w-0 flex-col gap-1">
      {label}
      {/* key: süzgeç adresten değişince kutu da yenilenir. */}
      <select
        key={value}
        name={name}
        defaultValue={value}
        className="h-9 max-w-64 rounded-md border border-input bg-card px-3 outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
      >
        <option value="">{all}</option>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.name}
          </option>
        ))}
      </select>
    </label>
  );
}
