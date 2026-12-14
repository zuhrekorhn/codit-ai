// Sitenin giriş ayarları. Ortak kod packages/bff'te, siteye özel her değer burada.
import { createConfig } from "@codit/bff/config";
import { createGateway } from "@codit/bff/gateway";
import { createKeycloak } from "@codit/bff/keycloak";
import { createOpenProfile } from "@codit/bff/profile";
import { createSessions } from "@codit/bff/session";

export const config = createConfig({
  appUrl: "WEB_URL",
  sessionSecret: "WEB_SESSION_SECRET",
  clientSecret: "KEYCLOAK_WEB_CLIENT_SECRET",
});

export const { getSession, getLoginAttempt } = createSessions(config, {
  sessionCookie: "codit_session",
  loginCookie: "codit_login",
  sessionSeconds: 7 * 24 * 60 * 60, // Keycloak'taki ssoSessionIdleTimeout ile aynı
});

export const { gatewayClient, relay } = createGateway(config);

export const { startLogin, finishLogin, refreshLogin, endLogin } = createKeycloak(
  config,
  "codit-web",
);

export const openProfile = createOpenProfile({ gatewayClient, refreshLogin });
