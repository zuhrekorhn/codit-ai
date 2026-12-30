// Raporların tablosu: ilk sütun sola, sayılar sağa yaslanır. Dar ekranda yana kayar.
import type { ReactNode } from "react";

// isWhole: satır sayısı belli olan tablo kendi içinde aşağı kaymaz, hepsi görünür.
type Props = { label: string; heads: string[]; isWhole?: boolean; children: ReactNode };

export function SimpleTable({ label, heads, isWhole = false, children }: Props) {
  return (
    // tabIndex: uzun tablo klavyeyle de kaydırılabilir.
    <div
      role="region"
      aria-label={label}
      tabIndex={0}
      className={`overflow-auto rounded-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 ${isWhole ? "" : "max-h-96"}`}
    >
      <table className="w-full text-right tabular-nums">
        <thead className="sticky top-0 bg-card text-muted-foreground">
          <tr className="[&>th]:pb-2 [&>th]:pl-4 [&>th]:font-medium [&>th:first-child]:pl-0 [&>th:first-child]:text-left">
            {heads.map((head) => (
              <th key={head} scope="col">
                {head}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y border-t">{children}</tbody>
      </table>
    </div>
  );
}

// İlk hücre satırın adıdır, diğerleri sayılar. Sonuncusu düğme de olabilir.
export function SimpleRow({ name, cells }: { name: ReactNode; cells: ReactNode[] }) {
  return (
    <tr className="align-top [&>td]:py-3 [&>td]:pl-4 [&>td]:whitespace-nowrap">
      <th scope="row" className="min-w-32 py-3 text-left font-normal wrap-anywhere">
        {name}
      </th>
      {cells.map((cell, index) => (
        <td key={index}>{cell}</td>
      ))}
    </tr>
  );
}
