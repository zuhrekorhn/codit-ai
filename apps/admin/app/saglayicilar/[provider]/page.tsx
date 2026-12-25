// Bir sağlayıcının anahtarları, modelleri ve her birinin bu ayki harcaması.
import { Plus } from "lucide-react";
import Link from "next/link";
import { notFound } from "next/navigation";

import { Button } from "@codit/ui/components/button";

import { Entrance } from "@/app/entrance";
import { KeyModels } from "@/components/key-models";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { ProviderStatus } from "@/components/provider-card";
import { RemoveProvider } from "@/components/provider-key";
import { ProviderKeys } from "@/components/provider-keys";
import { ProviderModels } from "@/components/provider-models";
import { ProviderSwitch } from "@/components/provider-switch";
import { loadAdmin } from "@/lib/admin";
import { istanbulDay, presetRange, rangeText } from "@/lib/date-range";
import { loadKeyUsage } from "@/lib/key-usage";
import { PROVIDERS } from "@/lib/model-form";
import { PROVIDER_TEXT } from "@/lib/model-text";
import { loadModels } from "@/lib/models";
import { loadConnections } from "@/lib/provider-connections";
import { type Provider, providerSummary } from "@/lib/providers";
import { loadThisMonth } from "@/lib/usage-summary";
import { spentText } from "@/lib/usage-text";

const HREF = "/saglayicilar";

export default async function Page({ params }: PageProps<"/saglayicilar/[provider]">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { provider } = await params;
  if (!isProvider(provider)) notFound();
  const title = PROVIDER_TEXT[provider];
  const month = presetRange("bu-ay", istanbulDay(new Date())).range;
  const [loaded, { range, usage }, connections, keyUsage] = await Promise.all([
    loadModels(admin.client),
    loadThisMonth(admin.client),
    loadConnections(admin.client),
    loadKeyUsage(admin.client, month),
  ]);
  if (loaded.status !== "ready") {
    const retryHref = `${HREF}/${provider}`;
    return <LoadFailed status={loaded.status} title={title} retryHref={retryHref} current={HREF} />;
  }
  const summary = providerSummary(provider, loaded.models, usage, connections);
  const { connection } = summary;
  const spent = summary.spending
    ? `Harcama (${rangeText(range)}): ${spentText(summary.spending)}.`
    : "Harcama şu an okunamıyor.";
  return (
    <Panel
      current={HREF}
      back={{ href: HREF, name: "Sağlayıcılara dön" }}
      title={title}
      badge={<ProviderStatus summary={summary} />}
      actions={
        <>
          {connection?.is_connected && (
            <RemoveProvider provider={connection.provider} models={summary.models} />
          )}
          <ProviderSwitch provider={provider} models={summary.models} />
          {canAdd(provider) && (
            <Button asChild>
              <Link href={`/modeller/yeni?saglayici=${provider}`}>
                <Plus aria-hidden />
                Model ekle
              </Link>
            </Button>
          )}
        </>
      }
      description={provider === "fake" ? `${spent} Bu tutar gerçek para değil.` : spent}
    >
      {connection && (
        <ProviderKeys
          provider={connection.provider}
          keys={connection.keys}
          usage={keyUsage}
          total={summary.spending?.total_cost ?? null}
          models={summary.models}
        />
      )}
      {summary.models.length > 0 ? (
        <ProviderModels models={summary.models} usage={usage} />
      ) : (
        <p>Bu sağlayıcının katalogda modeli yok.</p>
      )}
      {connection?.is_connected && summary.models.length > 0 && (
        <KeyModels provider={connection.provider} keys={connection.keys} models={summary.models} />
      )}
    </Panel>
  );
}

// Formun eklemediği sağlayıcılar: sahte modeller ve fal.
const canAdd = (provider: Provider) => PROVIDERS.some((name) => name === provider);
const isProvider = (value: string): value is Provider => Object.hasOwn(PROVIDER_TEXT, value);
