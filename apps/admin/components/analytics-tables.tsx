// Analitik sayfasının tabloları: modeller, hata nedenleri ve kullanıcılar.
import Link from "next/link";

import type { UsagePerformance } from "@codit/api-client";

import type { ModelRow, UserRow } from "@/lib/analytics";
import { requestsHref } from "@/lib/request-filters";
import { errorText } from "@/lib/request-text";
import { slowText, typicalText } from "@/lib/speed-text";
import { tokenCountText } from "@/lib/token-count";
import { shareText, shortUsdText } from "@/lib/usage-text";

import { Card } from "./card";
import { DownloadReport } from "./download-report";
import { SimpleRow, SimpleTable } from "./simple-table";

const LINK =
  "rounded-sm font-medium underline-offset-2 outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50";

type Range = Record<string, string>;

export function ModelReport({ rows, rangeParams }: { rows: ModelRow[]; rangeParams: Range }) {
  return (
    <Card
      title="Modele göre"
      note="Süre, cevabın tamamının bitmesine kadar geçen süredir. Yedeğe geçen istekler modelin süresine girmez. Yavaş süre, ölçüm 20'den azsa yazmaz."
      action={<DownloadReport report="model" name="Model" rangeParams={rangeParams} />}
    >
      <SimpleTable
        label="Modele göre tablo"
        heads={["Model", "İstek", "Hata oranı", "Tipik süre", "Yavaş süre", "Ölçüm"]}
      >
        {rows.map(({ id, name, requests, failed, speed }) => (
          <SimpleRow
            key={id}
            name={
              id === null ? (
                name
              ) : (
                <Link href={requestsHref(rangeParams, { model: id })} className={LINK}>
                  {name}
                </Link>
              )
            }
            cells={[
              tokenCountText(requests),
              shareText(failed, requests),
              typicalText(speed),
              slowText(speed),
              tokenCountText(speed.measured_count),
            ]}
          />
        ))}
      </SimpleTable>
    </Card>
  );
}

type FailuresProps = {
  failures: UsagePerformance["failures"];
  models: ModelRow[];
  rangeParams: Range;
};

export function FailureReport({ failures, models, rangeParams }: FailuresProps) {
  const names = new Map(models.map(({ id, name }) => [id, name]));
  const total = failures.reduce((sum, { count }) => sum + count, 0);
  return (
    <Card
      title="Hata nedenleri"
      note="Modelin adına basınca o modelin hata veren istekleri açılır."
    >
      <SimpleTable label="Hata nedenleri tablosu" heads={["Neden", "Model", "Hata", "Pay"]}>
        {failures.map(({ model_id: id, error_code: code, count }) => (
          <tr key={`${id} ${code}`} className="align-top [&>td]:py-3 [&>td]:pl-4">
            <th scope="row" className="py-3 text-left font-normal">
              {errorText(code)}
            </th>
            <td>
              {id === null ? (
                "Seçilmedi"
              ) : (
                <Link
                  href={requestsHref(rangeParams, {
                    model: id,
                    result: "hata",
                    person: "kullanici",
                  })}
                  className={LINK}
                >
                  {names.get(id) ?? id}
                </Link>
              )}
            </td>
            <td>{tokenCountText(count)}</td>
            <td>{shareText(count, total)}</td>
          </tr>
        ))}
      </SimpleTable>
    </Card>
  );
}

export function UserReport({ rows, rangeParams }: { rows: UserRow[]; rangeParams: Range }) {
  return (
    <Card
      title="Kullanıcıya göre"
      note="En çok istek yapan 50 üye tek tek, geri kalanı toplu yazar. İndirdiğin dosyada üyelerin adı bulunur, hesabını silen olursa dosyayı senin silmen gerekir."
      action={<DownloadReport report="kullanici" name="Kullanıcı" rangeParams={rangeParams} />}
    >
      <SimpleTable
        label="Kullanıcıya göre tablo"
        heads={["Kullanıcı", "İstek", "Hata oranı", "Bize maliyeti"]}
      >
        {rows.map((row, index) => (
          <SimpleRow
            key={index}
            name={
              row.userId ? (
                <Link href={`/kullanicilar/${row.userId}`} className={LINK}>
                  {row.name}
                </Link>
              ) : (
                row.name
              )
            }
            cells={[
              tokenCountText(row.request_count),
              shareText(row.failed_count, row.request_count),
              shortUsdText(row.total_cost),
            ]}
          />
        ))}
      </SimpleTable>
    </Card>
  );
}
