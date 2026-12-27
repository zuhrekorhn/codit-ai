"use client";
// Üye tablosu. Üstünde arama kutusu durur. Dar ekranda e-posta adın altına iner.
import Link from "next/link";

import type { AdminUser } from "@codit/api-client";
import { Alert } from "@codit/ui/components/alert";
import { Button } from "@codit/ui/components/button";

import { dayText } from "@/lib/time-text";
import { MIN_QUERY, useUserSearch } from "@/lib/use-user-search";
import { isBlocked, type UserPage } from "@/lib/users";

import { FailureText } from "./failure";
import { Badge } from "./status-badge";

export function UserList({ first }: { first: UserPage }) {
  const { text, page, isLoading, failure, search, showMore } = useUserSearch(first);
  const length = text.trim().length;
  const isTooShort = length > 0 && length < MIN_QUERY;
  const { users } = page;
  return (
    <div className="flex flex-col gap-3">
      <input
        type="search"
        aria-label="Kullanıcı ara"
        placeholder="Ad, e-posta ya da kimlik ara"
        maxLength={200}
        value={text}
        onChange={(event) => search(event.target.value)}
        className="h-9 rounded-md border border-input bg-card px-3 text-sm outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 sm:w-80"
      />
      {!page.emailsAvailable && (
        <Alert>
          E-postalar şu an okunamıyor. Arama yalnızca ada ve kimliğe göre yapılıyor. Biraz sonra
          yeniden dene.
        </Alert>
      )}
      {page.isPartial && (
        <Alert>Bu aramaya çok kişi uyuyor, bir kısmı görünmüyor. Aramayı biraz daha daralt.</Alert>
      )}
      <div role="status" className="text-sm text-muted-foreground">
        {statusText({ isLoading, isTooShort, count: users.length, isSearch: length > 0 })}
      </div>
      {failure && (
        <div role="alert" className="text-sm">
          <FailureText failure={failure} />
        </div>
      )}
      {users.length > 0 && <UserTable users={users} isStale={isLoading} />}
      {page.nextCursor && (
        <Button
          variant="outline"
          className="self-start aria-disabled:opacity-50"
          aria-disabled={isLoading || isTooShort}
          onClick={() => !isLoading && !isTooShort && void showMore()}
        >
          Daha fazla göster
        </Button>
      )}
    </div>
  );
}

type Status = { isLoading: boolean; isTooShort: boolean; count: number; isSearch: boolean };

function statusText({ isLoading, isTooShort, count, isSearch }: Status) {
  if (isTooShort) return `Aramak için en az ${MIN_QUERY} harf yaz.`;
  if (isLoading) return "Yükleniyor…";
  if (count > 0) return `${count} kullanıcı gösteriliyor.`;
  if (!isSearch) return "Henüz kullanıcı yok.";
  return "Bu aramaya uyan kullanıcı yok. Üye olup siteye hiç girmemiş kişiler burada görünmez.";
}

function UserTable({ users, isStale }: { users: AdminUser[]; isStale: boolean }) {
  return (
    <div
      aria-busy={isStale}
      className="overflow-hidden rounded-xl border bg-card text-card-foreground aria-busy:opacity-60"
    >
      <table className="w-full text-left text-sm">
        <thead className="border-b text-muted-foreground">
          <tr className="[&>th]:px-4 [&>th]:py-2.5 [&>th]:font-medium">
            <th scope="col">Ad</th>
            <th scope="col" className="hidden sm:table-cell">
              E-posta
            </th>
            <th scope="col" className="text-right">
              Üyelik tarihi
            </th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {users.map((user) => (
            <UserRow key={user.user_id} user={user} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function UserRow({ user }: { user: AdminUser }) {
  const email = user.email ?? "—";
  return (
    <tr className="relative hover:bg-muted/60 [&>td]:px-4 [&>td]:py-3">
      <td>
        {/* Bağlantının alanı bütün satırı kaplar, satırın her yerine tıklanabilir. */}
        <Link
          href={`/kullanicilar/${user.user_id}`}
          className="block font-medium wrap-anywhere outline-none after:absolute after:inset-0 focus-visible:after:ring-[3px] focus-visible:after:ring-ring/50 focus-visible:after:ring-inset"
        >
          {user.display_name}
        </Link>
        {user.deleted_at !== null && <Badge tone="muted">Hesabını sildi</Badge>}
        {isBlocked(user) && <Badge tone="danger">Engelli</Badge>}
        <p className="wrap-anywhere text-muted-foreground sm:hidden">{email}</p>
      </td>
      <td className="hidden wrap-anywhere sm:table-cell">{email}</td>
      <td className="text-right whitespace-nowrap">{dayText(user.created_at)}</td>
    </tr>
  );
}
