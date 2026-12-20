// Kredi defterinin satırları, en yenisi üstte. Dar ekranda zaman hareketin altına iner.
import Link from "next/link";

import type { CreditEntry } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { changeText, creditText, entryText } from "@/lib/credit-text";
import { isRevocable } from "@/lib/revoke-credits";
import { timeText } from "@/lib/time-text";

import { RevokeCredits } from "./revoke-credits";

type Props = {
  entries: CreditEntry[];
  href: string;
  isFirstPage: boolean;
  // Hesabını silen üyenin kredisi geri alınamaz.
  canRevoke: boolean;
  nextCursor: string | null;
};

export function CreditEntries({ entries, href, isFirstPage, canRevoke, nextCursor }: Props) {
  return (
    <section aria-labelledby="hareketler" className="flex flex-col gap-3">
      <h2 id="hareketler" tabIndex={-1} className="text-base font-semibold outline-none">
        Kredi hareketleri
      </h2>
      {entries.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          Henüz hareket yok. Hoş geldin kredisi, üye ilk mesajını yazınca ya da kredisine bakınca
          verilir.
        </p>
      ) : (
        <div className="overflow-hidden rounded-xl border bg-card text-card-foreground">
          <table className="w-full text-left text-sm">
            <thead className="border-b text-muted-foreground">
              <tr className="[&>th]:px-4 [&>th]:py-2.5 [&>th]:font-medium">
                <th scope="col" className="hidden sm:table-cell">
                  Zaman
                </th>
                <th scope="col">Hareket</th>
                <th scope="col" className="text-right">
                  Kredi
                </th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {entries.map((entry) => (
                <EntryRow key={entry.id} entry={entry} canRevoke={canRevoke} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      <nav aria-label="Sayfalar" className="flex gap-2 empty:hidden">
        {!isFirstPage && (
          <Button asChild variant="outline">
            <Link href={href}>En yeni hareketler</Link>
          </Button>
        )}
        {nextCursor && (
          <Button asChild variant="outline">
            <Link href={`${href}?imlec=${encodeURIComponent(nextCursor)}`}>
              Daha eski hareketler
            </Link>
          </Button>
        )}
      </nav>
    </section>
  );
}

function EntryRow({ entry, canRevoke }: { entry: CreditEntry; canRevoke: boolean }) {
  const { title, detail } = entryText(entry);
  const { remaining_millicredits: remaining, expires_at: expiresAt, note } = entry;
  const time = (
    <time dateTime={entry.created_at} className="text-muted-foreground">
      {timeText(entry.created_at)}
    </time>
  );
  return (
    <tr className="align-top [&>td]:px-4 [&>td]:py-3">
      <td className="hidden whitespace-nowrap sm:table-cell">{time}</td>
      <td>
        <p className="font-medium">{title}</p>
        {detail && <p className="text-muted-foreground">{detail}</p>}
        {remaining !== null && (
          <p className="text-muted-foreground">
            Kalanı: {creditText(remaining)}
            {expiresAt && `, son kullanma ${timeText(expiresAt)}`}
          </p>
        )}
        {note && <p className="wrap-anywhere">Not: {note}</p>}
        <p className="sm:hidden">{time}</p>
        {canRevoke && isRevocable(entry) && (
          <div className="mt-2">
            <RevokeCredits entry={entry} />
          </div>
        )}
      </td>
      <td className="text-right whitespace-nowrap tabular-nums">
        {changeText(entry.amount_millicredits)}
      </td>
    </tr>
  );
}
