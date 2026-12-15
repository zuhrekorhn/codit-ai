// Ziyaretçiye deneme oturumu açar ve misafir token'ını çereze yazar. Token cevapta dönmez.
import { logError } from "@codit/bff/log";
import { problem } from "@codit/bff/problem";
import { webCookies } from "iron-session";

import { config, gatewayClient, getDevice, getTrial } from "@/lib/bff";

export type TrialStarted = { messages_remaining: number };

export async function POST(request: Request) {
  if (request.headers.get("origin") !== config.appUrl()) return problem(403, "forbidden");
  const { turnstile_token } = await request.json().catch(() => ({}));
  if (typeof turnstile_token !== "string") return problem(422, "validation_failed");

  const headers = new Headers();
  const cookies = webCookies(request, headers);
  const device = await getDevice(cookies);
  device.id ??= crypto.randomUUID();
  try {
    const { data, error, response } = await gatewayClient(undefined).POST("/v1/trial-sessions", {
      body: { turnstile_token, device_id: device.id },
    });
    if (error) return problem(response.status, error.code);
    // Çerezin ömrü her kullanımda uzar, yoksa hak 7 günde bir kendiliğinden yenilenirdi.
    await device.save();
    const trial = await getTrial(cookies);
    trial.token = data.trial_token;
    trial.draftId = undefined;
    await trial.save();
    const body: TrialStarted = { messages_remaining: data.messages_remaining };
    return Response.json(body, { headers });
  } catch (error) {
    logError("trial_start_failed", error);
    return problem(502, "service_unavailable");
  }
}
