import { expect, test } from "vitest";

import { createApiClient } from "./index";

// Ağa çıkmayan sahte sunucu: gelen isteği saklar, verilen cevabı döner.
function fakeServer(status: number, body: unknown) {
  const requests: Request[] = [];
  const client = createApiClient({
    baseUrl: "http://gateway.test",
    fetch: async (request) => {
      requests.push(request);
      const type = status < 400 ? "application/json" : "application/problem+json";
      return new Response(JSON.stringify(body), { status, headers: { "content-type": type } });
    },
  });
  return { client, requests };
}

test("istek sözleşmedeki adrese token ile gider, cevap data alanında gelir", async () => {
  const me = {
    user: { id: "u1", display_name: "Ayşe", created_at: "2026-12-12T10:00:00Z" },
    workspaces: [],
    consents_required: [],
  };
  const { client, requests } = fakeServer(200, me);

  const { data, error } = await client.GET("/v1/me", { headers: { Authorization: "Bearer t" } });

  expect(requests[0]?.url).toBe("http://gateway.test/v1/me");
  expect(requests[0]?.headers.get("authorization")).toBe("Bearer t");
  expect(data?.user.display_name).toBe("Ayşe");
  expect(error).toBeUndefined();
});

test("sunucunun hatası fırlatılmaz, code alanıyla error'da gelir", async () => {
  const { client } = fakeServer(401, {
    type: "/problems/profile-required",
    title: "Profile required",
    status: 401,
    code: "profile_required",
    trace_id: "t1",
  });

  const { data, error, response } = await client.GET("/v1/me");

  expect(response.status).toBe(401);
  expect(error?.code).toBe("profile_required");
  expect(data).toBeUndefined();
});

// Bunu asıl deneyen tür kontrolüdür (npm run typecheck). Aşağıdaki çağrı bir gün tür hatası
// vermezse, yani iç uçlar istemciye sızarsa, kontrol kırmızı olur.
test("servislerin kendi aralarındaki uçlar istemcide yoktur", () => {
  const { client } = fakeServer(200, {});

  // @ts-expect-error /internal/ uçları dışarıya kapalı.
  void client.GET("/internal/trial-token-keys");
});
