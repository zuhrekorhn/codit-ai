// Model listesi.
import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { ModelList } from "@/components/model-list";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadModels } from "@/lib/models";

export default async function Page() {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const loaded = await loadModels(admin.client);
  if (loaded.status !== "ready") {
    return <LoadFailed status={loaded.status} title="Modeller" retryHref="/modeller" />;
  }
  return (
    <Panel current="/modeller" title="Modeller">
      <ModelList models={loaded.models} />
    </Panel>
  );
}
