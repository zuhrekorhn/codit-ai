// Maliyet sayfasının üstü: toplam, ne için ödendiği ve faturayla karşılaştırma notu.
import Link from "next/link";

import type { AdminModel, ModelUsage } from "@codit/api-client";

import { costOf, purposesOf } from "@/lib/cost-breakdown";
import { REAL_MODELS, requestsHref } from "@/lib/request-filters";
import { tokenCountText } from "@/lib/token-count";
import { shortUsdText, spentText } from "@/lib/usage-text";

import { Card } from "./card";
import { CostBars } from "./cost-bars";

// models: gösterilen satırlar. catalog null ise modeller okunamadı, tür dökümü çıkmaz.
// provider: yalnızca bu firma gösteriliyorsa adı.
type Props = {
  models: ModelUsage[];
  catalog: AdminModel[] | null;
  provider: string | null;
  rangeParams: Record<string, string>;
};

export function CostSummary({ models, catalog, provider, rangeParams }: Props) {
  const cost = costOf(models);
  // İstek kayıtları firmaya göre süzülemez, bağlantı o zaman başka bir sayı gösterirdi.
  const unknownHref = provider
    ? null
    : requestsHref(rangeParams, { note: "cost_unknown", model: catalog ? REAL_MODELS : undefined });
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card
        title={provider ? `${provider} harcaması` : "Toplam harcama"}
        note={
          provider
            ? "Yalnızca bu firmanın modelleri. Dashboard'daki tutar bütün firmaların toplamıdır."
            : "Dashboard'daki tutarla aynıdır."
        }
      >
        <p className="text-4xl font-semibold tracking-tight sm:text-5xl">{spentText(cost)}</p>
        <div className="flex flex-col gap-1 text-muted-foreground">
          {cost.estimated_cost > 0 && <p>Tahmini kısım: {shortUsdText(cost.estimated_cost)}</p>}
          {cost.unknown_cost_count > 0 && (
            <p className="text-warning">
              <UnknownCount count={cost.unknown_cost_count} href={unknownHref} /> Gerçek harcama
              daha yüksek olabilir.
            </p>
          )}
        </div>
        <InvoiceNote />
      </Card>
      {catalog && <Purposes models={models} catalog={catalog} searches={cost.web_search_calls} />}
    </div>
  );
}

function UnknownCount({ count, href }: { count: number; href: string | null }) {
  const text = `${tokenCountText(count)} kaydın tutarı eksik ya da bilinmiyor.`;
  if (href === null) return text;
  return (
    <Link
      href={href}
      className="rounded-sm underline underline-offset-2 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
    >
      {text}
    </Link>
  );
}

type PurposesProps = { models: ModelUsage[]; catalog: AdminModel[]; searches: number };

function Purposes({ models, catalog, searches }: PurposesProps) {
  const { text, media, search, unknown } = purposesOf(models, catalog);
  const parts = [
    {
      name: "Metin",
      note: "Cevaplar, denemeler, soru setleri ve küçük kontroller. Denemelerdeki web aramaları da burada.",
      cost: text,
    },
    { name: "Görsel ve video", note: "Görsel ve video modellerinin bütün istekleri", cost: media },
    {
      name: "Web araması",
      note: `Kullanıcı cevaplarındaki ${tokenCountText(searches)} arama. Yarıda kalan aramalar metindedir.`,
      cost: search,
    },
  ];
  if (unknown > 0) {
    parts.push({ name: "Belli değil", note: "Modeli katalogda olmayan kayıtlar", cost: unknown });
  }
  return (
    <Card title="Ne için ödendi?" note="Parçaların toplamı harcamaya eşittir.">
      <CostBars parts={parts} total={text + media + search + unknown} />
    </Card>
  );
}

function InvoiceNote() {
  return (
    <details className="text-muted-foreground">
      <summary className="w-fit cursor-pointer rounded-sm outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50">
        Fatura neden biraz farklı olabilir?
      </summary>
      <ul className="mt-2 flex list-disc flex-col gap-1 pl-5">
        <li>Tutarlar katalogdaki fiyatla hesaplanır ve vergi içermez.</li>
        <li>
          Günler Türkiye saatine göredir ve istek bittiği güne yazılır. Firma başka bir saat dilimi
          kullanıyorsa ayın ilk ve son saatleri farklı aya düşer.
        </li>
        <li>Sayfanın altında yazan harcamalar burada yoktur, faturada vardır.</li>
      </ul>
    </details>
  );
}
