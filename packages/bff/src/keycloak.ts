// Keycloak ile konuşan tek dosya. Kuralları ADR 0012'de.
import * as client from "openid-client";

import type { Config } from "./config";
import type { LoginAttempt, Session } from "./session";

const TIMEOUT_SECONDS = 5;

// clientId: uygulamanın Keycloak'taki adı, ör. "codit-web".
// alwaysAskPassword: oturumu açık olan kullanıcı da her girişte parolasını girer.
export function createKeycloak(
  config: Config,
  clientId: string,
  { alwaysAskPassword = false } = {},
) {
  let cached: Promise<client.Configuration> | undefined;

  // Keycloak'ın uçlarını kendi yayınladığı belgeden okur. Bir kez okur ve saklar.
  // Okuyamazsa saklamaz, sonraki istek yeniden dener.
  function keycloak() {
    cached ??= discover().catch((error) => {
      cached = undefined;
      throw error;
    });
    return cached;
  }

  function discover() {
    const issuer = config.issuer();
    const isLocal = ["127.0.0.1", "localhost"].includes(issuer.hostname);
    return client.discovery(
      issuer,
      clientId,
      undefined,
      client.ClientSecretPost(config.clientSecret()),
      // HTTPS'siz Keycloak'a yalnızca yerelde izin var.
      { timeout: TIMEOUT_SECONDS, execute: isLocal ? [client.allowInsecureRequests] : [] },
    );
  }

  function redirectUri() {
    return `${config.appUrl()}/auth/callback`;
  }

  // returnTo verilirse oturumu açık olan kullanıcıya da parola sorulur, girişten sonra oraya
  // dönülür. Bu adres yalnızca kendi kodumuzdan gelir, istekten okunmaz.
  async function startLogin({ returnTo }: { returnTo?: string } = {}) {
    const state = client.randomState();
    const nonce = client.randomNonce();
    const codeVerifier = client.randomPKCECodeVerifier();
    const url = client.buildAuthorizationUrl(await keycloak(), {
      redirect_uri: redirectUri(),
      scope: "openid",
      state,
      nonce,
      code_challenge: await client.calculatePKCECodeChallenge(codeVerifier),
      code_challenge_method: "S256",
      ...((returnTo || alwaysAskPassword) && { prompt: "login" }),
    });
    // returnTo boşken de yazılır ki yarım kalmış bir denemenin adresi çerezde kalmasın.
    return { url, attempt: { state, nonce, codeVerifier, startedAt: Date.now(), returnTo } };
  }

  // Dönüş adresindeki kodu token'a çevirir. Kod tek kullanımlıktır, hata olursa tekrarlanmaz.
  async function finishLogin(
    query: string,
    attempt: Omit<LoginAttempt, "returnTo">,
  ): Promise<Session> {
    const tokens = await client.authorizationCodeGrant(
      await keycloak(),
      new URL(redirectUri() + query),
      {
        expectedState: attempt.state,
        expectedNonce: attempt.nonce,
        pkceCodeVerifier: attempt.codeVerifier,
        // prompt=login adresten silinebilir. Bu yüzden parolanın bu giriş başladıktan sonra
        // girildiğine de bakılır. Sabit bir süre yetmezdi, biraz önceki parolayı kabul ederdi.
        ...(alwaysAskPassword && { maxAge: secondsSince(attempt.startedAt) }),
      },
    );
    return toSession(tokens);
  }

  async function refreshLogin(refreshToken: string): Promise<Session> {
    return toSession(await client.refreshTokenGrant(await keycloak(), refreshToken));
  }

  // Kullanıcının Keycloak'taki oturumunu kapatır. Yenileme token'ı da geçersiz olur.
  async function endLogin(refreshToken: string) {
    const endpoint = (await keycloak()).serverMetadata().end_session_endpoint;
    if (!endpoint) throw new Error("Keycloak çıkış adresini yayınlamıyor");
    const response = await fetch(endpoint, {
      method: "POST",
      body: new URLSearchParams({
        client_id: clientId,
        client_secret: config.clientSecret(),
        refresh_token: refreshToken,
      }),
      signal: AbortSignal.timeout(TIMEOUT_SECONDS * 1000),
    });
    if (!response.ok) throw new Error(`Keycloak çıkışı reddetti: ${response.status}`);
  }

  return { startLogin, finishLogin, refreshLogin, endLogin };
}

// Keycloak "bu yenileme token'ı artık geçersiz" mi dedi? Süresi dolmuş, kullanıcı başka
// yerden çıkmış ya da hesabı kapatılmış olabilir.
export function isLoginOver(error: unknown) {
  return error instanceof client.ResponseBodyError && error.error === "invalid_grant";
}

function secondsSince(time: number) {
  return Math.ceil((Date.now() - time) / 1000);
}

function toSession(tokens: client.TokenEndpointResponse): Session {
  if (!tokens.refresh_token || !tokens.expires_in) {
    throw new Error("Keycloak yenileme token'ı ya da süre vermedi");
  }
  return {
    accessToken: tokens.access_token,
    refreshToken: tokens.refresh_token,
    expiresAt: Date.now() + tokens.expires_in * 1000,
  };
}
