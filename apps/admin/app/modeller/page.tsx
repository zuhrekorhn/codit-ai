// Model listesi.
import { Plus } from "lucide-react";
import Link from "next/link";

import { Button } from "@codit/ui/components/button";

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
  const { models } = loaded;
  const active = models.filter((model) => model.status === "active").length;
  return (
    <Panel
      current="/modeller"
      title="Modeller"
      description={models.length > 0 ? `${models.length} model, ${active} tanesi aktif` : undefined}
      actions={
        <Button asChild>
          <Link href="/modeller/yeni">
            <Plus aria-hidden />
            Model ekle
          </Link>
        </Button>
      }
    >
      <ModelList models={models} />
    </Panel>
  );
}
