// Raporların tarih aralığı. Adresten okunur, günler Türkiye saatine göredir.
// Günler "2026-12-18" biçiminde metindir, metin sırası takvim sırasıyla aynıdır.

const MAX_DAYS = 92; // servisin sınırı (contracts/openapi/usage.yaml)
const DAY_MS = 86_400_000;

export type DateRange = { from: string; to: string };

export const PRESETS = [
  { key: "bu-ay", name: "Bu ay" },
  { key: "7-gun", name: "Son 7 gün" },
  { key: "30-gun", name: "Son 30 gün" },
  { key: "gecen-ay", name: "Geçen ay" },
] as const;

export type Preset = (typeof PRESETS)[number]["key"];

// preset null ise tarihleri admin kendisi yazdı. previous, karşılaştırılan önceki dönemdir.
export type ChosenRange = { preset: Preset | null; range: DateRange; previous: DateRange };

type Query = Record<string, string | string[] | undefined>;

const ISTANBUL_DAY = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Istanbul" });

export const istanbulDay = (moment: Date) => ISTANBUL_DAY.format(moment);

const utc = (day: string) => new Date(`${day}T00:00:00Z`);
const dayOf = (date: Date) => date.toISOString().slice(0, 10);
const addDays = (day: string, count: number) =>
  dayOf(new Date(utc(day).getTime() + count * DAY_MS));
const lengthOf = ({ from, to }: DateRange) =>
  (utc(to).getTime() - utc(from).getTime()) / DAY_MS + 1;

// Ayın ilk ve son günü. back kaç ay geriye gidileceğidir.
function month(day: string, back = 0): DateRange {
  const [year, number] = day.split("-").map(Number) as [number, number];
  return {
    from: dayOf(new Date(Date.UTC(year, number - 1 - back, 1))),
    to: dayOf(new Date(Date.UTC(year, number - back, 0))),
  };
}

const before = ({ from, to }: DateRange): DateRange => ({
  from: addDays(from, -lengthOf({ from, to })),
  to: addDays(from, -1),
});

export function presetRange(preset: Preset, today: string): ChosenRange {
  if (preset === "gecen-ay") return { preset, range: month(today, 1), previous: month(today, 2) };
  if (preset === "bu-ay") {
    const range = { from: month(today).from, to: today };
    const last = month(today, 1);
    // Geçen ayın da aynı sayıda günü alınır, yoksa yarım ay tam ayla karşılaştırılırdı.
    const sameDay = addDays(last.from, lengthOf(range) - 1);
    return {
      preset,
      range,
      previous: { from: last.from, to: sameDay < last.to ? sameDay : last.to },
    };
  }
  const range = { from: addDays(today, preset === "7-gun" ? -6 : -29), to: today };
  return { preset, range, previous: before(range) };
}

// Adreste aralık yoksa "Bu ay" açılır. Elle yazılan tarihler uygun değilse nedeni döner.
export function readRange(
  query: Query,
  today: string,
  maxDays = MAX_DAYS,
): ChosenRange | { error: string } {
  const { aralik, baslangic, bitis } = query;
  if (baslangic === undefined && bitis === undefined) {
    const preset = PRESETS.find(({ key }) => key === aralik)?.key ?? "bu-ay";
    return presetRange(preset, today);
  }
  if (!isDay(baslangic) || !isDay(bitis)) return { error: "Başlangıç ve bitiş tarihini seç." };
  const range = { from: baslangic, to: bitis };
  if (range.from > range.to) return { error: "Başlangıç tarihi bitişten sonra olamaz." };
  if (range.to > today) return { error: "Bitiş tarihi bugünden sonra olamaz." };
  if (lengthOf(range) > maxDays) return { error: `En fazla ${maxDays} gün seçebilirsin.` };
  return { preset: null, range, previous: before(range) };
}

// Tarihin isteğe bağlı olduğu listeler için. Adreste aralık yoksa null döner, bütün kayıtlar
// listelenir. Bu listelerin servisinde gün sınırı yoktur.
export function readOptionalRange(query: Query, today: string) {
  const { aralik, baslangic, bitis } = query;
  const isPreset = PRESETS.some(({ key }) => key === aralik);
  if (!isPreset && baslangic === undefined && bitis === undefined) return null;
  return readRange(query, today, Infinity);
}

// Seçili aralığın adresteki hali.
export const rangeParams = ({ preset, range }: ChosenRange): Record<string, string> =>
  preset ? { aralik: preset } : { baslangic: range.from, bitis: range.to };

// Uygun olmayan tarihler de kutularında kalır, admin onları düzeltebilir.
export function typedRange({ baslangic, bitis }: Query): Partial<DateRange> {
  const text = (value: Query[string]) => (typeof value === "string" ? value : undefined);
  return { from: text(baslangic), to: text(bitis) };
}

// "2026-02-31" gibi takvimde olmayan bir günü de eler.
function isDay(value: unknown): value is string {
  if (typeof value !== "string" || !/^20\d\d-\d\d-\d\d$/.test(value)) return false;
  const date = utc(value);
  return !Number.isNaN(date.getTime()) && dayOf(date) === value;
}

const DAY_TEXT = new Intl.DateTimeFormat("tr", { dateStyle: "long", timeZone: "UTC" });

// "18 Aralık 2026" ve grafiğin altındaki kısa hali, "18 Ara".
export const dayText = (day: string) => DAY_TEXT.format(utc(day));

const SHORT_DAY = new Intl.DateTimeFormat("tr", {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});

export const shortDayText = (day: string) => SHORT_DAY.format(utc(day));

// "1–18 Aralık 2026" gibi. Tek günde yalnızca o gün yazar.
export const rangeText = ({ from, to }: DateRange) => DAY_TEXT.formatRange(utc(from), utc(to));
