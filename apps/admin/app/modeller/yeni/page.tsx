// Yeni model ekleme sayfası.
import { Entrance } from "@/app/entrance";
import { AddModel } from "@/components/add-model";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadKnownModels } from "@/lib/known-models";
import { PROVIDERS } from "@/lib/model-form";
import { PROVIDER_TEXT } from "@/lib/model-text";

export default async function Page({ searchParams }: PageProps<"/modeller/yeni">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;
  const { saglayici } = await searchParams;
  const provider = PROVIDERS.find((name) => name === saglayici);
  const known = await loadKnownModels(admin.client);
  return (
    <Panel
      current="/modeller"
      back={
        provider
          ? { href: `/saglayicilar/${provider}`, name: `${PROVIDER_TEXT[provider]} sayfasına dön` }
          : { href: "/modeller", name: "Modellere dön" }
      }
      title="Yeni model"
      description="Metin modeli ya da OpenAI'ın görsel modeli eklenebiliyor. Model test durumunda eklenir, sen açana kadar kullanıcılar onu kullanamaz. Eklenen model silinemez, yalnızca kapatılır."
    >
      <AddModel known={known} provider={provider} />
    </Panel>
  );
}
