// @vitest-environment node
// Misafir sayfayı yenileyince sohbetinin geri gelmesi.
import { beforeEach, expect, test, vi } from "vitest";

import { problem, servers, startFakeServers } from "@/test/fake-servers";

import { loadTrialConversation } from "./trial-conversation";

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
});

const LIST = "/v1/trial/conversations";
const message = (id: string, role: "user" | "assistant", text: string) => ({
  id,
  role,
  conversation_id: "c2",
  seq: 1,
  variant: 1,
  variant_count: 1,
  files: [],
  status: "completed",
  finish_reason: "stop",
  content: [{ type: "text", text }],
  model_id: "model",
  rating: null,
  web_search: null,
});

test("en son konuştuğu sohbet mesajlarıyla gelir", async () => {
  servers.service = (request) => {
    const { pathname } = new URL(request.url);
    if (pathname === LIST) return Response.json({ items: [{ id: "c2" }, { id: "c1" }] });
    const items = [message("m1", "assistant", "Cevap"), message("u1", "user", "Soru")];
    return Response.json({ items, next_cursor: null });
  };

  const saved = await loadTrialConversation("misafir");

  expect(saved).toMatchObject({ id: "c2", open: null, olderCursor: null });
  expect(saved!.turns).toMatchObject([{ question: "Soru", answer: { text: "Cevap" } }]);
  expect(servers.calls).toMatchObject([
    { path: LIST, authorization: null, trialToken: "misafir" },
    { path: `${LIST}/c2/messages`, trialToken: "misafir" },
  ]);
});

test.each([
  ["hiç yazmamış", () => Response.json({ items: [] })],
  ["sohbeti hesaba bağlanmış", () => problem(401, "trial_session_claimed")],
  ["chat cevap vermiyor", () => problem(500, "internal_error")],
])("okunacak sohbet yoksa boş ekran açılır: %s", async (_, service) => {
  servers.service = service;

  expect(await loadTrialConversation("misafir")).toBeUndefined();
});

test("misafir oturumu olmayan için istek gitmez", async () => {
  expect(await loadTrialConversation(undefined)).toBeUndefined();
  expect(servers.calls).toEqual([]);
});
