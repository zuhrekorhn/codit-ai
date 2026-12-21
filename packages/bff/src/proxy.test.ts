// Sayfalardan önce çalışan proxy'nin güvenlik başlığını hangi cevaplara yazdığını dener.
import { NextRequest } from "next/server";
import { beforeEach, expect, test, vi } from "vitest";

import { createConfig } from "./config";
import { createProxy } from "./proxy";

beforeEach(() => {
  vi.stubEnv("APP_URL", "http://localhost:3000");
  vi.stubEnv("KEYCLOAK_ISSUER", "http://127.0.0.1:8080/realms/codit");
});

function proxy() {
  const names = { appUrl: "APP_URL", sessionSecret: "SECRET", clientSecret: "CLIENT_SECRET" };
  return createProxy({
    config: createConfig(names),
    // Oturumu olmayan ziyaretçi: token yenilenmez.
    getSession: (async () => ({})) as never,
    refreshLogin: vi.fn(),
  });
}

test("sayfanın cevabına güvenlik kuralı yazılır", async () => {
  const response = await proxy()(new NextRequest("http://localhost:3000/sohbet/c1"));

  expect(response.headers.get("content-security-policy")).toContain("default-src 'self'");
});

test("/api cevabının kuralı ucun kendisine kalır, görselin sandbox kuralı ezilmez", async () => {
  const path = "/api/v1/workspaces/w1/files/f1/content";

  const response = await proxy()(new NextRequest(`http://localhost:3000${path}`));

  expect(response.headers.get("content-security-policy")).toBeNull();
});
