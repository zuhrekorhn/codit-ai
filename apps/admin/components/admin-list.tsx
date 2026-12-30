// Yönetici tablosu. Dar ekranda e-posta adın altına iner.
import Link from "next/link";

import type { AdminAccount } from "@codit/api-client";

import { AdminActions } from "./admin-actions";
import { Badge } from "./status-badge";

const LIST_ID = "yonetici-listesi";

type Props = { admins: AdminAccount[]; userId: string };

export function AdminList({ admins, userId }: Props) {
  return (
    <div
      id={LIST_ID}
      tabIndex={-1}
      className="overflow-hidden rounded-xl border bg-card text-card-foreground outline-none"
    >
      <table className="w-full text-left text-sm">
        <thead className="border-b text-muted-foreground">
          <tr className="[&>th]:px-3 [&>th]:py-2.5 [&>th]:font-medium sm:[&>th]:px-4">
            <th scope="col">Ad</th>
            <th scope="col" className="hidden sm:table-cell">
              E-posta
            </th>
            <th scope="col">Telefon</th>
            <th scope="col" className="max-sm:px-0!">
              <span className="sr-only">İşlemler</span>
            </th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {admins.map((admin, index) => (
            // Siteye hiç girmemiş yöneticinin bizde kimliği yok.
            <AdminRow
              key={admin.user_id ?? index}
              admin={admin}
              isSelf={admin.user_id === userId}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AdminRow({ admin, isSelf }: { admin: AdminAccount; isSelf: boolean }) {
  const email = admin.email ?? "—";
  return (
    <tr className="[&>td]:px-3 [&>td]:py-3 sm:[&>td]:px-4">
      <td>
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          {admin.user_id === null ? (
            <span className="font-medium wrap-anywhere">{admin.display_name}</span>
          ) : (
            <Link
              href={`/kullanicilar/${admin.user_id}`}
              className="rounded-sm font-medium wrap-anywhere outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50"
            >
              {admin.display_name}
            </Link>
          )}
          {isSelf && <Badge tone="muted">Sen</Badge>}
          {admin.is_blocked && <Badge tone="danger">Engelli</Badge>}
          {admin.user_id === null && <Badge tone="muted">Siteye hiç girmemiş</Badge>}
        </div>
        <p className="wrap-anywhere text-muted-foreground sm:hidden">{email}</p>
      </td>
      <td className="hidden wrap-anywhere sm:table-cell">{email}</td>
      <td>
        {admin.has_phone ? (
          <Badge tone="success">Tanıtılmış</Badge>
        ) : (
          <Badge tone="warning">Tanıtılmamış</Badge>
        )}
      </td>
      <td className="w-0 text-right max-sm:pr-1! max-sm:pl-0!">
        {admin.user_id !== null && !isSelf && (
          <AdminActions admin={admin} userId={admin.user_id} listId={LIST_ID} />
        )}
      </td>
    </tr>
  );
}
