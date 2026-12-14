// Keycloak kısa süre kapanınca ya da hata verince olanları dener.
import { beforeEach, expect, test, vi } from "vitest";

import { createConfig } from "./config";
import { createKeycloak, isLoginOver } from "./keycloak";

const ISSUER = "http://127.0.0.1:8080/realms/codit";
const answer = vi.fn<(path: string) => Response>();

beforeEach(() => {
  vi.stubEnv("APP_URL", "http://localhost:3000");
  vi.stubEnv("KEYCLOAK_ISSUER", ISSUER);
  vi.stubEnv("CLIENT_SECRET", "test-sirri");
  vi.stubGlobal("fetch", async (url: string | URL) => answer(new URL(url).pathname));
});

function keycloak() {
  const names = { appUrl: "APP_URL", sessionSecret: "SECRET", clientSecret: "CLIENT_SECRET" };
  return createKeycloak(createConfig(names), "codit-test");
}

const endpoints = () =>
  Response.json({
    issuer: ISSUER,
    authorization_endpoint: `${ISSUER}/auth`,
    token_endpoint: `${ISSUER}/token`,
  });

test("Keycloak açılınca giriş yeniden çalışır, sunucuyu yeniden başlatmak gerekmez", async () => {
  const { startLogin } = keycloak();
  answer.mockImplementationOnce(() => new Response("", { status: 503 }));
  await expect(startLogin()).rejects.toThrow();

  answer.mockImplementation(endpoints);
  const { url } = await startLogin();

  expect(url.searchParams.get("client_id")).toBe("codit-test");
});

test.each([
  ["invalid_grant", true],
  // Yanlış sır gibi bizim hatamız. Kullanıcı bu yüzden girişini kaybetmemeli.
  ["invalid_client", false],
])("yenilemede %s gelirse oturum bitmiş sayılır mı: %s", async (code, expected) => {
  const refused = () => Response.json({ error: code }, { status: 400 });
  answer.mockImplementation((path) => (path.endsWith("/token") ? refused() : endpoints()));

  const error = await keycloak()
    .refreshLogin("yenileme")
    .catch((caught: unknown) => caught);

  expect(error).toBeInstanceOf(Error);
  expect(isLoginOver(error)).toBe(expected);
});
