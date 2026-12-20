// Siteye en az bir kez girmiş üyeler, en yenisi üstte.
import { logError } from "@codit/bff/log";

import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { UserList } from "@/components/user-list";
import { loadAdmin } from "@/lib/admin";
import { type LoadedUsers, readUsers } from "@/lib/users";

const TITLE = "Kullanıcılar";
const HREF = "/kullanicilar";

export default async function Page() {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const loaded = await readUsers(admin.client).catch((error: unknown): LoadedUsers => {
    logError("users_load_failed", error);
    return { status: "unavailable" };
  });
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
      description="Siteye en az bir kez girmiş üyeler, en yenisi üstte."
    >
      <UserList first={loaded} />
    </Panel>
  );
}
