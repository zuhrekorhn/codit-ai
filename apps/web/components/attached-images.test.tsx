// Kullanıcının mesajına eklediği görsellerin testleri.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Turn } from "@/lib/turns";
import { ModelsProvider } from "@/lib/use-models";
import { ANSWERING } from "@/test/models";
import { stubPage } from "@/test/page";

import { Chat } from "./chat";

beforeEach(() => {
  stubPage();
  vi.stubGlobal("fetch", () => new Promise(() => {}));
});
afterEach(cleanup);

function open(question: string, attached: string[]) {
  const turn: Turn = {
    key: "s1",
    question,
    attached,
    seq: 1,
    variants: 1,
    answer: { id: "m1", variant: 1, status: "finished", text: "Bir kedi." },
  };
  const saved = { id: "c1", modelId: null, olderCursor: null, turns: [turn], open: null };
  const events = { onAsked: () => {}, onStarted: () => {}, onConsentRequired: () => {} };
  render(
    <ModelsProvider first={[ANSWERING]}>
      <Chat name="Ayşe" workspaceId="w1" saved={saved} {...events} />
    </ModelsProvider>,
  );
}

test("eklenen görseller sırasıyla mesajın üstünde görünür", () => {
  open("Bunlar ne?", ["f1", "f2"]);

  const images = screen.getAllByRole<HTMLImageElement>("img", { name: /Eklenen görsel/ });
  expect(images.map((image) => new URL(image.src).pathname)).toEqual([
    "/api/v1/workspaces/w1/files/f1/content",
    "/api/v1/workspaces/w1/files/f2/content",
  ]);
  // Sınıflar birbirine yapışırsa balon bütün satırı kaplar.
  const { classList } = screen.getByTestId("question");
  expect([classList.contains("-mt-4"), classList.contains("max-w-[85%]")]).toEqual([true, true]);
});

test("eklenen görsele basınca o görsel büyür", async () => {
  open("Bunlar ne?", ["f1", "f2"]);

  fireEvent.click(screen.getByRole("button", { name: "Eklenen görsel 2, büyüt" }));

  const dialog = await screen.findByRole("dialog", { name: "Görsel" });
  const image = within(dialog).getByRole<HTMLImageElement>("img");
  expect(new URL(image.src).pathname).toBe("/api/v1/workspaces/w1/files/f2/content");
});

test("yalnızca görselden oluşan mesajda boş balon görünmez", () => {
  open("", ["f1"]);

  expect(screen.getByRole("img", { name: "Eklenen görsel" })).toBeDefined();
  expect(screen.queryByTestId("question")).toBeNull();
});
