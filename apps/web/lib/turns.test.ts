// Mesajları soru-cevap çiftlerine çeviren kodun testleri.
import type { Message } from "@codit/api-client";
import { expect, test } from "vitest";

import { isSuccessful, toTurns } from "./turns";

function message(fields: Partial<Message> & Pick<Message, "id" | "seq" | "role">): Message {
  return {
    conversation_id: "c1",
    kind: "text",
    image: null,
    requested_size: null,
    is_resized: false,
    is_reported: false,
    files: [],
    variant: 1,
    variant_count: 1,
    status: "completed",
    finish_reason: null,
    error_code: null,
    model_id: null,
    rating: null,
    web_search: null,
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
        isReported: false,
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

const SQUARE = { aspect: "square", quality: "medium" } as const;
const imageQuestion = message({
  id: "s1",
  seq: 1,
  role: "user",
  kind: "image",
  image: SQUARE,
  content: text("Kedi çiz"),
});
const imageAnswer = (fields: Partial<Message>) =>
  message({ id: "c1", seq: 1, role: "assistant", kind: "image", image: SQUARE, ...fields });

test("bekleyen görsel oluşturuluyor sayılır ve beklenir", () => {
  const { turns, open } = toTurns([imageAnswer({ status: "pending" }), imageQuestion]);

  expect(turns[0]?.image).toEqual(SQUARE);
  expect(turns[0]?.answer.status).toBe("generating");
  expect(turns[0]?.answer.image).toEqual({
    options: SQUARE,
    createdAt: "2026-12-13T10:00:00Z",
    fileIds: [],
  });
  expect(open).toEqual({ key: "s1", messageId: "c1" });
});

test("metni olmayan görsel, dosyası varsa başarılıdır", () => {
  const files = [{ file_id: "f1" }];
  const [done] = toTurns([imageAnswer({ files }), imageQuestion]).turns;
  const [empty] = toTurns([imageAnswer({}), imageQuestion]).turns;

  expect(done?.answer.image?.fileIds).toEqual(["f1"]);
  expect(isSuccessful(done!.answer)).toBe(true);
  expect(isSuccessful(empty!.answer)).toBe(false);
});

test("soruya eklenen görseller sırasıyla soruda kalır", () => {
  const files = [{ file_id: "f2" }, { file_id: "f1" }];
  const answer = message({ id: "c1", seq: 1, role: "assistant", content: text("Bir kedi.") });

  const [turn] = toTurns([answer, { ...question(1), files }]).turns;

  expect(turn?.attached).toEqual(["f2", "f1"]);
  expect(turn?.answer.image).toBeUndefined();
});
