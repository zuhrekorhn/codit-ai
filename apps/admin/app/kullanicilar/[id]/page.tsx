// Tek üye: hesabı, kalan kredisi ve kredi hareketleri. Mesajları ve sohbetleri burada görünmez.
import { notFound, redirect } from "next/navigation";

import { Alert } from "@codit/ui/components/alert";

import { Entrance } from "@/app/entrance";
import { BlockUser } from "@/components/block-user";
import { Card } from "@/components/card";
import { CreditBalance } from "@/components/credit-balance";
import { CreditEntries } from "@/components/credit-entries";
import { Field } from "@/components/field";
import { GrantCredits } from "@/components/grant-credits";
import { ListFilter } from "@/components/list-filter";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { Badge } from "@/components/status-badge";
import { addressOf } from "@/lib/address";
import { loadAdmin } from "@/lib/admin";
import { PENDING } from "@/lib/block-user";
import { istanbulDay, rangeParams, readOptionalRange } from "@/lib/date-range";
import { chosenIn, ENTRY_TYPES } from "@/lib/list-filters";
import { dayText, timeText } from "@/lib/time-text";
import { loadCredits, loadUser } from "@/lib/user-account";
import { isBlocked } from "@/lib/users";

const LIST = "/kullanicilar";

export default async function Page({ params, searchParams }: PageProps<"/kullanicilar/[id]">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { id } = await params;
  const query = await searchParams;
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
  const today = istanbulDay(new Date());
  const chosen = readOptionalRange(query, today);
  const isBadRange = chosen !== null && "error" in chosen;
  const range = isBadRange ? undefined : chosen?.range;
  const type = chosenIn(ENTRY_TYPES, query.tur);
  const filters = {
    ...(!isBadRange && chosen && rangeParams(chosen)),
    ...(type && { tur: type.key }),
  };
  const cursor = typeof query.imlec === "string" ? query.imlec : undefined;
  const wanted = { type: type?.value, range };
  const credits = await loadCredits(admin.client, user.personal_workspace_id, wanted, cursor);
  if (credits.status === "bad-cursor") redirect(addressOf(href, filters));

  const isDeleted = user.deleted_at !== null;
  return (
    <Panel
      current={LIST}
      back={{ href: LIST, name: "Kullanıcılar" }}
      title={user.display_name}
      badge={
        isDeleted ? (
          <Badge tone="muted">Hesabını sildi</Badge>
        ) : isBlocked(user) ? (
          <Badge tone="danger">Engelli</Badge>
        ) : undefined
      }
      // Hesabını silen üyeye kredi verilemez. Kredi okunamıyorsa verilmesi de denenmez.
      actions={
        !isDeleted && (
          <>
            {/* Yönetici kendini engelleyemez. */}
            {user.user_id !== admin.userId && <BlockUser user={user} />}
            {credits.status === "ready" && (
              <GrantCredits user={user} rate={credits.balance.credits_per_usd} />
            )}
          </>
        )
      }
    >
      {user.is_block_pending && !isDeleted && (
        <Alert>
          {`${isBlocked(user) ? "Üye engellendi" : "Engel kaldırıldı"} ama henüz uygulanmadı. ${PENDING}`}
        </Alert>
      )}
      <Card title="Hesap">
        <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field name="E-posta">{emailText(user)}</Field>
          <Field name="Üyelik tarihi">{dayText(user.created_at)}</Field>
          <Field name="Kullanıcı kimliği">{user.user_id}</Field>
          {isBlocked(user) && <Field name="Engellendi">{timeText(user.blocked_at!)}</Field>}
        </dl>
      </Card>
      {credits.status === "ready" ? (
        <>
          <CreditBalance balance={credits.balance} />
          <CreditEntries
            // Tarihler uygun değilse süzülmemiş liste değil, yalnızca hata görünür.
            entries={isBadRange ? null : credits.entries}
            rate={credits.balance.credits_per_usd}
            href={href}
            filters={filters}
            filter={
              <ListFilter
                href={href}
                hash="#hareketler"
                query={query}
                today={today}
                chosen={chosen}
                choices={[
                  {
                    name: "tur",
                    label: "Hareket türü",
                    all: "Bütün hareketler",
                    value: type?.key,
                    options: ENTRY_TYPES,
                  },
                ]}
              />
            }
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
