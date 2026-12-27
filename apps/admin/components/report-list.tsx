// Şikâyetlerin listesi. Cevabın kendisi burada yoktur, servis onu göndermez.
import Link from "next/link";

import type { AdminReport } from "@codit/api-client";

import { REPORT_REASONS } from "@/lib/reports";
import { timeText } from "@/lib/time-text";
import type { Owner } from "@/lib/workspace-owners";

import { ReviewReport } from "./review-report";

type Props = {
  reports: AdminReport[];
  // Modelin kimliğinden adı.
  names: Map<string, string>;
  // null: üyelerin adları okunamadı.
  owners: Map<string, Owner> | null;
};

const LINK =
  "rounded-sm underline underline-offset-2 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50";

export function ReportList({ reports, names, owners }: Props) {
  return (
    <ol
      aria-label="Şikâyetler"
      className="divide-y rounded-xl border bg-card text-sm text-card-foreground"
    >
      {reports.map((report) => (
        <li
          key={report.message_id}
          className="grid gap-x-6 gap-y-2 px-5 py-4 sm:grid-cols-[12rem_1fr]"
        >
          <div className="text-muted-foreground">
            <time dateTime={report.created_at}>{timeText(report.created_at)}</time>
            {/* İşlem geçmişindeki kayıt da bu kısa kimliği yazar. */}
            <p>Mesaj {report.message_id.slice(0, 8)}</p>
          </div>
          <div className="flex min-w-0 flex-wrap items-start justify-between gap-x-4 gap-y-2">
            <div className="min-w-0 flex-1 basis-60 wrap-anywhere">
              <p className="font-medium">{REPORT_REASONS[report.reason]}</p>
              <p className="text-muted-foreground">
                <Model id={report.model_id} names={names} />
                {report.kind === "image" && " (görsel)"}
                {" · "}
                <Member owner={owners?.get(report.workspace_id)} />
              </p>
              {report.note !== null && <p className="mt-2 whitespace-pre-wrap">{report.note}</p>}
              {report.is_note_unreadable && (
                <p className="mt-2 text-destructive">Not var ama şifresi açılamadı.</p>
              )}
            </div>
            <ReviewReport messageId={report.message_id} isReviewed={report.reviewed_at !== null} />
          </div>
        </li>
      ))}
    </ol>
  );
}

function Model({ id, names }: { id: string | null; names: Map<string, string> }) {
  if (id === null) return "Model belli değil";
  return (
    <Link href={`/modeller/${id}`} className={LINK}>
      {names.get(id) ?? id}
    </Link>
  );
}

function Member({ owner }: { owner?: Owner }) {
  if (!owner) return "Üyenin adı okunamadı";
  return (
    <Link href={`/kullanicilar/${owner.user_id}`} className={LINK}>
      {owner.is_deleted ? "Silinmiş hesap" : owner.display_name}
    </Link>
  );
}
