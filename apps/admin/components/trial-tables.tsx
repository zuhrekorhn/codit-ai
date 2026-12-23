// Denemelerin tabloları: önce işin türü, sonra tek tek ölçümler.
import Link from "next/link";

import type { TrialUsage } from "@codit/api-client";

import { PEOPLE, personOf, REAL_MODELS, requestsHref } from "@/lib/request-filters";
import { timeText } from "@/lib/time-text";
import { tokenCountText } from "@/lib/token-count";
import { shareText, spentText } from "@/lib/usage-text";

import { Card } from "./card";
import { SimpleRow, SimpleTable } from "./simple-table";

// onlyReal: sayılarda sahte modeller yok, açılan kayıtlarda da olmasın.
type Props = { trials: TrialUsage[]; rangeParams: Record<string, string>; onlyReal: boolean };

const LINK =
  "rounded-sm font-medium underline underline-offset-2 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50";

const costOf = (trials: TrialUsage[]) => trials.reduce((sum, trial) => sum + trial.total_cost, 0);

export function TrialTables({ trials, ...rest }: Props) {
  const runs = trials.filter(({ run_name: run }) => run !== null);
  return (
    <>
      <Trials
        title="İşe göre"
        note="Satıra basınca o işin istekleri tek tek açılır."
        trials={byOrigin(trials)}
        total={costOf(trials)}
        {...rest}
      />
      {runs.length > 0 && (
        <Trials
          title="Ölçüm betikleri"
          note="Yukarıdaki ölçüm betikleri satırının dökümü. Her ölçüm bir satırdır."
          trials={runs}
          total={costOf(runs)}
          {...rest}
        />
      )}
    </>
  );
}

// Ölçümler tek satırda toplanır, diğer işlerin zaten birer satırı var.
function byOrigin(trials: TrialUsage[]): TrialUsage[] {
  const rows = new Map<string, TrialUsage>();
  for (const trial of trials) {
    const row = rows.get(trial.origin);
    rows.set(trial.origin, row ? merged(row, trial) : { ...trial, run_name: null });
  }
  return [...rows.values()].sort((one, other) => other.total_cost - one.total_cost);
}

const merged = (one: TrialUsage, other: TrialUsage): TrialUsage => ({
  ...one,
  request_count: one.request_count + other.request_count,
  failed_count: one.failed_count + other.failed_count,
  unknown_cost_count: one.unknown_cost_count + other.unknown_cost_count,
  input_tokens: one.input_tokens + other.input_tokens,
  output_tokens: one.output_tokens + other.output_tokens,
  total_cost: one.total_cost + other.total_cost,
  last_at: Date.parse(one.last_at) > Date.parse(other.last_at) ? one.last_at : other.last_at,
});

type TableProps = Props & { title: string; note: string; total: number };

function Trials({ title, note, trials, total, rangeParams, onlyReal }: TableProps) {
  return (
    <Card title={title} note={note}>
      <SimpleTable
        label={`${title} tablosu`}
        heads={["Ad", "Tutar", "Pay", "İstek", "Hata", "Giriş token", "Çıkış token", "Son istek"]}
      >
        {trials.map((trial) => {
          const person = personOf(trial.origin);
          const run = trial.run_name ?? undefined;
          const model = onlyReal ? REAL_MODELS : undefined;
          return (
            <SimpleRow
              key={run ?? trial.origin}
              name={
                <Link href={requestsHref(rangeParams, { person, run, model })} className={LINK}>
                  {run ?? PEOPLE.find(({ key }) => key === person)?.name}
                </Link>
              }
              cells={[
                spentText(trial),
                shareText(trial.total_cost, total),
                tokenCountText(trial.request_count),
                tokenCountText(trial.failed_count),
                tokenCountText(trial.input_tokens),
                tokenCountText(trial.output_tokens),
                timeText(trial.last_at),
              ]}
            />
          );
        })}
      </SimpleTable>
    </Card>
  );
}
