// @vitest-environment node
// Kayıtlı sohbeti okuyan kodun testleri.
import { beforeEach, expect, test, vi } from "vitest";

import { problem, servers, startFakeServers } from "@/test/fake-servers";

import { loadConversation } from "./conversation";

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
});

test("sohbetin mesajları okunur", async () => {
  servers.service = () => Response.json({ items: [], next_cursor: "devam" });

  expect(await loadConversation("erisim", "w1", "c1")).toEqual({
    status: "ready",
    messages: [],
    hasOlder: true,
  });
  expect(servers.calls[0]?.path).toBe("/v1/workspaces/w1/conversations/c1/messages");
});

test.each([
  [404, "not_found", "missing"],
  [422, "validation_failed", "missing"],
  [500, "internal_error", "unavailable"],
])("%d %s: %s", async (status, code, expected) => {
  servers.service = () => problem(status, code);

  expect(await loadConversation("erisim", "w1", "c1")).toEqual({ status: expected });
});
