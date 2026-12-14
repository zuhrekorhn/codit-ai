// Yeni model ekleme sayfası.
import { Entrance } from "@/app/entrance";
import { AddModel } from "@/components/add-model";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";

export default async function Page() {
  const { access } = await loadAdmin();
  if (access !== "ready") return <Entrance access={access} />;
  return (
    <Panel current="/modeller" title="Yeni model">
      <AddModel />
    </Panel>
  );
}
