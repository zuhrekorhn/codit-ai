// Sitenin testlerinin kullandığı değerler. Sahte Keycloak ve gateway packages/bff'te.
import { startFakeServers as start } from "@codit/bff/testing/fake-servers";

export {
  cookiesOf,
  ISSUER,
  me,
  problem,
  readSession,
  servers,
  SESSION_SECRET,
} from "@codit/bff/testing/fake-servers";

export const WEB = "http://localhost:3000";

export function startFakeServers() {
  start({
    appUrl: ["WEB_URL", WEB],
    sessionSecret: "WEB_SESSION_SECRET",
    clientSecret: "KEYCLOAK_WEB_CLIENT_SECRET",
  });
}
