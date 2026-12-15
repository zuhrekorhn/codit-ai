// Girişten dönen kişinin misafirken yazdığı sohbetin hesabına geçmesi.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { saveDraft, takeDraft } from "@/lib/draft";

import { TrialHandover } from "./trial-handover";

const replace = vi.fn();
let sent: string[];
let replies: (Response | Error)[];

beforeEach(() => {
  sessionStorage.clear();
  replace.mockClear();
  sent = [];
  replies = [];
  vi.stubGlobal("location", { origin: "http://localhost:3000", replace });
  vi.stubGlobal("fetch", async (request: Request) => {
    sent.push(new URL(request.url).pathname);
    const reply = replies.shift() ?? new TypeError("Failed to fetch");
    if (reply instanceof Error) throw reply;
    return reply;
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function open(draftId?: string) {
  await act(async () => {
    render(<TrialHandover draftId={draftId}>Sohbet ekranı</TrialHandover>);
  });
}
const click = (name: string) =>
  act(async () => void fireEvent.click(screen.getByRole("button", { name })));

const claimed = (id: string | null) => Response.json({ conversation_id: id });

test("yarım kalan mesajla girişte sohbet sorulmadan bağlanır ve açılır", async () => {
  saveDraft("k1", "Soru");
  replies = [claimed("c1")];
  await open("k1");

  expect(sent).toEqual(["/auth/trial/claim"]);
  expect(replace).toHaveBeenCalledWith("/sohbet/c1");
  expect(takeDraft("c1")).toMatchObject({ text: "Soru", shouldSend: true });
});

test("bağlanacak sohbet yoksa mesaj yeni sohbette gönderilir", async () => {
  saveDraft("k1", "Soru");
  replies = [claimed(null)];
  await open("k1");

  expect(replace).toHaveBeenCalledWith("/");
  expect(takeDraft(null)).toMatchObject({ shouldSend: true });
});

test("bağlanamazsa söylenir, mesaj durur, yeniden denenir ya da geçilir", async () => {
  saveDraft("k1", "Soru");
  await open("k1");
  expect(screen.getByRole("alert").textContent).toContain("eklenemedi");
  expect(screen.queryByText("Sohbet ekranı")).toBeNull();

  replies = [claimed("c1")];
  await click("Tekrar dene");
  expect(replace).toHaveBeenCalledWith("/sohbet/c1");

  cleanup();
  await open("k1");
  await click("Şimdilik geç");
  expect(screen.getByText("Sohbet ekranı")).toBeDefined();
});

test("sıradan girişte önce sorulur, evet denince bağlanır", async () => {
  await open();
  expect(sent).toEqual([]);
  expect(screen.queryByText("Sohbet ekranı")).toBeNull();

  replies = [claimed("c1")];
  await click("Hesabıma ekle");

  expect(replace).toHaveBeenCalledWith("/sohbet/c1");
});

test("benim değil denince sohbet bırakılır, önceki kişinin mesajı da silinir", async () => {
  saveDraft("k1", "Başkasının sorusu");
  replies = [new Response(null, { status: 204 })];
  await open();
  await click("Benim değil");

  expect(sent).toEqual(["/auth/trial/forget"]);
  expect(takeDraft(null)).toBeNull();
  expect(screen.getByText("Sohbet ekranı")).toBeDefined();
  expect(replace).not.toHaveBeenCalled();
});
