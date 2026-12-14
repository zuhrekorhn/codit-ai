// @vitest-environment node
// Modelleri okuyan kodun testleri.
import { beforeEach, expect, test, vi } from "vitest";

import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { testModel } from "@/test/models";

import { gatewayClient } from "./bff";
import { loadModels } from "./models";

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
});

test("modeller Türkçe alfabeye göre sıralanır", async () => {
  const items = ["Zeka", "Örnek", "Claude", "Pratik"].map((name) => testModel(name, name));
  servers.service = () => Response.json({ items });

  const models = await loadModels(gatewayClient("erisim"));

  expect(models?.map(({ id }) => id)).toEqual(["Claude", "Örnek", "Pratik", "Zeka"]);
});

test("liste okunamazsa sayfa yine açılabilsin diye null döner", async () => {
  servers.service = () => problem(500, "internal_error");

  expect(await loadModels(gatewayClient("erisim"))).toBeNull();
});
