// Sistem sağlığının özeti: genel durum, düzeltilmesi gerekenler ve son kontrolün saati.
import type { SystemHealth } from "@codit/api-client";
import { CircleAlert, CircleCheck, CircleHelp } from "lucide-react";

import { hasUnknown, problemsOf } from "@/lib/health-text";

const TIME = new Intl.DateTimeFormat("tr", { timeStyle: "medium", timeZone: "Europe/Istanbul" });

export function HealthSummary({ health }: { health: SystemHealth }) {
  const problems = problemsOf(health);
  const isUnknown = hasUnknown(health);
  return (
    <section className="flex flex-col gap-3 rounded-xl border bg-card p-5 text-sm text-card-foreground">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h2 className="flex items-center gap-2 text-lg font-semibold">
          {overall(problems.length, isUnknown)}
        </h2>
        <p className="text-muted-foreground tabular-nums">
          Son kontrol {TIME.format(new Date(health.checked_at))}
        </p>
      </div>
      {problems.length > 0 && (
        <ul className="flex list-disc flex-col gap-1 pl-5">
          {problems.map((problem) => (
            <li key={problem}>{problem}</li>
          ))}
        </ul>
      )}
      {isUnknown && (
        <p className="text-muted-foreground">
          Bazı parçaların durumu öğrenilemedi, çünkü onu bildirecek parça cevap vermedi. Aşağıda
          Bilinmiyor yazarlar.
        </p>
      )}
    </section>
  );
}

function overall(problemCount: number, isUnknown: boolean) {
  if (problemCount > 0) {
    return (
      <>
        <CircleAlert aria-hidden className="size-5 text-destructive" />
        {problemCount} sorun var
      </>
    );
  }
  if (isUnknown) {
    return (
      <>
        <CircleHelp aria-hidden className="size-5 text-muted-foreground" />
        Durum tam bilinmiyor
      </>
    );
  }
  return (
    <>
      <CircleCheck aria-hidden className="size-5 text-success" />
      Her şey çalışıyor
    </>
  );
}
