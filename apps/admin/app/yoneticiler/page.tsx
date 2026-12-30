// Yönetici yetkisi olan kişiler.
import { Entrance } from "@/app/entrance";
import { AddAdmin } from "@/components/add-admin";
import { AdminList } from "@/components/admin-list";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadAdmins } from "@/lib/admins";

const TITLE = "Yöneticiler";
const HREF = "/yoneticiler";

export default async function Page() {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const loaded = await loadAdmins(admin.client);
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={HREF}
        service="Hesap"
        status={loaded.status}
        title={TITLE}
        retryHref={HREF}
      />
    );
  }
  return (
    <Panel
      current={HREF}
      title={TITLE}
      description="Yönetici yetkisi olan kişiler. Her yönetici ilk girişinde telefonunu tanıtır, sonra her girişte telefonundaki kodu yazar."
      actions={<AddAdmin />}
    >
      <AdminList admins={loaded.admins} userId={admin.userId} />
    </Panel>
  );
}
