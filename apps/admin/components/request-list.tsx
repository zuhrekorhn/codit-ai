// İstek kayıtlarının tablosu, en yenisi üstte. Dar ekranda yalnızca zaman ve tutar sütunları kalır,
// diğer bilgiler zamanın altına iner.
import type { UsageRequest } from "@codit/api-client";

import { costOf, durationText, ORIGIN_TEXT, resultOf } from "@/lib/request-text";
import { timeText } from "@/lib/time-text";

import { Badge } from "./status-badge";

type Props = { requests: UsageRequest[]; names: Map<string, string> };

export function RequestList({ requests, names }: Props) {
  return (
    <div className="overflow-hidden rounded-xl border bg-card text-card-foreground">
      <table className="w-full text-left text-sm">
        <thead className="border-b text-muted-foreground">
          <tr className="[&>th]:px-4 [&>th]:py-2.5 [&>th]:font-medium">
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
            <RequestRow key={request.id} request={request} names={names} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RequestRow({ request, names }: { request: UsageRequest; names: Map<string, string> }) {
  const { occurred_at: time, model_id: id } = request;
  const origin = ORIGIN_TEXT[request.origin];
  const model = id === null ? "Model seçilmedi" : (names.get(id) ?? id);
  const duration = durationText(request.latency_ms);
  const { amount, note } = costOf(request);
  return (
    <tr className="align-top [&>td]:px-4 [&>td]:py-3">
      <td>
        <time dateTime={time} className="whitespace-nowrap">
          {timeText(time)}
        </time>
        <div className="mt-1 flex flex-col gap-1 lg:hidden">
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
      <td className="hidden text-right whitespace-nowrap tabular-nums lg:table-cell">{duration}</td>
      <td className="text-right whitespace-nowrap tabular-nums">
        {amount}
        {note && <p className="text-muted-foreground">{note}</p>}
      </td>
    </tr>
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
