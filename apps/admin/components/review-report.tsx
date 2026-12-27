"use client";
// "Bakıldı" düğmesi. İşaretlenen satır yerinde kalır, böylece liste okunurken kaymaz.
import { useState } from "react";

import { Button } from "@codit/ui/components/button";

import type { Failure } from "@/lib/failure";
import { reviewReport } from "@/lib/review-report";

import { FailureText } from "./failure";
import { Badge } from "./status-badge";

type Props = { messageId: string; isReviewed: boolean };

export function ReviewReport({ messageId, isReviewed }: Props) {
  const [isDone, setIsDone] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  async function review() {
    if (isSaving) return;
    setIsSaving(true);
    setFailure(null);
    const failed = await reviewReport(messageId);
    setIsSaving(false);
    setFailure(failed);
    setIsDone(failed === null);
  }

  if (isReviewed) return <Badge tone="muted">Bakıldı</Badge>;
  if (isDone) {
    return (
      // Düğme kaybolunca klavye sayfanın başına dönmesin diye odak buraya geçer.
      <span ref={(label) => label?.focus()} tabIndex={-1} className="rounded-full outline-none">
        <Badge tone="success">Bakıldı</Badge>
      </span>
    );
  }
  return (
    <>
      <Button
        variant="outline"
        size="sm"
        aria-disabled={isSaving}
        className="aria-disabled:opacity-50"
        onClick={() => void review()}
      >
        Bakıldı işaretle
      </Button>
      {failure && (
        <div role="alert" className="basis-full">
          <FailureText failure={failure} />
        </div>
      )}
    </>
  );
}
