// Misafirin oturumunu açan, hesaba bağlayan ve bırakan istekler.
import type { TrialClaimed } from "@/app/auth/trial/claim/route";
import type { TrialStarted } from "@/app/auth/trial/start/route";

const TIMEOUT_MS = 20_000;
// Sunucu account'u ve chat'i tekrar denemeleriyle çağırır.
const CLAIM_TIMEOUT_MS = 60_000;

// Başarılıysa null, değilse hata kodunu döner.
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

// Sohbeti giriş yapan kişinin hesabına geçirir. Olmazsa null döner, yeniden istenebilir.
export async function claimTrial(): Promise<TrialClaimed | null> {
  try {
    const signal = AbortSignal.timeout(CLAIM_TIMEOUT_MS);
    const request = new Request(`${location.origin}/auth/trial/claim`, { method: "POST", signal });
    const response = await fetch(request);
    return response.ok ? ((await response.json()) as TrialClaimed) : null;
  } catch {
    return null;
  }
}
