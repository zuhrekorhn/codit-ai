// @vitest-environment node
// Token'daki role ve profile bakıp panele kimin girebileceğini söyleyen kural (lib/access.ts).
import { expect, test } from "vitest";

import { jwt } from "@/test/fake-servers";

import { accessOf } from "./access";

const PROFILE = { uid: "u1", wids: ["w1"] };

test.each([
  ["anonymous", "oturumu yok", undefined],
  ["forbidden", "normal kullanıcı", jwt({ roles: ["user"], ...PROFILE })],
  ["forbidden", "moderatör", jwt({ roles: ["user", "moderator"], ...PROFILE })],
  ["forbidden", "rol listesi yok", jwt(PROFILE)],
  ["forbidden", "rol liste değil", jwt({ roles: "admin", ...PROFILE })],
  ["forbidden", "benzer adlı rol", jwt({ roles: ["not-admin"], ...PROFILE })],
  ["forbidden", "token okunamıyor", "erisim-1"],
  ["forbidden", "token'ın içi boş", "a.bnVsbA.c"],
  ["preparing", "admin'in profili açılmamış", jwt({ roles: ["admin"], acr: "mfa" })],
  [
    "preparing",
    "çalışma alanı listesi boş",
    jwt({ roles: ["admin"], acr: "mfa", uid: "u1", wids: [] }),
  ],
  ["code-missing", "admin kod girmemiş", jwt({ roles: ["admin"], acr: "password", ...PROFILE })],
  ["code-missing", "kademe yazmıyor", jwt({ roles: ["admin"], ...PROFILE })],
  ["ready", "admin", jwt({ roles: ["user", "admin"], acr: "mfa", ...PROFILE })],
])("%s: %s", (expected, _, token) => {
  expect(accessOf(token)).toBe(expected);
});
