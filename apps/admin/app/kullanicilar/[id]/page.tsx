// Tek üye: hesabı, kalan kredisi ve kredi hareketleri. Mesajları ve sohbetleri burada görünmez.
import { notFound, redirect } from "next/navigation";

import { Alert } from "@codit/ui/components/alert";

import { Entrance } from "@/app/entrance";
import { Card } from "@/components/card";
import { CreditBalance } from "@/components/credit-balance";
import { CreditEntries } from "@/components/credit-entries";
import { Field } from "@/components/field";
import { GrantCredits } from "@/components/grant-credits";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { Badge } from "@/components/status-badge";
import { loadAdmin } from "@/lib/admin";
import { dayText } from "@/lib/time-text";
import { loadCredits, loadUser } from "@/lib/user-account";

const LIST = "/kullanicilar";

export default async function Page({ params, searchParams }: PageProps<"/kullanicilar/[id]">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { id } = await params;
  const { imlec } = await searchParams;
  const href = `${LIST}/${encodeURIComponent(id)}`;
  const loaded = await loadUser(admin.client, id);
  if (loaded.status === "missing") notFound();
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={LIST}
        service="Hesap"
        status={loaded.status}
        title="Kullanıcı"
        retryHref={href}
      />
    );
  }
  const { user } = loaded;
  const cursor = typeof imlec === "string" ? imlec : undefined;
  const credits = await loadCredits(admin.client, user.personal_workspace_id, cursor);
  if (credits.status === "bad-cursor") redirect(href);

  const isDeleted = user.deleted_at !== null;
  return (
    <Panel
      current={LIST}
      back={{ href: LIST, name: "Kullanıcılar" }}
      title={user.display_name}
      badge={isDeleted ? <Badge tone="muted">Hesabını sildi</Badge> : undefined}
      // Hesabını silen üyeye kredi verilemez. Kredi okunamıyorsa verilmesi de denenmez.
      actions={!isDeleted && credits.status === "ready" && <GrantCredits user={user} />}
    >
      <Card title="Hesap">
        <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field name="E-posta">{emailText(user)}</Field>
          <Field name="Üyelik tarihi">{dayText(user.created_at)}</Field>
          <Field name="Kullanıcı kimliği">{user.user_id}</Field>
        </dl>
      </Card>
      {credits.status === "ready" ? (
        <>
          <CreditBalance balance={credits.balance} />
          <CreditEntries
            entries={credits.entries}
            href={href}
            isFirstPage={!cursor}
            canRevoke={!isDeleted}
            nextCursor={credits.nextCursor}
          />
        </>
      ) : (
        <Alert>Kredi bilgileri şu an okunamıyor. Biraz sonra sayfayı yenile.</Alert>
      )}
    </Panel>
  );
}

type Account = { email: string | null; email_available: boolean; deleted_at: string | null };

function emailText({ email, email_available: isAvailable, deleted_at: deletedAt }: Account) {
  if (deletedAt !== null) return "Hesap silindiği için gösterilmiyor";
  if (!isAvailable) return "Şu an okunamıyor";
  return email ?? "Yok";
}
