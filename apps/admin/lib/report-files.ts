// İndirilen raporların başlıkları ve satırları. Birim başlıkta yazar, hücrede yalnızca sayı durur.
import type { Speed } from "@codit/api-client";

import type { DayRow, ModelRow, UserRow } from "./analytics";
import type { Cell } from "./csv";
import { MICRO_CENTS_PER_USD } from "./price-text";
import { ENOUGH } from "./speed-text";

export const REPORTS = ["gun", "model", "kullanici"] as const;
export type Report = (typeof REPORTS)[number];

const rounded = (value: number, digits: number) => Number(value.toFixed(digits));
const percent = (part: number, whole: number) =>
  whole === 0 ? null : rounded((part / whole) * 100, 2);
const seconds = (ms: number | null) => (ms === null ? null : ms / 1000);

// Ekrandaki gibi, az ölçümde yavaş süre boş kalır.
const speedCells = ({ measured_count: count, p50_ms, p95_ms }: Speed): Cell[] => [
  seconds(p50_ms),
  count < ENOUGH ? null : seconds(p95_ms),
  count,
];
const speedHeads = (name: string) => [
  `${name}tipik süre (sn)`,
  `${name}yavaş süre (sn)`,
  `${name}ölçüm sayısı`,
];

export const dayFile = (days: DayRow[]): Cell[][] => [
  ["Gün", "İstek", "Hata", "Hata oranı (%)", ...speedHeads("Metin "), ...speedHeads("Görsel ")],
  ...days.map(({ date, requests, failed, chat, media }) => [
    date,
    requests,
    failed,
    percent(failed, requests),
    ...speedCells(chat),
    ...speedCells(media),
  ]),
];

export const modelFile = (models: ModelRow[]): Cell[][] => [
  [
    "Model",
    "İstek",
    "Hata",
    "Hata oranı (%)",
    "Tipik süre (sn)",
    "Yavaş süre (sn)",
    "Ölçüm sayısı",
  ],
  ...models.map(({ name, requests, failed, speed }) => [
    name,
    requests,
    failed,
    percent(failed, requests),
    ...speedCells(speed),
  ]),
];

export const userFile = (users: UserRow[]): Cell[][] => [
  ["Kullanıcı", "İstek", "Hata", "Hata oranı (%)", "Bize maliyeti (USD)"],
  ...users.map(({ name, request_count: requests, failed_count: failed, total_cost: cost }) => [
    name,
    requests,
    failed,
    percent(failed, requests),
    rounded(cost / Number(MICRO_CENTS_PER_USD), 6),
  ]),
];
