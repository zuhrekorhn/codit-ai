// Sitenin giriş ayarları. Ortak kod packages/bff'te, siteye özel her değer burada.
import { createApiRoute } from "@codit/bff/api-route";
import { createAuthRoutes } from "@codit/bff/auth-routes";
import { createConfig } from "@codit/bff/config";
import { createGateway } from "@codit/bff/gateway";
import { createKeycloak } from "@codit/bff/keycloak";
import { createOpenProfile } from "@codit/bff/profile";
import { createSessions } from "@codit/bff/session";

import { createTrial, loginOptions } from "./trial";

export const config = createConfig({
  appUrl: "WEB_URL",
  sessionSecret: "WEB_SESSION_SECRET",
  clientSecret: "KEYCLOAK_WEB_CLIENT_SECRET",
});

const sessions = createSessions(config, {
  sessionCookie: "codit_session",
  loginCookie: "codit_login",
  sessionSeconds: 7 * 24 * 60 * 60, // Keycloak'taki ssoSessionIdleTimeout ile aynı
});
export const { getSession, getLoginAttempt } = sessions;

const gateway = createGateway(config);
export const { gatewayClient, quickClient } = gateway;

const keycloak = createKeycloak(config, "codit-web");
export const { startLogin, refreshLogin } = keycloak;

export const openProfile = createOpenProfile({ gatewayClient, refreshLogin });

const trial = createTrial(config);
export const { getTrial, getDevice } = trial;

export const { login, callback, logout } = createAuthRoutes({
  config,
  ...sessions,
  ...keycloak,
  loginOptions,
  prepareSession: async (tokens, { cookies, draftId }) => {
    const trialToken = await trial.continueAfterLogin(cookies, draftId);
    return (await openProfile(tokens, trialToken)).session;
  },
});

export const apiRoute = createApiRoute({
  config,
  ...sessions,
  ...gateway,
  getTrialToken: async (cookies) => (await getTrial(cookies)).token,
});
