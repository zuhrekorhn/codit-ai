// Renkli durum etiketi. Durumu renk tek başına anlatmaz, adı da yazar.
import type { ReactNode } from "react";

import type { AdminModel } from "@codit/api-client";

import { STATUS_TEXT } from "@/lib/model-text";

const COLOR = {
  success: "bg-success-muted text-success",
  warning: "bg-warning-muted text-warning",
  muted: "bg-muted text-muted-foreground",
  danger: "bg-destructive/10 text-destructive",
};

type Tone = keyof typeof COLOR;

const STATUS_TONE: Record<AdminModel["status"], Tone> = {
  active: "success",
  test: "warning",
  inactive: "muted",
};

export function StatusBadge({ status }: { status: AdminModel["status"] }) {
  return <Badge tone={STATUS_TONE[status]}>{STATUS_TEXT[status]}</Badge>;
}

export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${COLOR[tone]}`}
    >
      <span aria-hidden className="size-1.5 rounded-full bg-current" />
      {children}
    </span>
  );
}
