"use client";
// Modelin bütün fiyatları, en yenisi üstte. Henüz başlamamış fiyat buradan silinir.
import { Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import type { Price } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { deletePrice } from "@/lib/delete-price";
import { FIELD_TEXT } from "@/lib/field-text";
import {
  longPriceText,
  priceText,
  searchPriceText,
  shortPriceText,
  usdText,
} from "@/lib/price-text";
import { timeText } from "@/lib/time-text";

import { Card } from "./card";
import { ConfirmDialog } from "./confirm-dialog";
import { Badge } from "./status-badge";

const STATE = {
  scheduled: { text: "Planlandı", tone: "warning" },
  current: { text: "Geçerli", tone: "success" },
  past: { text: "Geçmiş", tone: "muted" },
} as const;

// prices null ise okunamamıştır.
export function PriceHistory({ prices }: { prices: Price[] | null }) {
  const router = useRouter();
  const noticeRef = useRef<HTMLParagraphElement>(null);
  const openerRef = useRef<HTMLButtonElement>(null);
  const [asking, setAsking] = useState<Price | null>(null);
  const [isDeleted, setIsDeleted] = useState(false);

  function ask(price: Price, opener: HTMLButtonElement) {
    openerRef.current = opener;
    setIsDeleted(false);
    setAsking(price);
  }

  function finish() {
    setAsking(null);
    setIsDeleted(true);
    // Silinen satırın düğmesi kaybolur, klavye sonucun yazdığı yere geçer.
    openerRef.current = null;
    router.refresh();
  }

  return (
    <Card
      title="Fiyat geçmişi"
      note="Her cevap, gönderildiği anda geçerli olan fiyatla hesaplanır."
    >
      <p ref={noticeRef} role="status" tabIndex={-1} className="outline-none empty:-mt-4">
        {isDeleted && "Planlanan fiyat silindi."}
      </p>
      {prices ? (
        <table className="w-full text-left">
          <thead className="border-b text-muted-foreground">
            <tr className="[&>th]:py-2 [&>th]:pr-4 [&>th]:font-medium">
              <th scope="col">Başlangıç</th>
              <th scope="col">Fiyat</th>
              <th scope="col">Durum</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {prices.map((price) => (
              <PriceRow key={price.id} price={price} onDelete={(opener) => ask(price, opener)} />
            ))}
          </tbody>
        </table>
      ) : (
        <p className="text-muted-foreground">Fiyat geçmişi okunamadı. Sayfayı yenile.</p>
      )}
      {asking && (
        <ConfirmDialog
          title="Planlanan fiyat silinsin mi?"
          description={`${timeText(asking.valid_from)} tarihinde başlayacak fiyat silinir: ${priceText(asking)}. Şu anki fiyat geçerli kalır.`}
          confirmText="Sil"
          isDestructive
          action={() => deletePrice(asking.model_id, asking.id)}
          onDone={finish}
          onClose={() => setAsking(null)}
          returnFocus={() => openerRef.current ?? noticeRef.current}
        />
      )}
    </Card>
  );
}

type RowProps = { price: Price; onDelete: (opener: HTMLButtonElement) => void };

function PriceRow({ price, onDelete }: RowProps) {
  const start = timeText(price.valid_from);
  const { text, tone } = STATE[price.state];
  const long = longPriceText(price);
  return (
    <tr className="align-top [&>td]:py-3 [&>td]:pr-4 [&>td:last-child]:pr-0">
      <td>{start}</td>
      <td className="tabular-nums">
        {shortPriceText(price)}
        {price.cache_read_per_mtok !== null && (
          <p className="text-muted-foreground">
            {FIELD_TEXT.cache_read_per_mtok.label} {usdText(price.cache_read_per_mtok)}
          </p>
        )}
        {price.cache_write_per_mtok !== null && (
          <p className="text-muted-foreground">
            {FIELD_TEXT.cache_write_per_mtok.label} {usdText(price.cache_write_per_mtok)}
          </p>
        )}
        {price.web_search_per_call != null && (
          <p className="text-muted-foreground">{searchPriceText(price.web_search_per_call)}</p>
        )}
        {long && <p className="text-muted-foreground">{long}</p>}
      </td>
      <td>
        <div className="flex flex-wrap items-center gap-1">
          <Badge tone={tone}>{text}</Badge>
          {price.state === "scheduled" && (
            <Button
              variant="ghost"
              size="icon"
              className="-my-2"
              aria-label={`${start} fiyatını sil`}
              onClick={(event) => onDelete(event.currentTarget)}
            >
              <Trash2 />
            </Button>
          )}
        </div>
      </td>
    </tr>
  );
}
