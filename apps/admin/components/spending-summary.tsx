// Dashboard'un sayıları: harcama, istekler ve harcamanın kime gittiği.
import Link from "next/link";

import type { UsageTotals } from "@codit/api-client";

import { REAL_MODELS, requestsHref } from "@/lib/request-filters";
import { tokenCountText } from "@/lib/token-count";
import {
  changeText,
  costPerRequest,
  hasRecords,
  shareText,
  shortUsdText,
  spentText,
} from "@/lib/usage-text";

import { Card } from "./card";

// previous null ise önceki dönem servisten okunamadı.
// rangeParams: istek kayıtlarına giden bağlantılar aynı tarihleri açar.
// onlyReal: sayılarda sahte modeller yok, bağlantılar da onları göstermez.
type Props = {
  totals: UsageTotals;
  previous: UsageTotals | null;
  previousText: string;
  rangeParams: Record<string, string>;
  onlyReal: boolean;
};

const LINK =
  "rounded-sm underline underline-offset-2 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50";

const modelsOf = (onlyReal: boolean) => (onlyReal ? REAL_MODELS : undefined);

export function SpendingSummary(props: Props) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Spent {...props} />
      <Parts totals={props.totals} />
      <Requests {...props} />
    </div>
  );
}

function Spent({ totals, previous, previousText, rangeParams, onlyReal }: Props) {
  const { estimated_cost: estimated, unknown_cost_count: unknown } = totals;
  const { web_search_calls: searches } = totals;
  return (
    <Card title="Kayıtlı harcama" note="Sağlayıcılara ödediğimiz tutar, katalogdaki fiyatla.">
      <p className="text-4xl font-semibold tracking-tight sm:text-5xl">{spentText(totals)}</p>
      <div className="flex flex-col gap-1 text-muted-foreground">
        <p>{comparison(totals, previous, previousText)}</p>
        {searches > 0 && (
          <p>
            Bunun {shortUsdText(totals.web_search_cost)} kadarı {tokenCountText(searches)} web
            araması.
          </p>
        )}
        {estimated > 0 && <p>Tahmini kısım: {shortUsdText(estimated)}</p>}
        {unknown > 0 && (
          <p className="text-warning">
            <Link
              href={requestsHref(rangeParams, { note: "cost_unknown", model: modelsOf(onlyReal) })}
              className={LINK}
            >
              {tokenCountText(unknown)} kaydın tutarı eksik ya da bilinmiyor.
            </Link>{" "}
            Gerçek harcama daha yüksek olabilir.
          </p>
        )}
      </div>
    </Card>
  );
}

function comparison(totals: UsageTotals, previous: UsageTotals | null, previousText: string) {
  if (previous === null) return "Önceki dönem okunamadı.";
  if (!hasRecords(previous)) return `Önceki dönemde (${previousText}) kayıt yok.`;
  const change = changeText(totals.total_cost, previous.total_cost);
  return `Önceki döneme göre ${change}. ${previousText}: ${spentText(previous)}.`;
}

function Parts({ totals }: { totals: UsageTotals }) {
  const { total_cost: total, platform_cost: platform, admin_cost: admin } = totals;
  const parts = [
    { name: "Üyeler", note: "Üyelerin tamamlanan istekleri", cost: total - platform },
    {
      name: "Misafir, hata ve tekrarlar",
      note: "Ücretsiz mesajlar, hata veren ve yeniden denenen istekler",
      cost: platform - admin,
    },
    {
      name: "Denemeler ve kontroller",
      note: 'Paneldeki "Dene" düğmesi, soru setleri ve mesajın görsel isteyip istemediğine bakan küçük istekler',
      cost: admin,
    },
  ];
  return (
    <Card title="Harcama nereye gitti?" note="Üç parçanın toplamı kayıtlı harcamaya eşittir.">
      <ul role="list" className="flex flex-col gap-4">
        {parts.map(({ name, note, cost }) => (
          <li key={name}>
            <div className="flex items-baseline justify-between gap-4">
              <span className="font-medium">{name}</span>
              <span className="text-right whitespace-nowrap tabular-nums">
                {shortUsdText(cost)}{" "}
                <span className="inline-block min-w-14 text-muted-foreground">
                  {shareText(cost, total)}
                </span>
              </span>
            </div>
            <p className="text-muted-foreground">{note}</p>
            <div aria-hidden className="mt-1.5 h-2 rounded-full bg-muted">
              <div
                className="h-full rounded-full bg-primary"
                style={{ width: `${total === 0 ? 0 : (cost / total) * 100}%` }}
              />
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Requests({ totals, previous, rangeParams, onlyReal }: Props) {
  const { request_count: requests, failed_count: failed, admin_count: tries } = totals;
  const media = totals.media_count;
  const perRequest = costPerRequest(totals);
  const earlier = previous !== null && hasRecords(previous) ? previous : null;
  const earlierPerRequest = earlier && costPerRequest(earlier);
  return (
    <dl className="grid gap-4 sm:grid-cols-3 lg:col-span-2">
      <Figure
        name="İstek sayısı"
        value={tokenCountText(requests)}
        notes={[
          earlier && `Önceki dönem ${tokenCountText(earlier.request_count)}`,
          media > 0 && `Bunun ${tokenCountText(media)} tanesi görsel`,
          tries > 0 && `Ayrıca ${tokenCountText(tries)} yönetici denemesi`,
        ]}
      />
      <Figure
        name="Hata oranı"
        value={shareText(failed, requests)}
        notes={[
          earlier && `Önceki dönem ${shareText(earlier.failed_count, earlier.request_count)}`,
          requests > 0 && failed === 0 && "Hata veren istek yok",
        ]}
        link={
          failed > 0 && {
            href: requestsHref(rangeParams, {
              result: "hata",
              person: "kullanici",
              model: modelsOf(onlyReal),
            }),
            text: `${tokenCountText(failed)} istek hata verdi`,
          }
        }
      />
      <Figure
        name="İstek başına tutar"
        value={perRequest === null ? "—" : shortUsdText(perRequest)}
        notes={[
          earlierPerRequest !== null && `Önceki dönem ${shortUsdText(earlierPerRequest)}`,
          "Yönetici denemeleri hariç",
        ]}
      />
    </dl>
  );
}

type FigureProps = {
  name: string;
  value: string;
  notes: (string | false | null)[];
  link?: { href: string; text: string } | false;
};

function Figure({ name, value, notes, link }: FigureProps) {
  return (
    <div className="rounded-xl border bg-card p-5 text-sm text-card-foreground">
      <dt className="font-medium">{name}</dt>
      <dd className="mt-1 text-2xl font-semibold tracking-tight">{value}</dd>
      {notes.map(
        (note) =>
          note && (
            <dd key={note} className="text-muted-foreground">
              {note}
            </dd>
          ),
      )}
      {link && (
        <dd className="text-muted-foreground">
          <Link href={link.href} className={LINK}>
            {link.text}
          </Link>
        </dd>
      )}
    </div>
  );
}
