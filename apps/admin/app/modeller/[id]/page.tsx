// Tek bir modelin sayfası.
import { notFound } from "next/navigation";

import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { ModelDetails } from "@/components/model-details";
import { ModelScreen } from "@/components/model-screen";
import { loadAdmin } from "@/lib/admin";
import { loadModel } from "@/lib/models";
import { loadPrices } from "@/lib/prices";

export default async function Page({ params }: PageProps<"/modeller/[id]">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { id } = await params;
  const [loaded, prices] = await Promise.all([
    loadModel(admin.client, id),
    loadPrices(admin.client, id),
  ]);
  if (loaded.status === "missing") notFound();
  if (loaded.status !== "ready") {
    return <LoadFailed status={loaded.status} title="Model" retryHref={`/modeller/${id}`} />;
  }
  const { model } = loaded;
  return (
    <ModelScreen model={model}>
      <ModelDetails model={model} prices={prices} />
    </ModelScreen>
  );
}
