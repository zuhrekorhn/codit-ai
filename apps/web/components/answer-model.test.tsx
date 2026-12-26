// Cevabın altındaki model adının testleri. Yalnızca ağı taklit eder.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Answer } from "@/lib/turns";
import { ModelsProvider } from "@/lib/use-models";
import { testModel } from "@/test/models";
import { stubPage } from "@/test/page";
import { stubServer } from "@/test/server";
import { META, sse } from "@/test/sse";

import { Chat } from "./chat";

const MODELS = [testModel("a", "Model A"), testModel("b", "Model B")];
let requests: string[];
let reply: () => Response;

beforeEach(() => {
  requests = [];
  vi.spyOn(console, "error").mockImplementation(() => {});
  stubServer(async (request) => {
    requests.push(new URL(request.url).pathname);
    return reply();
  });
  stubPage();
});
afterEach(cleanup);

function open(...answers: Partial<Answer>[]) {
  openWith(null, ...answers);
}

function openWith(modelId: string | null, ...answers: Partial<Answer>[]) {
  const turns = answers.map((answer, index) => ({
    key: `s${index}`,
    question: `Soru ${index}`,
    variants: 1,
    answer: { id: `m${index}`, variant: 1, status: "finished" as const, text: "Cevap", ...answer },
  }));
  render(
    <ModelsProvider first={MODELS}>
      <Chat
        name="Ayşe"
        workspaceId="w1"
        saved={{ id: "c1", modelId, turns, open: null, olderCursor: null }}
        onAsked={() => {}}
        onStarted={() => {}}
        onConsentRequired={() => {}}
      />
    </ModelsProvider>,
  );
}

function ask(text: string) {
  const box = screen.getByRole("textbox", { name: "Mesajın" });
  fireEvent.change(box, { target: { value: text } });
  fireEvent.keyDown(box, { key: "Enter" });
}

const names = () =>
  screen.queryAllByText("Cevaplayan model:").map((label) => label.nextSibling?.textContent);

test("her cevabın altında onu yazan model görünür", () => {
  open({ modelId: "b", status: "failed", text: "", errorCode: "timeout" }, { modelId: "a" });

  expect(names()).toEqual(["Model B", "Model A"]);
  expect(requests).toEqual([]);
});

test("kapatılmış modelin adı bir kez okunur ve bütün cevaplarında görünür", async () => {
  reply = () => Response.json(testModel("x", "Eski model"));
  open({ modelId: "x" }, { modelId: "x" });

  await vi.waitFor(() => expect(names()).toEqual(["Eski model", "Eski model"]));
  expect(requests).toEqual(["/api/v1/models/x"]);
});

test("adı okunamayan ve modeli bilinmeyen cevapta ad yazmaz", async () => {
  reply = () => Response.json({ code: "not_found" }, { status: 404 });
  open({ modelId: "x" }, { modelId: null });
  await vi.waitFor(() => expect(requests).toHaveLength(1));
  await act(async () => {});

  expect(names()).toEqual([]);
});

test("cevabı yedek model yazdıysa onun adı görünür", async () => {
  const meta = sse("meta", { ...META, model_id: "a" });
  const done = sse("done", { message_id: "m1", finish_reason: "stop", model_id: "b" });
  reply = () =>
    new Response(meta + sse("delta", { text: "Selam" }) + done, {
      headers: { "content-type": "text/event-stream" },
    });
  open();
  ask("Naber?");

  await vi.waitFor(() => expect(names()).toEqual(["Model B"]));
});

test("yarıda kalan cevapta seçilen modelin adı görünür", async () => {
  const error = sse("error", { message_id: "m1", code: "provider_error", trace_id: "t" });
  reply = () =>
    new Response(sse("meta", { ...META, model_id: "a" }) + error, {
      headers: { "content-type": "text/event-stream" },
    });
  open();
  ask("Naber?");

  await vi.waitFor(() => expect(names()).toEqual(["Model A"]));
});

const SUGGESTION = "Mesaj kutusundan başka bir model seçip yeniden deneyebilirsin.";
const FAILED = { modelId: "a", status: "failed", text: "", errorCode: "provider_error" } as const;
const alerts = () => screen.queryAllByRole("alert").map((alert) => alert.textContent);

test("elle seçilen model cevap veremezse başka model önerilir", () => {
  openWith("a", FAILED, { ...FAILED, errorCode: "timeout" });

  const text = `Seçtiğin model cevap veremedi. ${SUGGESTION}`;
  expect(alerts()).toEqual([text, text]);
});

test.each([
  ["model otomatik seçildiyse", null, {}],
  ["hatayı başka bir model verdiyse", "b", {}],
  ["cevap yarıda kaldıysa", "a", { text: "Yarım" }],
  ["hata modelden değilse", "a", { errorCode: "internal_error" }],
])("%s başka model önerilmez", (_, picked, changes) => {
  openWith(picked, { ...FAILED, ...changes });

  expect(alerts()).toEqual(["Cevap tamamlanamadı. Sorunu biraz sonra yeniden sorabilirsin."]);
});

test.each([
  ["elle seçilen", "a", `Yeni cevap tamamlanamadı, önceki cevabın duruyor. ${SUGGESTION}`],
  ["otomatik seçilen", null, "Yeni cevap tamamlanamadı, önceki cevabın duruyor."],
])("%s model yeni cevabı üretemezse ne yapılacağı yazar", async (_, picked, text) => {
  const error = sse("error", { message_id: "m2", code: "provider_error", trace_id: "t" });
  const meta = sse("meta", { ...META, user_message_id: null, message_id: "m2", variant: 2 });
  reply = () => new Response(meta + error, { headers: { "content-type": "text/event-stream" } });
  openWith(picked, { modelId: "a" });

  fireEvent.click(screen.getByRole("button", { name: "Yeniden üret" }));

  await vi.waitFor(() => expect(alerts()).toEqual([text]));
});
