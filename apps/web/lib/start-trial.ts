// Ziyaretçinin deneme oturumunu açar. Başarılıysa null, değilse hata kodunu döner.
import type { TrialStarted } from "@/app/auth/trial/start/route";

const TIMEOUT_MS = 20_000;

export async function startTrial(prove: () => Promise<string>): Promise<string | null> {
  let turnstileToken;
  try {
    turnstileToken = await prove();
  } catch {
    return "turnstile_failed";
  }
  try {
    const response = await fetch(
      new Request(`${location.origin}/auth/trial/start`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ turnstile_token: turnstileToken }),
        signal: AbortSignal.timeout(TIMEOUT_MS),
      }),
    );
    const body = (await response.json()) as TrialStarted & { code?: string };
    if (!response.ok) return body.code ?? "unknown";
    // Hak bitmişse soruyu göndermeye gerek yok, sunucu da kabul etmezdi.
    return body.messages_remaining > 0 ? null : "trial_exhausted";
  } catch {
    return "unreachable";
  }
}

export async function forgetTrial(): Promise<boolean> {
  try {
    const signal = AbortSignal.timeout(TIMEOUT_MS);
    const request = new Request(`${location.origin}/auth/trial/forget`, { method: "POST", signal });
    return (await fetch(request)).ok;
  } catch {
    return false;
  }
}
