// Bir sağlayıcının özeti. Kartın her yerine basılabilir, sağlayıcının modelleri açılır.
import Link from "next/link";
import type { ReactNode } from "react";

import { PROVIDER_TEXT } from "@/lib/model-text";
import type { ProviderSummary } from "@/lib/providers";
import { tokenCountText } from "@/lib/token-count";
import { shareText, spentText } from "@/lib/usage-text";

import { Badge } from "./status-badge";

export function ProviderCard({ summary }: { summary: ProviderSummary }) {
  const { provider, models, activeCount, spending } = summary;
  return (
    <li className="relative flex flex-col gap-4 rounded-xl border bg-card p-5 text-sm text-card-foreground hover:bg-muted/60">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold">
          <Link
            href={`/saglayicilar/${provider}`}
            className="outline-none after:absolute after:inset-0 after:rounded-xl focus-visible:after:ring-[3px] focus-visible:after:ring-ring/50"
          >
            {PROVIDER_TEXT[provider]}
          </Link>
        </h2>
        <ProviderStatus summary={summary} />
      </div>
      <dl className="grid grid-cols-3 gap-x-4 gap-y-1 tabular-nums">
        <Figure name="Aktif model">
          {activeCount} / {models.length}
        </Figure>
        <Figure name="Bu ay">{spending ? spentText(spending) : "Okunamadı"}</Figure>
        <Figure name="Hata oranı">
          {spending ? shareText(spending.failed_count, spending.request_count) : "Okunamadı"}
          {spending && spending.request_count > 0 && (
            <span className="block text-xs font-normal text-muted-foreground">
              {tokenCountText(spending.request_count)} istekte
            </span>
          )}
        </Figure>
      </dl>
    </li>
  );
}

export function ProviderStatus({ summary }: { summary: ProviderSummary }) {
  if (summary.connection?.is_connected === false) {
    if (summary.activeCount > 0) return <Badge tone="warning">Anahtarı yok</Badge>;
    return <Badge tone="muted">Bağlı değil</Badge>;
  }
  const keys = summary.connection?.keys ?? [];
  if (summary.activeCount > 0 && keys.length > 0) {
    if (!keys.some((key) => key.is_active)) return <Badge tone="warning">Anahtarı kapalı</Badge>;
    if (keys.every((key) => !key.is_active || key.is_refused)) {
      return <Badge tone="danger">Anahtarı çalışmıyor</Badge>;
    }
  }
  if (summary.models.length === 0) return <Badge tone="muted">Modeli yok</Badge>;
  if (summary.activeCount === 0) return <Badge tone="warning">Aktif modeli yok</Badge>;
  return <Badge tone="success">Kullanımda</Badge>;
}

function Figure({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-muted-foreground">{name}</dt>
      <dd className="font-medium">{children}</dd>
    </div>
  );
}
