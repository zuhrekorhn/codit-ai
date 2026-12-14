// @vitest-environment node
import { sealData } from "iron-session";
import { cookies } from "next/headers";
import { beforeEach, expect, test, vi } from "vitest";

import { jwt, SESSION_SECRET, startFakeServers } from "@/test/fake-servers";

import { loadAccess } from "./admin";

vi.mock("next/headers", () => ({ cookies: vi.fn() }));

beforeEach(startFakeServers);

async function withCookie(name: string, value: string) {
  const get = (asked: string) => (asked === name ? { name, value } : undefined);
  vi.mocked(cookies).mockResolvedValue({ get, set: vi.fn() } as never);
  return loadAccess();
}

const session = { accessToken: jwt({ roles: ["admin"], uid: "u1", wids: ["w1"] }) };

test("yetki panelin oturum çerezindeki token'dan okunur", async () => {
  const sealed = await sealData(session, { password: SESSION_SECRET });

  expect(await withCookie("codit_admin_session", sealed)).toBe("ready");
  expect(await withCookie("codit_session", sealed)).toBe("anonymous");
});

test("başka bir sırla yazılmış çerez kabul edilmez", async () => {
  const forged = await sealData(session, { password: "baska-bir-sir-en-az-otuz-iki-karakter" });

  expect(await withCookie("codit_admin_session", forged)).toBe("anonymous");
});
