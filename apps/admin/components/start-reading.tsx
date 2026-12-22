"use client";
// Kör okumayı açan düğme.
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@codit/ui/components/button";

import { startReading } from "@/lib/eval-reading";
import { READING_HREF } from "@/lib/eval-text";
import type { Failure } from "@/lib/failure";

import { FailureText } from "./failure";

type Props = { baseline: string; challenger: string; text: string };

export function StartReading({ baseline, challenger, text }: Props) {
  const router = useRouter();
  const [isOpening, setIsOpening] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  async function open() {
    if (isOpening) return;
    setIsOpening(true);
    setFailure(null);
    const opened = await startReading(baseline, challenger);
    if ("id" in opened) return router.push(`${READING_HREF}/${opened.id}`);
    setIsOpening(false);
    setFailure(opened);
  }

  return (
    <div className="flex flex-col items-start gap-1">
      <Button
        aria-disabled={isOpening}
        className="aria-disabled:opacity-50"
        onClick={() => void open()}
      >
        {text}
      </Button>
      <div role="alert" className="empty:hidden">
        {failure && <FailureText failure={failure} />}
      </div>
    </div>
  );
}
