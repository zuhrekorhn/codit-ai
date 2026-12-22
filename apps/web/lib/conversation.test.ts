// @vitest-environment node
// Sohbet listesini ve kayıtlı sohbeti okuyan kodun testleri.
import { beforeEach, expect, test, vi } from "vitest";

import { problem, servers, startFakeServers } from "@/test/fake-servers";

import { gatewayClient } from "./bff";
import { loadConversation, loadConversations } from "./conversation";

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
});

test("sohbetin mesajları okunur", async () => {
  servers.service = ({ url }) =>
    new URL(url).pathname.endsWith("/messages")
      ? Response.json({ items: [], next_cursor: "devam" })
      : Response.json({ selected_model_id: "fake", web_search: false });

  expect(await loadConversation(gatewayClient("erisim"), "w1", "c1")).toEqual({
    status: "ready",
    data: {
      id: "c1",
      modelId: "fake",
      isSearchOn: false,
      olderCursor: "devam",
      turns: [],
      open: null,
    },
  });
});

test.each([
  [404, "not_found", "missing"],
  [422, "validation_failed", "missing"],
  [401, "unauthenticated", "signed-out"],
  [500, "internal_error", "unavailable"],
])("%d %s: %s", async (status, code, expected) => {
  servers.service = () => problem(status, code);

  expect(await loadConversation(gatewayClient("erisim"), "w1", "c1")).toEqual({ status: expected });
});

test("seçili modeli okunamayan sohbet açılmaz, yoksa yanlış model görünürdü", async () => {
  servers.service = ({ url }) =>
    new URL(url).pathname.endsWith("/messages")
      ? Response.json({ items: [], next_cursor: null })
      : problem(500, "internal_error");

  const loaded = await loadConversation(gatewayClient("erisim"), "w1", "c1");

  expect(loaded).toEqual({ status: "unavailable" });
});

test("sohbet listesi okunur", async () => {
  servers.service = () => Response.json({ items: [], next_cursor: "devam" });

  expect(await loadConversations(gatewayClient("erisim"), "w1")).toEqual({
    items: [],
    nextCursor: "devam",
  });
  expect(servers.calls[0]?.path).toBe("/v1/workspaces/w1/conversations");
});

test("liste okunamazsa sayfa yine açılabilsin diye null döner", async () => {
  servers.service = () => problem(500, "internal_error");

  expect(await loadConversations(gatewayClient("erisim"), "w1")).toBeNull();
});
