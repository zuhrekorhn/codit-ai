// Modelin bilgilerini düzenleme sayfası.
import { notFound } from "next/navigation";

import { Entrance } from "@/app/entrance";
import { EditModel } from "@/components/edit-model";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadModel } from "@/lib/models";

export default async function Page({ params }: PageProps<"/modeller/[id]/duzenle">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { id } = await params;
  const loaded = await loadModel(admin.client, id);
  if (loaded.status === "missing") notFound();
  if (loaded.status !== "ready") {
    return (
      <LoadFailed status={loaded.status} title="Model" retryHref={`/modeller/${id}/duzenle`} />
    );
  }
  return (
    <Panel
      current="/modeller"
      back={{ href: `/modeller/${loaded.model.id}`, name: "Modele dön" }}
      title={`${loaded.model.display_name}: düzenle`}
    >
      <EditModel model={loaded.model} />
    </Panel>
  );
}
