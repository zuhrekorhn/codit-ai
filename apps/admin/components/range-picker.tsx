// Raporun tarih aralığı: hazır aralıklar ve elle yazılan tarihler. Seçim adreste durur,
// bu yüzden sayfa yenilenince ya da bağlantısı paylaşılınca kaybolmaz.
import Link from "next/link";

import { Button } from "@codit/ui/components/button";

import { addressOf } from "@/lib/address";
import { type DateRange, type Preset, PRESETS } from "@/lib/date-range";

// preset null ise elle yazılan tarihler seçilidir. typed, o kutularda duracak tarihlerdir.
// kept, tarih değişince de adreste kalacak süzgeçlerdir.
type Props = {
  href: string;
  preset: Preset | null;
  typed: Partial<DateRange>;
  today: string;
  kept?: Record<string, string>;
  // Tarih seçilmeden de açılan listelerde ilk seçenektir.
  all?: { name: string; isChosen: boolean };
  // Seçimden sonra sayfanın gidileceği bölüm, ör. "#hareketler".
  hash?: string;
};

export function RangePicker({ href, preset, typed, today, kept = {}, all, hash = "" }: Props) {
  const links: { name: string; params: Record<string, string>; isChosen: boolean }[] = PRESETS.map(
    ({ key, name }) => ({
      name,
      params: { aralik: key, ...kept },
      isChosen: key === preset,
    }),
  );
  if (all) links.unshift({ ...all, params: kept });
  return (
    <div className="flex flex-wrap items-start gap-3">
      <nav aria-label="Tarih aralığı" className="flex flex-wrap rounded-md bg-muted p-1">
        {links.map(({ name, params, isChosen }) => (
          <Link
            key={name}
            href={`${addressOf(href, params)}${hash}`}
            aria-current={isChosen ? "true" : undefined}
            className="rounded-sm px-3 py-1 text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-[current=true]:bg-card aria-[current=true]:font-medium aria-[current=true]:text-foreground aria-[current=true]:shadow-xs"
          >
            {name}
          </Link>
        ))}
      </nav>
      {/* key: hazır bir aralığa dönülünce kutu kapanır ve tarihler yenilenir. */}
      <details
        key={all?.isChosen ? "hepsi" : (preset ?? "ozel")}
        open={preset === null && !all?.isChosen}
        className="text-sm"
      >
        <summary className="w-fit cursor-pointer rounded-sm py-2 text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50">
          Özel tarih
        </summary>
        <form action={`${href}${hash}`} className="flex flex-wrap items-end gap-3 pt-1">
          {Object.entries(kept).map(([name, value]) => (
            <input key={name} type="hidden" name={name} value={value} />
          ))}
          <DayField name="baslangic" label="Başlangıç" value={typed.from} max={today} />
          <DayField name="bitis" label="Bitiş" value={typed.to} max={today} />
          <Button type="submit" variant="outline">
            Göster
          </Button>
        </form>
      </details>
    </div>
  );
}

type FieldProps = { name: string; label: string; value?: string; max: string };

function DayField({ name, label, value, max }: FieldProps) {
  return (
    <label className="flex flex-col gap-1">
      {label}
      <input
        type="date"
        name={name}
        defaultValue={value}
        max={max}
        required
        className="h-9 rounded-md border border-input bg-card px-3 outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
      />
    </label>
  );
}
