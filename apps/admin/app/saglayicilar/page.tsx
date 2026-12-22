// Sağlayıcıların kartları: kaç modeli açık, bu ay ne harcadı, ne kadar hata verdi.
import Link from "next/link";

import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { ProviderCard } from "@/components/provider-card";
import { AddProvider } from "@/components/provider-key";
import { loadAdmin } from "@/lib/admin";
import { rangeText } from "@/lib/date-range";
import { isFake } from "@/lib/model-text";
import { loadModels } from "@/lib/models";
import { loadConnections } from "@/lib/provider-connections";
import { providerSummaries } from "@/lib/providers";
import { loadThisMonth } from "@/lib/usage-summary";

const TITLE = "Sağlayıcılar";
const HREF = "/saglayicilar";

export default async function Page() {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const [loaded, { range, usage }, connections] = await Promise.all([
    loadModels(admin.client),
    loadThisMonth(admin.client),
    loadConnections(admin.client),
  ]);
  if (loaded.status !== "ready") {
    return <LoadFailed status={loaded.status} title={TITLE} retryHref={HREF} current={HREF} />;
  }
  const summaries = providerSummaries(loaded.models, usage, connections);
  const missing = connections?.filter((item) => !item.is_connected).map((item) => item.provider);
  return (
    <Panel
      current={HREF}
      title={TITLE}
      actions={<AddProvider providers={missing ?? []} />}
      description={`Harcama ve hata oranı ${rangeText(range)} arasını gösterir. Yönetici denemeleri harcamaya dahildir, hata oranına değildir.`}
    >
      {!connections && (
        <p className="text-sm">
          Anahtarların durumu şu an okunamıyor. Sağlayıcı eklemek için sayfayı biraz sonra yenile.
        </p>
      )}
      {summaries.length === 0 && <p>Henüz sağlayıcı yok.</p>}
      <ul className="grid gap-4 md:grid-cols-2">
        {summaries.map((summary) => (
          <ProviderCard key={summary.provider} summary={summary} />
        ))}
      </ul>
      {loaded.models.some(isFake) && (
        <p className="text-sm text-muted-foreground">
          Denemek için kullanılan sahte modeller bu sayılara girmez.{" "}
          <Link href="/saglayicilar/fake" className="underline underline-offset-4">
            Sahte modelleri gör
          </Link>
        </p>
      )}
    </Panel>
  );
}
