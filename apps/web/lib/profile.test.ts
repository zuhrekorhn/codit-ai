// @vitest-environment node
import { beforeEach, expect, test } from "vitest";

import { problem, servers, startFakeServers } from "@/test/fake-servers";

import { loadVisitor } from "./profile";

beforeEach(startFakeServers);

test("oturum yoksa servise gidilmez", async () => {
  expect(await loadVisitor(undefined)).toEqual({ status: "anonymous" });
  expect(servers.calls).toEqual([]);
});

test("ad ve çalışma alanı account'tan gelir", async () => {
  expect(await loadVisitor("erisim")).toEqual({
    status: "ready",
    name: "Ayşe",
    workspaceId: "w1",
  });
  expect(servers.calls[0]).toMatchObject({ path: "/v1/me", authorization: "Bearer erisim" });
});

test.each([
  ["profil henüz açılmadı", 401, "profile_required", "preparing"],
  ["token geçersiz", 401, "unauthenticated", "unavailable"],
  ["hesap silinmiş", 409, "account_deleted", "unavailable"],
])("%s", async (_, status, code, expected) => {
  servers.me = [problem(status, code)];

  expect(await loadVisitor("erisim")).toEqual({ status: expected });
  expect(servers.calls).toHaveLength(1); // kesin cevaplar tekrar denenmez
});

test("gateway'in HTML hata sayfası da sayfayı düşürmez", async () => {
  servers.me = Array.from(
    { length: 3 },
    () => new Response("<h1>Bad Gateway</h1>", { status: 502 }),
  );

  expect(await loadVisitor("erisim")).toEqual({ status: "unavailable" });
  expect(servers.calls).toHaveLength(3);
});
