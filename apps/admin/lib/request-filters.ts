// İstek kayıtlarının süzgeçleri. Adreste dururlar, sayfa yenilenince kaybolmazlar.
import type { UsageRequest } from "@codit/api-client";

export const RESULTS = [
  { key: "tamam", name: "Hata vermeyenler", status: "completed" },
  { key: "hata", name: "Hata verenler", status: "failed" },
] as const satisfies { key: string; name: string; status: UsageRequest["status"] }[];

export type RequestFilters = { result?: (typeof RESULTS)[number]["key"]; model?: string };

type Query = Record<string, string | string[] | undefined>;

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

// Tanınmayan değer yok sayılır, liste o süzgeç olmadan açılır.
export function readFilters({ sonuc, model }: Query): RequestFilters {
  return {
    result: RESULTS.find(({ key }) => key === sonuc)?.key,
    model: typeof model === "string" && UUID.test(model) ? model : undefined,
  };
}

// Süzgeçlerin adresteki hali. Boş olanlar yazılmaz.
export function filterParams({ result, model }: RequestFilters): Record<string, string> {
  return { ...(result && { sonuc: result }), ...(model && { model }) };
}
