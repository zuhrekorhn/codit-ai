// Bir tutarın parçaları: adı, tutarı, payı ve pay kadar dolu bir çubuk.
import Link from "next/link";

import { shareText, shortUsdText } from "@/lib/usage-text";

// href: parçanın ayrıntısı.
type Part = { name: string; note: string; cost: number; href?: string };
type Props = { parts: Part[]; total: number };

export function CostBars({ parts, total }: Props) {
  return (
    <ul role="list" className="flex flex-col gap-4">
      {parts.map(({ name, note, cost, href }) => (
        <li key={name}>
          <div className="flex items-baseline justify-between gap-4">
            {href ? (
              <Link
                href={href}
                className="rounded-sm font-medium underline underline-offset-2 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
              >
                {name}
              </Link>
            ) : (
              <span className="font-medium">{name}</span>
            )}
            <span className="text-right whitespace-nowrap tabular-nums">
              {shortUsdText(cost)}{" "}
              <span className="inline-block min-w-14 text-muted-foreground">
                {shareText(cost, total)}
              </span>
            </span>
          </div>
          <p className="text-muted-foreground">{note}</p>
          <div aria-hidden className="mt-1.5 h-2 rounded-full bg-muted">
            <div
              className="h-full rounded-full bg-primary"
              style={{ width: `${total === 0 ? 0 : (cost / total) * 100}%` }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}
