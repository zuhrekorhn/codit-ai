// @vitest-environment node
import { beforeEach, expect, test, vi } from "vitest";

import { me, problem, servers, startFakeServers } from "@/test/fake-servers";

import { loadConsents, loadVisitor } from "./profile";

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

const terms = {
  consent_type: "terms",
  required: true,
  current_version: "v1",
  document_version: null,
  granted: false,
  updated_at: null,
};
const marketing = { ...terms, consent_type: "marketing", required: false };

function missing(...types: string[]) {
  servers.me = [Response.json({ ...me, consents_required: types })];
}

test("zorunlu onayı eksik olan kullanıcıya sorulacak metinler gelir", async () => {
  missing("terms");
  servers.service = () => Response.json({ items: [terms, marketing] });

  expect(await loadVisitor("erisim")).toEqual({
    status: "consent",
    name: "Ayşe",
    asked: [
      { type: "terms", version: "v1", isRequired: true, isUpdated: false },
      { type: "marketing", version: "v1", isRequired: false, isUpdated: false },
    ],
  });
  expect(servers.calls[1]).toMatchObject({ path: "/v1/me/consents", method: "GET" });
});

test("metin değişince yalnızca o metin yeniden sorulur", async () => {
  missing("terms");
  const decided = { document_version: "v0", granted: true };
  servers.service = () =>
    Response.json({
      items: [
        { ...terms, ...decided },
        { ...terms, consent_type: "privacy_notice", document_version: "v1", granted: true },
        { ...marketing, document_version: "v1" },
      ],
    });

  expect(await loadVisitor("erisim")).toEqual({
    status: "consent",
    name: "Ayşe",
    asked: [{ type: "terms", version: "v1", isRequired: true, isUpdated: true }],
  });
});

test("metni yayımlanmamış bir sürüm onaylatılmaz", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  missing("terms");
  servers.service = () => Response.json({ items: [{ ...terms, current_version: "v999" }] });

  expect(await loadVisitor("erisim")).toEqual({ status: "unavailable" });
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

test("izinler ekranı kullanıcının kararlarını ve metinlerin adını okur", async () => {
  const decidedAt = "2026-12-14T10:00:00Z";
  servers.service = () =>
    Response.json({
      items: [
        { ...terms, document_version: "v1", granted: true, updated_at: decidedAt },
        marketing,
      ],
    });

  expect(await loadConsents("erisim")).toEqual([
    {
      type: "terms",
      title: "Kullanıcı sözleşmesi",
      version: "v1",
      currentVersion: "v1",
      isRequired: true,
      isGranted: true,
      decidedAt,
    },
    {
      type: "marketing",
      title: "Kampanya e-postaları izni",
      version: null,
      currentVersion: "v1",
      isRequired: false,
      isGranted: false,
      decidedAt: null,
    },
  ]);
  expect(servers.calls[0]).toMatchObject({ path: "/v1/me/consents", method: "GET" });
});

test.each([
  ["account hata verirse", () => problem(409, "account_deleted")],
  [
    "metin yayımlanmamışsa",
    () => Response.json({ items: [{ ...marketing, current_version: "v999" }] }),
  ],
])("%s izinler okunamadı sayılır", async (_, service) => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  servers.service = service;

  expect(await loadConsents("erisim")).toBeNull();
});
