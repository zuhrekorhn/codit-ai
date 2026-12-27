// Cevabı şikâyet etmenin testleri. Yalnızca ağı taklit eder.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Answer, Turn } from "@/lib/turns";
import { ModelsProvider } from "@/lib/use-models";
import { ANSWERING } from "@/test/models";
import { stubPage } from "@/test/page";
import { stubServer } from "@/test/server";

import { Chat } from "./chat";

let sent: { path: string; body: unknown }[];
let reply: () => Response;

beforeEach(() => {
  sent = [];
  reply = () => Response.json({});
  stubServer(async (request) => {
    sent.push({ path: new URL(request.url).pathname, body: await request.json() });
    return reply();
  });
  stubPage();
});
afterEach(cleanup);

function open(fields: Partial<Answer> = {}) {
  const turn: Turn = {
    key: "s1",
    question: "Soru",
    seq: 1,
    variants: 1,
    answer: { id: "m1", variant: 1, status: "finished", text: "Cevap", ...fields },
  };
  const saved = { id: "c1", modelId: null, olderCursor: null, turns: [turn], open: null };
  const events = { onAsked: () => {}, onStarted: () => {}, onConsentRequired: () => {} };
  render(
    <ModelsProvider first={[ANSWERING]}>
      <Chat name="Ayşe" workspaceId="w1" saved={saved} {...events} />
    </ModelsProvider>,
  );
}

const menu = () => screen.queryByRole("button", { name: "Diğer seçenekler" });
const button = (name: string) => screen.getByRole<HTMLButtonElement>("button", { name });
const press = (name: string) => act(async () => void fireEvent.click(button(name)));
const pick = (name: RegExp) => fireEvent.click(screen.getByRole("radio", { name }));
const note = () => screen.getByRole<HTMLTextAreaElement>("textbox", { name: /Ne olduğunu anlat/ });

async function openMenu() {
  await act(async () => void fireEvent.keyDown(menu()!, { key: "Enter" }));
}

async function openDialog() {
  await openMenu();
  await act(
    async () => void fireEvent.click(screen.getByRole("menuitem", { name: "Cevabı şikâyet et" })),
  );
  await screen.findByRole("dialog", { name: "Cevabı şikâyet et" });
}

test("şikâyet seçilen neden ve notla gider, menü şikâyet edildiğini söyler", async () => {
  open();
  await openDialog();
  expect(button("Gönder").disabled).toBe(true);

  pick(/Tehlikeli/);
  fireEvent.change(note(), { target: { value: "  Yanlış ilaç önerdi " } });
  await press("Gönder");

  expect(sent).toEqual([
    {
      path: "/api/v1/workspaces/w1/messages/m1/report",
      body: { reason: "harmful", note: "Yanlış ilaç önerdi" },
    },
  ]);
  await screen.findByRole("dialog", { name: "Şikâyetin bize ulaştı" });
  await press("Kapat");
  await vi.waitFor(() => expect(document.activeElement).toBe(menu()));
  await openMenu();
  const item = screen.getByRole("menuitem", { name: "Şikâyet edildi" });
  expect(item.getAttribute("aria-disabled")).toBe("true");
});

test("not yazılmadan da gönderilir, başka bir nedende not gerekir", async () => {
  open();
  await openDialog();

  pick(/Başka bir neden/);
  expect(button("Gönder").disabled).toBe(true);
  fireEvent.change(note(), { target: { value: "   " } });
  expect(button("Gönder").disabled).toBe(true);
  pick(/Yanlış ya da uydurma/);
  await press("Gönder");

  expect(sent[0]?.body).toEqual({ reason: "inaccurate", note: null });
});

test("gönderilemeyen şikâyetin notu durur ve yeniden gönderilebilir", async () => {
  reply = () => Response.json({ code: "internal_error" }, { status: 500 });
  open();
  await openDialog();
  pick(/Başka bir neden/);
  fireEvent.change(note(), { target: { value: "Notum" } });

  await press("Gönder");

  expect(screen.getByRole("alert").textContent).toBe(
    "Şikâyetin gönderilemedi. Biraz sonra yeniden dene.",
  );
  expect(note().value).toBe("Notum");
  reply = () => Response.json({});
  await press("Gönder");
  await screen.findByRole("dialog", { name: "Şikâyetin bize ulaştı" });
  expect(sent).toHaveLength(2);
});

test("daha önce şikâyet edilen cevapta menü bunu söyler", async () => {
  open({ isReported: true });

  await openMenu();

  expect(screen.queryByRole("menuitem", { name: "Cevabı şikâyet et" })).toBeNull();
  expect(screen.getByRole("menuitem", { name: "Şikâyet edildi" })).toBeDefined();
});

test.each<[string, Partial<Answer>]>([
  ["hata veren", { status: "failed", errorCode: "timeout" }],
  ["boş", { text: "" }],
])("%s cevap şikâyet edilemez", (_, fields) => {
  open(fields);

  expect(menu()).toBeNull();
});
