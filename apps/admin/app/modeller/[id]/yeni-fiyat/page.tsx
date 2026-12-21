// Modelin fiyatını değiştirme sayfası.
import { notFound } from "next/navigation";

import { Entrance } from "@/app/entrance";
import { AddPrice } from "@/components/add-price";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadModel } from "@/lib/models";

export default async function Page({ params }: PageProps<"/modeller/[id]/yeni-fiyat">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { id } = await params;
  const loaded = await loadModel(admin.client, id);
  if (loaded.status === "missing") notFound();
  if (loaded.status !== "ready") {
    return (
      <LoadFailed status={loaded.status} title="Model" retryHref={`/modeller/${id}/yeni-fiyat`} />
    );
  }
  // Form token fiyatı yazıyor. fal'ın görsel ve video modeli birim fiyatlı, onun formu henüz yok.
  if (loaded.model.current_price.unit !== null) notFound();
  return (
    <Panel
      current="/modeller"
      back={{ href: `/modeller/${loaded.model.id}`, name: "Modele dön" }}
      title={`${loaded.model.display_name}: yeni fiyat`}
    >
      <AddPrice model={loaded.model} />
    </Panel>
  );
}
