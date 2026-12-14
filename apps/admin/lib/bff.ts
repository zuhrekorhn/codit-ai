// Panelin giriş ayarları. Ortak kod packages/bff'te, panele özel her değer burada.
import { createConfig } from "@codit/bff/config";
import { createKeycloak } from "@codit/bff/keycloak";
import { createSessions } from "@codit/bff/session";

export const config = createConfig({
  appUrl: "ADMIN_URL",
  sessionSecret: "ADMIN_SESSION_SECRET",
  clientSecret: "KEYCLOAK_PANEL_CLIENT_SECRET",
});

// Çerez adları siteninkinden farklı olmalı. Yerelde iki uygulama da localhost'ta ve tarayıcı
// çerezleri porta göre ayırmaz.
export const { getSession } = createSessions(config, {
  sessionCookie: "codit_admin_session",
  loginCookie: "codit_admin_login",
  sessionSeconds: 12 * 60 * 60, // Keycloak'ta codit-admin için yazılı en uzun süre ile aynı
});

export const { refreshLogin } = createKeycloak(config, "codit-admin");
