// Model listesi.
import { Alert } from "@codit/ui/components/alert";
import { LinkButton } from "@codit/ui/components/link-button";

import { Entrance } from "@/app/entrance";
import { ModelList } from "@/components/model-list";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadModels } from "@/lib/models";

export default async function Page() {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const loaded = await loadModels(admin.client);
  if (loaded.status === "signed-out") return <Entrance access="anonymous" />;
  if (loaded.status === "forbidden") return <Entrance access="forbidden" />;
  return (
    <Panel current="/modeller" title="Modeller">
      {loaded.status === "ready" ? (
        <ModelList models={loaded.models} />
      ) : (
        <div className="flex flex-col items-start gap-4">
          <Alert>Modellere şu an ulaşılamıyor. Biraz sonra tekrar dener misin?</Alert>
          <LinkButton href="/modeller">Tekrar dene</LinkButton>
        </div>
      )}
    </Panel>
  );
}
