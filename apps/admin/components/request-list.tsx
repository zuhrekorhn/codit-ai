"use client";
// İstek kayıtlarının tablosu, en yenisi üstte. Satıra basınca ayrıntısı altında açılır. Dar ekranda yalnızca zaman ve tutar sütunları kalır,
// diğer bilgiler zamanın altına iner.
import { ChevronRight } from "lucide-react";
import { useId, useState } from "react";

import type { UsageRequest } from "@codit/api-client";

import { costNoteText } from "@/lib/cost-notes";
import { detailsOf } from "@/lib/request-details";
import { costOf, durationText, resultOf, whoText } from "@/lib/request-text";
import { timeText } from "@/lib/time-text";

import { Badge } from "./status-badge";

// fakes: sahte modellerin kimlikleri.
type Props = { requests: UsageRequest[]; names: Map<string, string>; fakes: Set<string> };

export function RequestList({ requests, names, fakes }: Props) {
  return (
    <div className="overflow-hidden rounded-xl border bg-card text-card-foreground">
      <table className="w-full text-left text-sm">
        <thead className="border-b text-muted-foreground">
          <tr className="[&>th]:px-4 [&>th]:py-2.5 [&>th]:font-medium lg:[&>th]:px-3">
            <th scope="col">Zaman</th>
            <th scope="col" className="hidden whitespace-nowrap lg:table-cell">
              İsteği yapan
            </th>
            <th scope="col" className="hidden lg:table-cell">
              Model
            </th>
            <th scope="col" className="hidden lg:table-cell">
              Sonuç
            </th>
            <th scope="col" className="hidden text-right lg:table-cell">
              Süre
            </th>
            <th scope="col" className="text-right">
              Tutar
            </th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {requests.map((request) => (
            <RequestRow key={request.id} request={request} names={names} fakes={fakes} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

type RowProps = Omit<Props, "requests"> & { request: UsageRequest };

function RequestRow({ request, names, fakes }: RowProps) {
  const [open, setOpen] = useState(false);
  const detailsId = useId();
  const { occurred_at: time, model_id: id } = request;
  const origin = whoText(request);
  const model = id === null ? "Model seçilmedi" : (names.get(id) ?? id);
  const duration = durationText(request.latency_ms);
  const { amount, note } = costOf(request);
  return (
    <>
      <tr className="relative align-top hover:bg-muted/60 [&>td]:px-4 [&>td]:py-3 lg:[&>td]:px-3">
        <td>
          {/* Düğmenin alanı bütün satırı kaplar, satırın her yerine basılabilir. */}
          <button
            type="button"
            aria-expanded={open}
            aria-controls={open ? detailsId : undefined}
            onClick={() => setOpen(!open)}
            className="-ml-1 flex items-center gap-1 whitespace-nowrap outline-none after:absolute after:inset-0 focus-visible:after:ring-[3px] focus-visible:after:ring-ring/50 focus-visible:after:ring-inset"
          >
            <ChevronRight
              aria-hidden
              className={`size-4 text-muted-foreground ${open ? "rotate-90" : ""}`}
            />
            <time dateTime={time}>{timeText(time)}</time>
            <span className="sr-only"> ayrıntısı</span>
          </button>
          <div className="mt-1 flex flex-col gap-1 pl-4 lg:hidden">
            <p className="font-medium wrap-anywhere">{model}</p>
            <p className="text-muted-foreground">
              {origin}, {duration}
            </p>
            <Result request={request} />
          </div>
        </td>
        <td className="hidden lg:table-cell">{origin}</td>
        <td className="hidden wrap-anywhere lg:table-cell">{model}</td>
        <td className="hidden lg:table-cell">
          <Result request={request} />
        </td>
        <td className="hidden text-right whitespace-nowrap tabular-nums lg:table-cell">
          {duration}
        </td>
        <td className="text-right tabular-nums">
          <span className="whitespace-nowrap">{amount}</span>
          {note && <p className="text-muted-foreground">{note}</p>}
          {id !== null && fakes.has(id) && (
            <p className="text-muted-foreground">sahte model, gerçek para değil</p>
          )}
        </td>
      </tr>
      {open && (
        <tr id={detailsId} className="bg-muted/40">
          <td colSpan={6} className="px-4 py-4 lg:pl-8">
            <Details request={request} names={names} />
          </td>
        </tr>
      )}
    </>
  );
}

function Details({ request, names }: Omit<RowProps, "fakes">) {
  const { cost_notes: codes, usage_estimated: estimated } = request;
  // counted_text notu sayıların tahmin olduğunu zaten söyler.
  const isGuess = estimated && !codes.includes("counted_text");
  const notes = [
    ...(isGuess ? ["Token sayıları sağlayıcıdan gelmedi, tahmindir."] : []),
    ...codes.map(costNoteText),
  ];
  return (
    <div className="flex flex-col gap-4">
      <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
        {detailsOf(request, (id) => names.get(id) ?? id).map(({ label, value }) => (
          <div key={label}>
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="wrap-anywhere tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      {notes.length > 0 && (
        <ul className="list-disc pl-5 text-muted-foreground">
          {notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Result({ request }: { request: UsageRequest }) {
  const { tone, name, reason } = resultOf(request);
  return (
    <div>
      <Badge tone={tone}>{name}</Badge>
      {reason && <p className="mt-1 wrap-anywhere text-muted-foreground">{reason}</p>}
    </div>
  );
}
