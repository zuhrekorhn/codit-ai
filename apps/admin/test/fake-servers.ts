// Panelin testlerinin kullandığı değerler. Sahte Keycloak ve gateway packages/bff'te.
import { startFakeServers as start } from "@codit/bff/testing/fake-servers";

export {
  cookiesOf,
  ISSUER,
  jwt,
  problem,
  readSession,
  servers,
  SESSION_SECRET,
} from "@codit/bff/testing/fake-servers";

export const ADMIN = "http://localhost:3002";

export function startFakeServers() {
  start({
    appUrl: ["ADMIN_URL", ADMIN],
    sessionSecret: "ADMIN_SESSION_SECRET",
    clientSecret: "KEYCLOAK_PANEL_CLIENT_SECRET",
  });
}
