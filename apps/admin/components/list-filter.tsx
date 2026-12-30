// Tarih seçici ve istenirse açılır kutular. Seçim adreste durur, bu yüzden liste baştan başlar.
import { Alert } from "@codit/ui/components/alert";
import { Button } from "@codit/ui/components/button";

import { type ChosenRange, rangeParams, typedRange } from "@/lib/date-range";

import { Choice, optionsOf } from "./choice";
import { RangePicker } from "./range-picker";

type Props = {
  href: string;
  hash?: string;
  // Adresin tamamı. Uygun olmayan tarihler de kutularında kalır.
  query: Record<string, string | string[] | undefined>;
  today: string;
  // null: tarih seçilmedi, bütün kayıtlar listeleniyor.
  chosen: ChosenRange | { error: string } | null;
  // Verilmezse yalnızca tarih seçilir.
  choices?: {
    name: string;
    label: string;
    all: string;
    value?: string;
    options: readonly { key: string; name: string }[];
  }[];
  // Süzgeç olmayan ama adreste kalması gerekenler, ör. seçili sekme.
  kept?: Record<string, string>;
};

export function ListFilter({
  href,
  hash = "",
  query,
  today,
  chosen,
  choices = [],
  kept = {},
}: Props) {
  const range = chosen && "range" in chosen ? chosen : null;
  const dates = range ? rangeParams(range) : {};
  const picked = Object.fromEntries(
    choices.flatMap(({ name, value }) => (value ? [[name, value]] : [])),
  );
  return (
    <div className="flex flex-col gap-3">
      <RangePicker
        href={href}
        hash={hash}
        preset={range?.preset ?? null}
        typed={range?.range ?? typedRange(query)}
        today={today}
        kept={{ ...kept, ...picked }}
        all={{ name: "Hepsi", isChosen: chosen === null }}
      />
      {choices.length > 0 && (
        <form action={`${href}${hash}`} className="flex flex-wrap items-end gap-3 text-sm">
          {Object.entries({ ...kept, ...dates }).map(([name, value]) => (
            <input key={name} type="hidden" name={name} value={value} />
          ))}
          {choices.map((choice) => (
            <Choice key={choice.name} {...choice} options={optionsOf(choice.options)} />
          ))}
          <Button type="submit" variant="outline">
            Uygula
          </Button>
        </form>
      )}
      {chosen && "error" in chosen && <Alert>{chosen.error}</Alert>}
    </div>
  );
}
