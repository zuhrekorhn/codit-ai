// @vitest-environment node
// Sayfaların çağırdığı yetki kontrolünü gerçek oturum çereziyle dener.
import { sealData } from "iron-session";
import { cookies } from "next/headers";
import { beforeEach, expect, test, vi } from "vitest";

import { jwt, servers, SESSION_SECRET, startFakeServers } from "@/test/fake-servers";

import { loadAdmin } from "./admin";

vi.mock("next/headers", () => ({ cookies: vi.fn() }));

beforeEach(startFakeServers);

const PROFILE = { uid: "u1", wids: ["w1"] };
const ADMIN_TOKEN = jwt({ roles: ["admin"], acr: "mfa", ...PROFILE });

async function withCookie(name: string, accessToken: string, password = SESSION_SECRET) {
  const value = await sealData({ accessToken }, { password });
  const get = (asked: string) => (asked === name ? { name, value } : undefined);
  vi.mocked(cookies).mockResolvedValue({ get, set: vi.fn() } as never);
  return loadAdmin();
}

test("admin kendi token'ıyla servislere ulaşır", async () => {
  const admin = await withCookie("codit_admin_session", ADMIN_TOKEN);
  if (admin.access !== "ready") throw new Error("admin girebilmeliydi");
  await admin.client.GET("/v1/admin/models");

  expect(admin.userId).toBe("u1");
  expect(servers.calls[0]!.authorization).toBe(`Bearer ${ADMIN_TOKEN}`);
});

// client yoksa sayfa servise istek yollayamaz.
test.each([
  ["forbidden", jwt({ roles: ["user"], ...PROFILE })],
  ["code-missing", jwt({ roles: ["admin"], ...PROFILE })],
  ["preparing", jwt({ roles: ["admin"], acr: "mfa" })],
])("%s durumunda sayfaya servis istemcisi verilmez", async (access, token) => {
  expect(await withCookie("codit_admin_session", token)).toEqual({ access });
});

test("sitenin çerezi ve başka bir sırla yazılmış çerez kabul edilmez", async () => {
  const otherSecret = "baska-bir-sir-en-az-otuz-iki-karakter";

  expect(await withCookie("codit_session", ADMIN_TOKEN)).toEqual({ access: "anonymous" });
  expect(await withCookie("codit_admin_session", ADMIN_TOKEN, otherSecret)).toEqual({
    access: "anonymous",
  });
});
