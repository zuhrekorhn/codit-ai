// Mesajları soru-cevap çiftlerine çeviren kodun testleri.
import type { Message } from "@codit/api-client";
import { expect, test } from "vitest";

import { toTurns } from "./turns";

function message(fields: Partial<Message> & Pick<Message, "id" | "seq" | "role">): Message {
  return {
    conversation_id: "c1",
    kind: "text",
    image: null,
    files: [],
    variant: 1,
    variant_count: 1,
    status: "completed",
    finish_reason: null,
    error_code: null,
    model_id: null,
    rating: null,
    content: null,
    created_at: "2026-12-13T10:00:00Z",
    completed_at: null,
    ...fields,
  };
}
const text = (value: string) => [{ type: "text" as const, text: value }];
const question = (seq: number) =>
  message({ id: `s${seq}`, seq, role: "user", content: text(`Soru ${seq}`) });

test("yeniden eskiye gelen mesajlar soru-cevap olarak sıralanır", () => {
  const { turns, open } = toTurns([
    question(2),
    message({ id: "c2", seq: 2, role: "assistant", status: "failed", error_code: "timeout" }),
    question(1),
    message({
      id: "c1",
      seq: 1,
      role: "assistant",
      finish_reason: "length",
      model_id: "a",
      rating: "like",
      content: text("Cevap 1"),
    }),
  ]);

  expect(turns).toEqual([
    {
      key: "s1",
      question: "Soru 1",
      seq: 1,
      variants: 1,
      answer: {
        id: "c1",
        variant: 1,
        status: "finished",
        text: "Cevap 1",
        finishReason: "length",
        modelId: "a",
        rating: "like",
      },
    },
    {
      key: "s2",
      question: "Soru 2",
      seq: 2,
      variants: 1,
      answer: {
        id: "c2",
        variant: 1,
        status: "failed",
        text: "",
        errorCode: "timeout",
        modelId: null,
      },
    },
  ]);
  expect(open).toBeNull();
});

test.each(["pending", "streaming"] as const)("%s cevap beklenecek cevaptır", (status) => {
  const { turns, open } = toTurns([
    question(1),
    message({ id: "c1", seq: 1, role: "assistant", status }),
  ]);

  expect(turns[0]?.answer.status).toBe("thinking");
  expect(open).toEqual({ key: "s1", messageId: "c1" });
});
