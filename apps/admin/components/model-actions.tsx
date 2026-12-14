"use client";
// Model sayfasında yapılabilen işler: deneme, açma ve kapama. Son denemenin sonucu burada durur,
// çünkü açma penceresi de onu gösterir.
import { useState } from "react";

import type { AdminModel } from "@codit/api-client";

import { ModelStatus } from "./model-status";
import { type Attempt, TryModel } from "./try-model";

export function ModelActions({ model }: { model: AdminModel }) {
  const [attempt, setAttempt] = useState<Attempt>(null);
  // Servis yalnızca metin modellerini deniyor.
  const canTry = model.kind === "text";
  return (
    <>
      {canTry && <TryModel modelId={model.id} attempt={attempt} onAttempt={setAttempt} />}
      <ModelStatus model={model} lastTry={canTry ? lastTryText(attempt) : "Bu tür denenemiyor."} />
    </>
  );
}

function lastTryText(attempt: Attempt) {
  if (attempt === null) return "Bu sayfada denemedin.";
  if (attempt === "running") return "Sürüyor.";
  if (!attempt.ok) return attempt.text;
  return attempt.answer.trim() ? "Model cevap verdi." : "Model bağlandı ama metin yazmadı.";
}
