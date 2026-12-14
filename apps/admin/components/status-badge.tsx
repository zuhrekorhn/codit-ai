// Modelin durumu. Durumu renk tek başına anlatmaz, adı da yazar.
import type { AdminModel } from "@codit/api-client";

import { STATUS_TEXT } from "@/lib/model-text";

const COLOR: Record<AdminModel["status"], string> = {
  active: "bg-success-muted text-success",
  test: "bg-warning-muted text-warning",
  inactive: "bg-muted text-muted-foreground",
};

export function StatusBadge({ status }: { status: AdminModel["status"] }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${COLOR[status]}`}
    >
      <span aria-hidden className="size-1.5 rounded-full bg-current" />
      {STATUS_TEXT[status]}
    </span>
  );
}
