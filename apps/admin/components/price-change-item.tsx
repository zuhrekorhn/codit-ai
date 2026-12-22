"use client";
// Sarı kutudaki bir fiyat değişikliği: eski ve yeni tutarlar, ne yapıldığı ve düğmeleri.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import type { PriceChange } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { priceDifference } from "@/lib/audit-text";
import { answerPriceChange, type PriceAnswer } from "@/lib/decide-price";
import type { Failure } from "@/lib/failure";
import { PRICE_PAGE, PROVIDER_TEXT } from "@/lib/model-text";
import { timeText } from "@/lib/time-text";

import { FailureText } from "./failure";

export function PriceChangeItem({ change }: { change: PriceChange }) {
  const router = useRouter();
  const [isSending, setIsSending] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  async function send(answer: PriceAnswer) {
    if (isSending) return;
    setIsSending(true);
    setFailure(null);
    const failed = await answerPriceChange(change, answer);
    // Başarılıysa satır yenilenen sayfadan kalkar, düğmeler o zamana kadar kapalı durur.
    if (!failed) return router.refresh();
    setFailure(failed);
    setIsSending(false);
  }

  const button = (text: string, answer: PriceAnswer, variant: "default" | "outline") => (
    <Button
      size="sm"
      variant={variant}
      aria-disabled={isSending}
      className="aria-disabled:opacity-50"
      onClick={() => void send(answer)}
    >
      {text}
    </Button>
  );
  const isAsking = change.status === "asking";
  const page = PRICE_PAGE[change.provider];
  const seenAt = change.decided_at ?? change.first_seen_at;
  return (
    <li className="flex flex-col gap-2 py-4 first:pt-0 last:pb-0">
      <p>
        <Link
          href={`/modeller/${change.model_id}`}
          className="font-medium underline underline-offset-2"
        >
          {change.model_name}
        </Link>
        {", "}
        <time dateTime={seenAt}>{timeText(seenAt)}</time>
      </p>
      <p>{STATUS_TEXT[change.status]}</p>
      <ul role="list" className="grid gap-1">
        {priceDifference(change.old_amounts, change.new_amounts).map(({ label, before, after }) => (
          <li key={label}>
            {label}: eski {before}, yeni <strong>{after}</strong>
          </li>
        ))}
      </ul>
      {isAsking && <SecondSource change={change} />}
      {isAsking && page && (
        <a
          href={page}
          target="_blank"
          rel="noreferrer"
          className="w-fit underline underline-offset-2"
        >
          {PROVIDER_TEXT[change.provider]} fiyat sayfasını aç
        </a>
      )}
      <div role="alert" className="empty:hidden">
        {failure && <FailureText failure={failure} />}
      </div>
      <div className="flex flex-wrap gap-2">
        {isAsking ? (
          <>
            {button("Doğru, kaydet", "apply", "default")}
            {button("Yanlış, eski fiyat kalsın", "reject", "outline")}
          </>
        ) : (
          button("Gördüm", "seen", "outline")
        )}
      </div>
    </li>
  );
}

const STATUS_TEXT: Record<PriceChange["status"], string> = {
  applied: "Sağlayıcı fiyatı değiştirdi. Yeni fiyat kaydedildi.",
  waiting:
    "Sağlayıcının listesindeki yeni fiyat alışılmadık. İkinci bir kaynak doğrulayana kadar eski fiyat geçerli.",
  asking:
    "Sağlayıcının listesindeki fiyat bizdekinden farklı. Sen karar verene kadar eski fiyat geçerli.",
};

// İkinci kaynağın yazdığı fiyat, listedekinden farklıysa.
function SecondSource({ change }: { change: PriceChange }) {
  if (!change.second_amounts) return null;
  const different = priceDifference(change.new_amounts, change.second_amounts);
  if (different.length === 0) return null;
  return (
    <p>
      İkinci kaynak farklı yazıyor:{" "}
      {different.map(({ label, after }) => `${label} ${after}`).join(", ")}.
    </p>
  );
}
