// Sohbetteki görsel cevabının testleri: bekleme kartı, görsel, büyük görünüm ve hatalar.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Answer, ImageSize, Turn } from "@/lib/turns";
import { ModelsProvider } from "@/lib/use-models";
import { ANSWERING } from "@/test/models";
import { stubPage } from "@/test/page";

import { Chat } from "./chat";

const SQUARE = { aspect: "square", quality: "medium" } as const;
const CREATED_AT = "2026-12-21T10:00:00Z";
const FILE = "/api/v1/workspaces/w1/files/f1/content";

beforeEach(() => {
  stubPage();
  // Bekleyen görsel hep bekler. Başka istek bu testlerde sonuç beklemez.
  vi.stubGlobal("fetch", () => new Promise(() => {}));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function open(
  answer: Partial<Answer>,
  fileIds: string[] = [],
  size?: ImageSize,
  isResized = false,
) {
  const image = { options: SQUARE, size, isResized, createdAt: CREATED_AT, fileIds };
  const turn: Turn = {
    key: "s1",
    question: "Deniz kenarında bir deniz feneri",
    image: SQUARE,
    seq: 1,
    variants: 1,
    answer: { id: "m1", variant: 1, status: "finished", text: "", image, ...answer },
  };
  const isOpen = answer.status === "generating";
  const saved = {
    id: "c1",
    modelId: null,
    olderCursor: null,
    turns: [turn],
    open: isOpen ? { key: "s1", messageId: "m1" } : null,
  };
  const events = { onAsked: () => {}, onStarted: () => {}, onConsentRequired: () => {} };
  render(
    <ModelsProvider first={[ANSWERING]}>
      <Chat name="Ayşe" workspaceId="w1" saved={saved} {...events} />
    </ModelsProvider>,
  );
}

test("bekleyen görselin kartı süreyi isteğin başından sayar", async () => {
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
  vi.setSystemTime(Date.parse(CREATED_AT) + 8_000);

  open({ status: "generating" });

  expect(screen.getByText("8 sn")).toBeDefined();
  await act(async () => void vi.advanceTimersByTime(2_000));
  expect(screen.getByText("10 sn")).toBeDefined();
  expect(screen.getByText("Görsel · Kare · Orta")).toBeDefined();
});

test("biten görsel indirilebilir ve büyütülebilir", async () => {
  open({}, ["f1"]);

  const image = screen.getByRole<HTMLImageElement>("img", {
    name: "Deniz kenarında bir deniz feneri",
  });
  expect(new URL(image.src).pathname).toBe(FILE);
  const download = screen.getByRole<HTMLAnchorElement>("link", { name: "İndir" });
  expect(download.getAttribute("href")).toBe(`${FILE}?download=true`);
  expect(screen.getByRole("button", { name: "Yeniden oluştur" })).toBeDefined();

  fireEvent.click(screen.getByRole("button", { name: "Büyüt" }));

  const dialog = await screen.findByRole("dialog", { name: "Görsel" });
  expect(within(dialog).getByRole("link", { name: "İndir" })).toBeDefined();
  fireEvent.keyDown(dialog, { key: "Escape" });
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

test("yazılan boyutta indirilir, hata söylenir ve yeniden denenebilir", async () => {
  const asked: string[] = [];
  const answers = [new Response(null, { status: 503 }), new Response("png")];
  vi.stubGlobal("fetch", (input: string | Request) => {
    if (typeof input !== "string") return new Promise(() => {});
    asked.push(input);
    return Promise.resolve(answers.shift());
  });
  const saved: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push(this.download);
  });
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:1" }));

  open({}, ["f1"], { width: 100, height: 100 });

  expect(screen.getByRole("link", { name: "Özgünü indir" })).toBeDefined();
  expect(screen.queryByText("Görsel büyütülür, ayrıntısı artmaz.")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "100 × 100 indir" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Dosya hazırlanamadı.");

  fireEvent.click(screen.getByRole("button", { name: "100 × 100 indir" }));
  await vi.waitFor(() => expect(saved).toHaveLength(1));

  expect(asked).toEqual(Array(2).fill(`${FILE}?width=100&height=100`));
  expect(saved[0]).toMatch(/^gorsel-100x100\./);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("yeniden çizilmeyen görselde kredinin harcanmadığı yazar", () => {
  open({}, ["f1"], { width: 500, height: 500 }, true);

  expect(screen.getByText("Görsel yeniden çizilmedi, kredi harcanmadı.")).toBeDefined();
});

test("büyütülecek boyutta ayrıntının artmayacağı yazar", () => {
  open({}, ["f1"], { width: 4000, height: 4000 });

  expect(screen.getByRole("button", { name: "4000 × 4000 indir" })).toBeDefined();
  expect(screen.getByText("Görsel büyütülür, ayrıntısı artmaz.")).toBeDefined();
});

test("kurallara takılan görselde neden ve kredinin düşmediği söylenir", () => {
  open({ status: "failed", errorCode: "rejected" });

  expect(screen.getByRole("alert").textContent).toBe(
    "Bu görseli oluşturamadım, isteğini otomatik bir denetim durdurdu. İsteği değiştirip yeniden deneyebilirsin. Kredin düşmedi.",
  );
  expect(screen.queryByRole("img")).toBeNull();
});

test("oluşturulamayan görsel yeniden denenebilir", () => {
  open({ status: "failed", errorCode: "timeout" });

  expect(screen.getByRole("alert").textContent).toBe("Görsel oluşturulamadı. Kredin düşmedi.");
  expect(screen.getByRole("button", { name: "Yeniden dene" })).toBeDefined();
});
