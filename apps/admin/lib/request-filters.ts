// İstek kayıtlarının süzgeçleri. Adreste dururlar, sayfa yenilenince kaybolmazlar.
import type { UsageRequest } from "@codit/api-client";

import { COST_NOTES } from "./cost-notes";

type Origin = UsageRequest["origin"];

// key adreste, name ekranda, value serviste kullanılır.
export const RESULTS = [
  { key: "tamam", name: "Hata vermeyenler", value: "completed" },
  { key: "hata", name: "Hata verenler", value: "failed" },
] as const satisfies { value: UsageRequest["status"]; [text: string]: string }[];

export const PEOPLE: { key: string; name: string; value: Origin[] }[] = [
  // Dashboard'daki istek ve hata sayıları da yönetici denemelerini saymaz.
  { key: "kullanici", name: "Bütün kullanıcılar", value: ["member", "trial", "deleted"] },
  { key: "uye", name: "Üyeler", value: ["member"] },
  { key: "misafir", name: "Misafirler", value: ["trial"] },
  { key: "silinmis", name: "Silinmiş hesaplar", value: ["deleted"] },
  { key: "yonetici", name: "Yönetici denemeleri", value: ["admin"] },
  { key: "soru-seti", name: "Soru setleri", value: ["eval"] },
  { key: "yonlendirme", name: "Görsel isteği kontrolleri", value: ["route"] },
  { key: "ozet", name: "Sohbet özetleri", value: ["summary"] },
  { key: "olcum", name: "Ölçüm betikleri", value: ["script"] },
];

// Model süzgecinin "sahte modeller hariç" değeri. Diğer değerleri modelin kimliğidir.
export const REAL_MODELS = "gercek";

// Adresteki adları: sonuc, model, kisi, not ve olcum. run, ölçüm betiğinin verdiği addır.
export type RequestFilters = {
  result?: string;
  model?: string;
  person?: string;
  note?: string;
  run?: string;
};

type Query = Record<string, string | string[] | undefined>;

export const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

// Servis daha uzun adı reddeder.
const MAX_RUN_NAME = 80;

const keyIn = (choices: readonly { key: string }[], wanted: Query[string]) =>
  choices.find(({ key }) => key === wanted)?.key;

// Tanınmayan değer yok sayılır, liste o süzgeç olmadan açılır.
export function readFilters(query: Query): RequestFilters {
  const { model, olcum: run } = query;
  return {
    result: keyIn(RESULTS, query.sonuc),
    model:
      typeof model === "string" && (model === REAL_MODELS || UUID.test(model)) ? model : undefined,
    person: keyIn(PEOPLE, query.kisi),
    note: keyIn(COST_NOTES, query.not),
    run: typeof run === "string" && run.length > 0 && run.length <= MAX_RUN_NAME ? run : undefined,
  };
}

// Süzgeçlerin adresteki hali. Boş olanlar yazılmaz.
export function filterParams({ result, model, person, note, run }: RequestFilters) {
  const params = { sonuc: result, model, kisi: person, not: note, olcum: run };
  return Object.fromEntries(
    Object.entries(params).filter((entry): entry is [string, string] => entry[1] !== undefined),
  );
}

// Süzgeçlerin servise giden hali. fakes: sahte modellerin kimlikleri.
export const filterQuery = (
  { result, model, person, note, run }: RequestFilters,
  fakes: string[],
) => ({
  status: RESULTS.find(({ key }) => key === result)?.value,
  model_id: model === REAL_MODELS ? undefined : model,
  exclude_model_id: model === REAL_MODELS ? fakes : undefined,
  origin: PEOPLE.find(({ key }) => key === person)?.value,
  run_name: run,
  cost_note: COST_NOTES.find(({ key }) => key === note)?.key,
});

// Bir isteğin türünü tek başına gösteren süzgeç.
export const personOf = (origin: Origin) =>
  PEOPLE.find(({ value }) => value.length === 1 && value[0] === origin)?.key;

// Süzülmüş listenin adresi.
export const requestsHref = (range: Record<string, string>, filters: RequestFilters) =>
  `/istekler?${new URLSearchParams({ ...range, ...filterParams(filters) })}`;
