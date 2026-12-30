// Sistem sağlığının ayrıntıları: servisler, ortak altyapı ve olay kuyrukları.
import type { SystemHealth } from "@codit/api-client";

import { countText, DEPENDENCY, outboxText, SERVICE_NAME, workerOf } from "@/lib/health-text";

import { Card } from "./card";
import { HealthBadge, WorkerBadge } from "./health-badge";
import { SimpleRow, SimpleTable } from "./simple-table";

export function HealthTables({ health }: { health: SystemHealth }) {
  return (
    <>
      <Card
        title="Servisler"
        note="Arka plan süreci, servisin olaylarını taşıyan ve zamanlı işlerini yapan ayrı programdır."
      >
        <SimpleTable
          label="Servisler"
          isWhole
          heads={["Servis", "Durum", "Arka plan süreci", "Gönderilmeyi bekleyen olay"]}
        >
          {health.services.map((service) => (
            <SimpleRow
              key={service.name}
              name={<Name title={SERVICE_NAME[service.name]} note={service.name} />}
              cells={[
                <HealthBadge key="status" status={service.status} />,
                <WorkerBadge key="worker" status={workerOf(health, service.name)} />,
                outboxText(service),
              ]}
            />
          ))}
        </SimpleTable>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Altyapı" note="Servislerin ortak kullandığı parçalar.">
          <SimpleTable label="Altyapı" isWhole heads={["Parça", "Durum"]}>
            {health.dependencies.map(({ name, status }) => (
              <SimpleRow
                key={name}
                name={<Name title={DEPENDENCY[name].name} note={DEPENDENCY[name].job} />}
                cells={[<HealthBadge key="status" status={status} />]}
              />
            ))}
          </SimpleTable>
        </Card>
        <Card
          title="Olay kuyrukları"
          note="İşlenemeyen olay, beş kez denendikten sonra kenara ayrılan olaydır. Kendiliğinden düzelmez."
        >
          <SimpleTable
            label="Olay kuyrukları"
            isWhole
            heads={["Dinleyen", "Bekleyen", "İşlenemeyen"]}
          >
            {health.queues.map(({ service, waiting, dead_lettered }) => (
              <SimpleRow
                key={service}
                name={SERVICE_NAME[service]}
                cells={[
                  countText(waiting),
                  <span
                    key="dead"
                    className={dead_lettered ? "font-semibold text-destructive" : undefined}
                  >
                    {countText(dead_lettered)}
                  </span>,
                ]}
              />
            ))}
          </SimpleTable>
        </Card>
      </div>
    </>
  );
}

function Name({ title, note }: { title: string; note: string }) {
  return (
    <>
      {title}
      <span className="block text-xs text-muted-foreground">{note}</span>
    </>
  );
}
