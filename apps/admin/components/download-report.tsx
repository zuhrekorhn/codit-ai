// Bir tablonun dosyasını indiren bağlantı. Next'in Link'i dosyayı önceden yüklerdi, burada a var.
import { Download } from "lucide-react";

import { Button } from "@codit/ui/components/button";

import type { Report } from "@/lib/report-files";

type Props = { report: Report; name: string; rangeParams: Record<string, string> };

export function DownloadReport({ report, name, rangeParams }: Props) {
  return (
    <Button asChild variant="outline" size="sm">
      <a
        href={`/analitik/indir?${new URLSearchParams({ rapor: report, ...rangeParams })}`}
        aria-label={`${name} raporunu indir`}
      >
        <Download aria-hidden />
        İndir
      </a>
    </Button>
  );
}
