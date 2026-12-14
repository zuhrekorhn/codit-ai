// Model seçicinin testleri. Sohbet ekranının tamamını açar, yalnızca ağı taklit eder.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Turn } from "@/lib/turns";
import { ModelsProvider } from "@/lib/use-models";
import { stubPage } from "@/test/page";
import { META, sse } from "@/test/sse";

import { Chat } from "./chat";

type Call = { request: string; body: unknown };
let calls: Call[];
let replies: Record<string, () => Response | Promise<Response>>;

const model = (id: string, display_name: string) => ({
  id,
  display_name,
  code: id,
  provider: "openai" as const,
  kind: "text" as const,
  capabilities: [],
  context_window: 1000,
});
const MODELS = [model("a", "Model A"), model("b", "Model B")];

const ONE = "/api/v1/workspaces/w1/conversations/c1";
const failed = () => Response.json({ code: "internal_error" }, { status: 500 });
const answered = () =>
  new Response(sse("meta", META) + sse("done", { message_id: "m1", finish_reason: "stop" }), {
    headers: { "content-type": "text/event-stream" },
  });

beforeEach(() => {
  calls = [];
  replies = {
    "GET /api/v1/models": () => Response.json({ items: MODELS }),
    [`PATCH ${ONE}`]: () => Response.json({}),
    "POST /api/v1/workspaces/w1/conversations": answered,
    [`POST ${ONE}/messages`]: answered,
  };
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.stubGlobal("fetch", async (request: Request) => {
    const name = `${request.method} ${new URL(request.url).pathname}`;
    calls.push({ request: name, body: JSON.parse((await request.text()) || "null") });
    return (replies[name] ?? failed)();
  });
  stubPage();
});
afterEach(cleanup);

type Options = {
  first?: typeof MODELS | null;
  modelId?: string | null;
  isNew?: boolean;
  turns?: Turn[];
};

function open({ first = MODELS, modelId = null, isNew = false, turns = [] }: Options = {}) {
  const saved = { id: "c1", modelId, turns, open: null, olderCursor: null };
  render(
    <ModelsProvider first={first}>
      <Chat
        name="Ayşe"
        workspaceId="w1"
        saved={isNew ? undefined : saved}
        onAsked={() => {}}
        onStarted={() => {}}
        onConsentRequired={() => {}}
      />
    </ModelsProvider>,
  );
}

const picker = () => screen.getByRole<HTMLButtonElement>("button", { name: /^Model: / });
const chosen = () => picker().textContent;
const openMenu = () => act(async () => void fireEvent.keyDown(picker(), { key: "Enter" }));
const option = (name: RegExp) => screen.findByRole("menuitemradio", { name });

async function choose(name: RegExp) {
  await openMenu();
  const item = await option(name);
  await act(async () => void fireEvent.click(item));
}

function ask(text: string) {
  const box = screen.getByRole("textbox", { name: "Mesajın" });
  fireEvent.change(box, { target: { value: text } });
  fireEvent.keyDown(box, { key: "Enter" });
}

const sent = (method: string) =>
  calls.filter(({ request }) => request.startsWith(method)).map(({ body }) => body);

test("menüde otomatik seçim ve modeller var, seçili olan işaretli", async () => {
  open({ modelId: "b" });
  expect(chosen()).toBe("Model B");

  await openMenu();

  const items = await screen.findAllByRole("menuitemradio");
  expect(items.map((item) => item.textContent)).toEqual([
    expect.stringMatching(/^Otomatik/),
    "Model A",
    "Model B",
  ]);
  expect(items.map((item) => item.getAttribute("aria-checked"))).toEqual([
    "false",
    "false",
    "true",
  ]);
});

test("yeni sohbet seçilen modelle açılır", async () => {
  open({ isNew: true });
  await choose(/Model A/);
  ask("Naber?");

  await vi.waitFor(() => expect(sent("POST")).toHaveLength(1));
  expect(sent("POST")[0]).toMatchObject({ selection_mode: "manual", selected_model_id: "a" });
  expect(sent("PATCH")).toEqual([]);

  // Sohbet bu modelle kayıtlı, kaydedilemeyen yeni seçim ona döner.
  replies[`PATCH ${ONE}`] = failed;
  await vi.waitFor(() => expect(picker().disabled).toBe(false));
  await choose(/Model B/);
  await screen.findByRole("alert");
  expect(chosen()).toBe("Model A");
});

test.each([
  [null, /Model A/, { selection_mode: "manual", selected_model_id: "a" }, "Model A"],
  ["a", /Otomatik/, { selection_mode: "auto", selected_model_id: null }, "Otomatik"],
])("açılmış sohbette seçim hemen kaydedilir", async (modelId, name, body, label) => {
  open({ modelId });
  await choose(name);

  await vi.waitFor(() => expect(sent("PATCH")).toEqual([body]));
  expect(chosen()).toBe(label);
});

test("soru, seçim kaydedilmeden gönderilmez", async () => {
  let save!: (response: Response) => void;
  replies[`PATCH ${ONE}`] = () => new Promise((resolve) => (save = resolve));
  open();
  await choose(/Model A/);
  ask("Naber?");
  await act(async () => {});
  expect(sent("POST")).toEqual([]);

  await act(async () => save(Response.json({})));

  await vi.waitFor(() => expect(sent("POST")).toHaveLength(1));
});

