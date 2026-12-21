// Yeni model ekleme sayfası.
import { Entrance } from "@/app/entrance";
import { AddModel } from "@/components/add-model";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";

export default async function Page() {
  const { access } = await loadAdmin();
  if (access !== "ready") return <Entrance access={access} />;
  return (
    <Panel
      current="/modeller"
      back={{ href: "/modeller", name: "Modellere dön" }}
      title="Yeni model"
      description="Metin modeli ya da OpenAI'ın görsel modeli eklenebiliyor. Model test durumunda eklenir, sen açana kadar kullanıcılar onu kullanamaz. Eklenen model silinemez, yalnızca kapatılır."
    >
      <AddModel />
    </Panel>
  );
}
