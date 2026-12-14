// @vitest-environment node
// Onay ekranındaki formun kaydedilmesi.
import { sealData } from "iron-session";
import { beforeEach, expect, test, vi } from "vitest";

import {
  cookiesOf,
  problem,
  readSession,
  servers,
  SESSION_SECRET,
  startFakeServers,
  WEB,
} from "@/test/fake-servers";

import { POST } from "./route";

let saved: { authorization: string | null; body: unknown }[];

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  saved = [];
  servers.service = async (request) => {
    const authorization = request.headers.get("authorization");
    saved.push({ authorization, body: await request.json() });
    return Response.json({ items: [] }, { status: 201 });
  };
});

const IN_FIVE_MINUTES = 5 * 60_000;

const CONSENT_SCREEN = [
  ["document", "terms:v1"],
  ["document", "marketing:v1"],
  ["granted", "terms"],
];

async function submit({
  origin = WEB,
  expiresIn = IN_FIVE_MINUTES,
  loggedIn = true,
  query = "",
  fields = CONSENT_SCREEN,
} = {}) {
  const session = {
    accessToken: "erisim",
    refreshToken: "yenileme",
    expiresAt: Date.now() + expiresIn,
  };
  const cookie = `codit_session=${await sealData(session, { password: SESSION_SECRET })}`;
  const body = new URLSearchParams(fields);
  const headers = { origin, ...(loggedIn && { cookie }) };
  return POST(new Request(`${WEB}/auth/consents${query}`, { method: "POST", body, headers }));
}

test("işaretli kutu evet, boş kutu hayır olarak tek istekte kaydedilir", async () => {
  const response = await submit();

  expect(saved).toEqual([
    {
      authorization: "Bearer erisim",
      body: {
        consents: [
          { consent_type: "terms", document_version: "v1", granted: true },
          { consent_type: "marketing", document_version: "v1", granted: false },
        ],
      },
    },
  ]);
  expect([response.status, response.headers.get("location")]).toEqual([303, `${WEB}/`]);
});

test("kayıttan sonra token yenilenir", async () => {
  const response = await submit();

  expect(await readSession(cookiesOf(response))).toMatchObject({ accessToken: "erisim-1" });
});

test("metni uzun uzun okuyan kullanıcının süresi dolan token'ı önce yenilenir", async () => {
  await submit({ expiresIn: -1 });

  expect(saved[0]?.authorization).toBe("Bearer erisim-1");
});

test("kaydedilemezse ekrana hatayla dönülür", async () => {
  servers.service = () => problem(422, "outdated_document_version");

  const response = await submit();

  expect([response.status, response.headers.get("location")]).toEqual([303, `${WEB}/?onay=hata`]);
});

test("onay kaydolduktan sonra Keycloak'a ulaşılamazsa kullanıcı devam eder", async () => {
  servers.keycloakDown = true;

  const response = await submit();

  expect(saved).toHaveLength(1);
  expect(response.headers.get("location")).toBe(`${WEB}/`);
});

test("başka bir siteden gelen form kaydedilmez", async () => {
  const response = await submit({ origin: "https://kotu.example" });

  expect(response.status).toBe(403);
  expect(servers.calls).toEqual([]);
});

test("oturumu bitmiş kullanıcı ana sayfaya döner", async () => {
  const response = await submit({ loggedIn: false });

  expect(response.headers.get("location")).toBe(`${WEB}/`);
  expect(servers.calls).toEqual([]);
});

const REVOKE = { query: "?ekran=izinler", fields: [["document", "marketing:v1"]] };

test("izinler ekranından geri alınan izin kaydedilir ve aynı izne dönülür", async () => {
  const response = await submit(REVOKE);

  expect(saved[0]?.body).toEqual({
    consents: [{ consent_type: "marketing", document_version: "v1", granted: false }],
  });
  expect(response.headers.get("location")).toBe(
    `${WEB}/hesap/izinler?kaydedildi=marketing#marketing`,
  );
});

test("izinler ekranındaki değişiklik kaydedilemezse o ekrana hatayla dönülür", async () => {
  servers.service = () => problem(422, "outdated_document_version");

  const response = await submit(REVOKE);

  expect(response.headers.get("location")).toBe(`${WEB}/hesap/izinler?izin=hata`);
});

test("adreste yazan başka bir ekrana gidilmez", async () => {
  const response = await submit({ query: "?ekran=https://kotu.example" });

  expect(response.headers.get("location")).toBe(`${WEB}/`);
});
