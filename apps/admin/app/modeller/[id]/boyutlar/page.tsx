// Görsel modelinin boyut tablosunu düzenleme sayfası.
import { notFound } from "next/navigation";

import { Entrance } from "@/app/entrance";
import { EditImageOptions } from "@/components/edit-image-options";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadModel } from "@/lib/models";

export default async function Page({ params }: PageProps<"/modeller/[id]/boyutlar">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { id } = await params;
  const loaded = await loadModel(admin.client, id);
  if (loaded.status === "missing") notFound();
  if (loaded.status !== "ready") {
    return (
      <LoadFailed status={loaded.status} title="Model" retryHref={`/modeller/${id}/boyutlar`} />
    );
  }
  const { model } = loaded;
  // Tablo yalnızca token fiyatlı görselde var. fal görseli görsel başına ücretlendirir.
  if (model.kind !== "image" || model.gateway !== "litellm") notFound();
  return (
    <Panel
      current="/modeller"
      back={{ href: `/modeller/${model.id}`, name: "Modele dön" }}
      title={`${model.display_name}: boyut tablosu`}
      description="Kullanıcı görselin oranını ve kalitesini seçer. Servis sağlayıcıya bu tablodaki boyutu gönderir, kullanıcıdan alınacak tutarı da buradaki token'dan önceden hesaplar."
    >
      <EditImageOptions model={model} />
    </Panel>
  );
}
