// @vitest-environment node
import { beforeEach, expect, test, vi } from "vitest";

import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { model } from "@/test/models";

import { gatewayClient } from "./bff";
import { loadModels } from "./models";

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
});

const load = () => loadModels(gatewayClient("erisim"));

test("modeller admin'in token'ıyla okunur", async () => {
  servers.service = () => Response.json({ items: [model()] });

  expect(await load()).toEqual({ status: "ready", models: [model()] });
  expect(servers.calls).toMatchObject([
    { method: "GET", path: "/v1/admin/models", authorization: "Bearer erisim" },
  ]);
});

test.each([
  [401, "unauthenticated", "signed-out"],
  [403, "forbidden", "forbidden"],
  [500, "internal_error", "unavailable"],
])("%d %s: %s", async (status, code, expected) => {
  servers.service = () => problem(status, code);

  expect(await load()).toEqual({ status: expected });
});

test("gateway'e ulaşılamazsa sayfa çökmez", async () => {
  servers.service = () => {
    throw new TypeError("fetch failed");
  };

  expect(await load()).toEqual({ status: "unavailable" });
});
