// Panelde yapılan işlemler, en yenisi üstte. Geniş ekranda zaman ve kişi solda durur.
import Link from "next/link";

import type { AuditLog } from "@codit/api-client";

import { actorName } from "@/lib/audit-actors";
import type { Targets } from "@/lib/audit-logs";
import { actionText, type Change, changesOf } from "@/lib/audit-text";
import { EVALS_HREF, READING_HREF } from "@/lib/eval-text";
import { PROVIDER_TEXT } from "@/lib/model-text";
import { type Channel, MODERATION_HREF, type Topic, topicName } from "@/lib/moderation-text";
import { PROMPTS_HREF } from "@/lib/prompt-text";
import type { Provider } from "@/lib/providers";
import { REPORTS_HREF } from "@/lib/reports";
import { ruleName } from "@/lib/rule-text";
import { timeText } from "@/lib/time-text";

// Yeni bir modelin bütün alanları kayıtta yazar. Bundan uzun listeler kapalı gelir.
const OPEN_LIMIT = 5;

type Props = {
  logs: AuditLog[];
  userId: string;
  // İşlemi yapanların adları. Okunamayan kişi burada yoktur.
  actors: Map<string, string>;
  targets: Targets;
  // 1 dolar kaç kredi. Okunamadıysa null.
  rate: number | null;
};
// Tek satırlık ayarlar ve rapor. İşlemin adı neye yapıldığını zaten söyler.
const WITHOUT_TARGET = [
  "spending_limits",
  "welcome_credit",
  "credit_rate",
  "trial_settings",
  "signup_settings",
  "guest_settings",
  "upload_settings",
  "user_report",
];

export function AuditList({ logs, userId, actors, targets, rate }: Props) {
  const nameOf = (id: string) => targets.get(id)?.name ?? id;
  if (logs.length === 0) return <p>Henüz bir işlem yok.</p>;
  return (
    <ol className="divide-y rounded-xl border bg-card text-sm text-card-foreground">
      {logs.map((log) => {
        const changes = changesOf(log, nameOf, rate);
        return (
          <li key={log.id} className="grid gap-x-6 gap-y-2 px-5 py-4 sm:grid-cols-[12rem_1fr]">
            <div className="min-w-0 wrap-anywhere text-muted-foreground">
              <time dateTime={log.occurred_at}>{timeText(log.occurred_at)}</time>
              <p>{personText(log, userId, actors)}</p>
            </div>
            <div className="min-w-0">
              <p className="wrap-anywhere">
                <span className="font-medium">{actionText(log.action)}</span>
                <Target log={log} targets={targets} />
              </p>
              {changes.length > OPEN_LIMIT ? (
                <details className="mt-1">
                  <summary className="w-fit cursor-pointer rounded-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50">
                    {changes.length} alanı göster
                  </summary>
                  <Changes changes={changes} />
                </details>
              ) : (
                <Changes changes={changes} />
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function personText(
  { actor_type, actor_user_id: id }: AuditLog,
  userId: string,
  actors: Map<string, string>,
) {
  if (actor_type === "system") return "Sistem";
  if (id === userId) return "Sen";
  return actorName(id ?? "", actors);
}

function Target({ log, targets }: { log: AuditLog; targets: Targets }) {
  const { target_type: type, target_id: id } = log;
  if (WITHOUT_TARGET.includes(type)) return null;
  const target = targets.get(id);
  const href = hrefOf(type, id) ?? target?.href;
  const name = nameFor(type, id) ?? target?.name ?? id;
  return (
    <>
      {": "}
      {href ? (
        <Link href={href} className="underline underline-offset-2">
          {name}
        </Link>
      ) : (
        name
      )}
    </>
  );
}

// Sınavın ve okumanın adı yoktur, kimliği de okuyana bir şey söylemez.
function nameFor(type: string, id: string) {
  if (type === "routing_rule") return ruleName(id);
  if (type === "provider") return PROVIDER_TEXT[id as Provider];
  if (type === "eval_run") return "sınavın sayfası";
  if (type === "eval_reading") return "okumanın sayfası";
  if (type === "moderation_topic") {
    const [channel, topic] = id.split("/") as [Channel, Topic];
    return topicName(channel, topic);
  }
  // Şikâyetler sayfası da bu kısa kimliği yazar.
  if (type === "report") return `Mesaj ${id.slice(0, 8)}`;
  return undefined;
}

// Bunların sayfası kaydın kendisinden bulunur.
function hrefOf(type: string, id: string) {
  if (type === "model") return `/modeller/${id}`;
  if (type === "user") return `/kullanicilar/${id}`;
  if (type === "provider") return `/saglayicilar/${id}`;
  if (type === "system_prompt") return `${PROMPTS_HREF}/${id}`;
  if (type === "eval_run") return `${EVALS_HREF}/${id}`;
  if (type === "eval_reading") return `${READING_HREF}/${id}`;
  if (type === "report") return `${REPORTS_HREF}?durum=bakilan`;
  if (type === "moderation_topic") return MODERATION_HREF;
  return undefined;
}

function Changes({ changes }: { changes: Change[] }) {
  return (
    <ul role="list" className="mt-1 grid gap-1 text-muted-foreground">
      {changes.map(({ label, before, after }) => (
        <li key={label} className="wrap-anywhere">
          {label}: {before !== undefined && <del>{before}</del>}{" "}
          {after !== undefined && <ins className="text-foreground no-underline">{after}</ins>}
        </li>
      ))}
    </ul>
  );
}
