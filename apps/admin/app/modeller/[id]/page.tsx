// Tek bir modelin sayfası.
import Link from "next/link";
import { notFound } from "next/navigation";

import { Button } from "@codit/ui/components/button";

import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { ModelActions } from "@/components/model-actions";
import { ModelDetails } from "@/components/model-details";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadModel } from "@/lib/models";

export default async function Page({ params }: PageProps<"/modeller/[id]">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { id } = await params;
  const loaded = await loadModel(admin.client, id);
  if (loaded.status === "missing") notFound();
  if (loaded.status !== "ready") {
    return <LoadFailed status={loaded.status} title="Model" retryHref={`/modeller/${id}`} />;
  }
  const { model } = loaded;
  return (
    <Panel current="/modeller" title={model.display_name}>
      <ModelDetails model={model} />
      <Button asChild variant="outline" className="self-start">
        <Link href={`/modeller/${model.id}/duzenle`}>Düzenle</Link>
      </Button>
      <ModelActions model={model} />
    </Panel>
  );
}
