// @vitest-environment node
// Servisin cevaplarının sayfada neye dönüştüğünü dener.
import { beforeEach, expect, test, vi } from "vitest";

import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { model, price } from "@/test/models";

import { gatewayClient } from "./bff";
import { loadModel, loadModels } from "./models";
import { loadPrices } from "./prices";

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

test("tek model kimliğiyle okunur", async () => {
  servers.service = () => Response.json(model());

  expect(await loadModel(gatewayClient("erisim"), "m1")).toEqual({
    status: "ready",
    model: model(),
  });
  expect(servers.calls).toMatchObject([{ method: "GET", path: "/v1/admin/models/m1" }]);
});

test.each([
  [404, "missing"],
  // Adresteki kimlik UUID değil.
  [422, "missing"],
  [401, "signed-out"],
  [403, "forbidden"],
  [500, "unavailable"],
])("model okunurken %d gelirse: %s", async (status, expected) => {
  servers.service = () => problem(status, "kod");

  expect(await loadModel(gatewayClient("erisim"), "m1")).toEqual({ status: expected });
});

test("fiyat geçmişi okunur, okunamazsa null döner", async () => {
  servers.service = () => Response.json({ items: [price()] });
  expect(await loadPrices(gatewayClient("erisim"), "m1")).toEqual([price()]);
  expect(servers.calls).toMatchObject([{ method: "GET", path: "/v1/admin/models/m1/prices" }]);

  servers.service = () => problem(500, "internal_error");
  expect(await loadPrices(gatewayClient("erisim"), "m1")).toBeNull();
});