test("yeniden üretme de seçimin kaydedilmesini bekler", async () => {
  let save!: (response: Response) => void;
  replies[`PATCH ${ONE}`] = () => new Promise((resolve) => (save = resolve));
  const answer = { id: "m1", variant: 1, status: "finished" as const, text: "İyiyim" };
  open({ turns: [{ key: "s1", question: "Naber?", variants: 1, answer }] });
  await choose(/Model A/);
  fireEvent.click(screen.getByRole("button", { name: "Yeniden üret" }));
  await act(async () => {});
  expect(sent("POST")).toEqual([]);

  await act(async () => save(Response.json({})));

  await vi.waitFor(() => expect(sent("POST")).toHaveLength(1));
});

test("açılmış sohbette cevap sürerken sıradaki soru için model seçilebilir", async () => {
  replies[`POST ${ONE}/messages`] = () => new Promise(() => {});
  open();
  ask("Naber?");
  expect(picker().disabled).toBe(false);

  await choose(/Model A/);

  expect(chosen()).toBe("Model A");
});

test("kaydedilemeyen seçim en son kaydedilene döner, nedeni yazar", async () => {
  open();
  await choose(/Model A/);
  await vi.waitFor(() => expect(sent("PATCH")).toHaveLength(1));
  replies[`PATCH ${ONE}`] = failed;

  await choose(/Model B/);

  expect((await screen.findByRole("alert")).textContent).toContain("Model değiştirilemedi.");
  expect(chosen()).toBe("Model A");

  replies[`PATCH ${ONE}`] = () => Response.json({});
  await choose(/Model B/);
  await vi.waitFor(() => expect(chosen()).toBe("Model B"));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("arka arkaya yapılan seçimler sırayla kaydedilir, ekranda sonuncusu kalır", async () => {
  const saves: ((response: Response) => void)[] = [];
  replies[`PATCH ${ONE}`] = () => new Promise((resolve) => saves.push(resolve));
  open();
  await choose(/Model A/);
  await choose(/Model B/);
  expect(saves).toHaveLength(1);

  await act(async () => saves[0]!(failed()));
  await vi.waitFor(() => expect(saves).toHaveLength(2));
  await act(async () => saves[1]!(Response.json({})));

  expect(chosen()).toBe("Model B");
  expect(screen.queryByRole("alert")).toBeNull();
});

test("menü açılınca liste yenilenir", async () => {
  open({ first: [MODELS[0]!] });
  await openMenu();

  expect(await option(/Model B/)).toBeDefined();
});

test("liste yenilenemezse eldeki modeller durur", async () => {
  replies["GET /api/v1/models"] = failed;
  open();
  await openMenu();

  expect(await option(/Model A/)).toBeDefined();
});

test("okunamayan liste söylenir, otomatik seçim yine yapılabilir", async () => {
  replies["GET /api/v1/models"] = failed;
  open({ first: null });
  await openMenu();

  expect(await screen.findByText("Modeller şu an yüklenemedi.")).toBeDefined();
  expect(await option(/Otomatik/)).toBeDefined();
});

test("kapatılmış model adıyla söylenir, başka model seçince uyarı kalkar", async () => {
  replies["GET /api/v1/models/x"] = () => Response.json(model("x", "Eski model"));
  open({ modelId: "x" });

  expect(await screen.findByText(/^Eski model artık kullanılamıyor\./)).toBeDefined();
  expect(chosen()).toBe("Eski model");
  // Seçici de uyarı da aynı adı kullanır, istek bir kez gider.
  expect(sent("GET /api/v1/models/x")).toHaveLength(1);

  await choose(/Model A/);
  expect(screen.queryByText(/artık kullanılamıyor/)).toBeNull();
});

test("okunamayan model adı sonra yeniden denenir", async () => {
  open({ modelId: "x" });
  expect(await screen.findByText(/^Seçili model artık kullanılamıyor\./)).toBeDefined();
  replies["GET /api/v1/models/x"] = () => Response.json(model("x", "Eski model"));
  replies[`PATCH ${ONE}`] = failed;

  // Kaydedilemeyen seçim eski modele döner, adı bu kez okunur.
  await choose(/Model A/);

  await vi.waitFor(() => expect(chosen()).toBe("Eski model"));
});

test("liste okunamadıysa model kapatılmış sayılmaz", async () => {
  replies["GET /api/v1/models/a"] = () => Response.json(MODELS[0]);
  open({ first: null, modelId: "a" });

  await vi.waitFor(() => expect(chosen()).toBe("Model A"));
  expect(screen.queryByText(/artık kullanılamıyor/)).toBeNull();
});

test("sunucu modeli kabul etmezse soru kutuya döner ve ne yapacağı bir kez yazar", async () => {
  replies[`POST ${ONE}/messages`] = () =>
    Response.json({ code: "model_not_available" }, { status: 422 });
  replies["GET /api/v1/models/x"] = () => Response.json(model("x", "Eski model"));
  open({ modelId: "x" });
  await screen.findByText(/^Eski model artık/);
  ask("Naber?");

  expect((await screen.findByRole("alert")).textContent).toContain("başka bir model seç");
  expect(screen.getAllByText(/artık kullanılamıyor/)).toHaveLength(1);
  expect(screen.getByRole<HTMLTextAreaElement>("textbox").value).toBe("Naber?");
});

test("yeni sohbetin kimliği gelene kadar model değiştirilemez", async () => {
  replies["POST /api/v1/workspaces/w1/conversations"] = () => new Promise(() => {});
  open({ isNew: true });
  expect(picker().disabled).toBe(false);

  ask("Naber?");

  expect(picker().disabled).toBe(true);
});
