// Panelin giriş ayarları. Ortak kod packages/bff'te, panele özel her değer burada.
import { createApiRoute } from "@codit/bff/api-route";
import { createAuthRoutes } from "@codit/bff/auth-routes";
import { createConfig } from "@codit/bff/config";
import { createGateway } from "@codit/bff/gateway";
import { createKeycloak } from "@codit/bff/keycloak";
import { createOpenProfile } from "@codit/bff/profile";
import { createSessions } from "@codit/bff/session";

import { accessOf } from "./access";

export const config = createConfig({
  appUrl: "ADMIN_URL",
  sessionSecret: "ADMIN_SESSION_SECRET",
  clientSecret: "KEYCLOAK_PANEL_CLIENT_SECRET",
});

// Çerez adları siteninkinden farklı olmalı. Yerelde iki uygulama da localhost'ta ve tarayıcı
// çerezleri porta göre ayırmaz.
const sessions = createSessions(config, {
  sessionCookie: "codit_admin_session",
  loginCookie: "codit_admin_login",
  sessionSeconds: 12 * 60 * 60, // Keycloak'ta codit-admin için yazılı en uzun süre ile aynı
});
export const { getSession } = sessions;

const keycloak = createKeycloak(config, "codit-admin", { alwaysAskPassword: true });
export const { refreshLogin } = keycloak;

const gateway = createGateway(config);
export const { gatewayClient } = gateway;
const openProfile = createOpenProfile({ ...gateway, refreshLogin });

export const { login, callback, logout } = createAuthRoutes({
  config,
  ...sessions,
  ...keycloak,
  // Siteye hiç girmemiş bir admin'in profili burada açılır. Admin olmayana profil açılmaz.
  prepareSession: async (tokens) =>
    accessOf(tokens.accessToken) === "preparing" ? (await openProfile(tokens)).session : tokens,
});

export const apiRoute = createApiRoute({
  config,
  ...sessions,
  ...gateway,
  // Panel yalnızca admin uçlarını kullanır.
  onlyUnder: "/v1/admin/",
});
