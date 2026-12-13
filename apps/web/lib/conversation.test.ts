// @vitest-environment node
// Sohbet listesini ve kayıtlı sohbeti okuyan kodun testleri.
import { beforeEach, expect, test, vi } from "vitest";

import { problem, servers, startFakeServers } from "@/test/fake-servers";

import { loadConversation, loadConversations } from "./conversation";
import { gatewayClient } from "./gateway";

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
});

test("sohbetin mesajları okunur", async () => {
  servers.service = () => Response.json({ items: [], next_cursor: "devam" });

  expect(await loadConversation(gatewayClient("erisim"), "w1", "c1")).toEqual({
    status: "ready",
    saved: { id: "c1", olderCursor: "devam", turns: [], open: null },
  });
  expect(servers.calls[0]?.path).toBe("/v1/workspaces/w1/conversations/c1/messages");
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
