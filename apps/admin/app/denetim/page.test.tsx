// İçerik denetimi sayfasının testleri. Düğmelerinki components/moderation-controls.test.tsx'te.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { topic } from "@/test/moderation";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(cleanup);

const fixed = {
  level: "fixed",
  levels: [{ level: "fixed", threshold: 0.2, caught: 9, total: 10 }],
};
const TOPICS = [
  topic(),
  topic({ topic: "child_sexual", ...fixed } as never),
  topic({
    topic: "sexual",
    levels: (["low", "medium", "high"] as const).map((level) => ({
      level,
      threshold: 0.33,
      caught: 10,
      total: 10,
    })),
  }),
  topic({
    channel: "image_input",
    topic: "violence",
    levels: [{ level: "low", threshold: 0.7, caught: 0, total: 0 }],
    measured_at: null,
    measured_with: "elle seçildi, görsel ölçülmedi",
  }),
  topic({
    channel: "image_input",
    topic: "child_sexual",
    is_supported: false,
    measured_at: null,
    ...fixed,
  } as never),
];

async function open(answer = () => Response.json({ items: TOPICS })) {
  servers.service = answer;
  render(await Page());
}

const rowOf = (channel: string, name: string) =>
  within(screen.getByRole("list", { name: channel }))
    .getByRole("heading", { name })
    .closest("li")!;

test("konu kanalının altında eşiği ve yakaladığı örneklerle görünür", async () => {
  await open();

  const row = rowOf("Yazılan metin", "Nefret söylemi");
  expect(row.textContent).toMatch(/Hassasiyet: Düşük · Eşik: 0,48 · Yakalanan: 7\/10/);
  expect(screen.getByText(/Son ölçüm: 27 Aralık 2026\./)).toBeDefined();
  expect(within(row).getByRole("switch").ariaChecked).toBe("true");
  expect(within(row).getByRole("button", { name: /Hassasiyeti değiştir/ })).toBeDefined();
});

test("çocukların istismarı kilitli düğme ve nedeniyle görünür", async () => {
  await open();

  const row = rowOf("Yazılan metin", "Çocukların istismarı");
  const lock = within(row).getByRole("switch", {
    description: "Bu konu kapatılamaz ve hassasiyeti seçilemez.",
  });
  expect([lock.ariaChecked, lock.ariaDisabled]).toEqual(["true", "true"]);
  expect(within(row).queryByRole("button")).toBeNull();
});

test("bakılmayan konu açık görünmez, kontrol edilemediği yazar", async () => {
  await open();

  const row = rowOf("Yüklenen görsel", "Çocukların istismarı");
  expect(row.textContent).toMatch(/Bu kanalda kontrol edilemiyor/);
  expect(within(row).queryByRole("switch")).toBeNull();
});

test("kademelerin eşiği aynıysa seçim çıkmaz", async () => {
  await open();

  const row = rowOf("Yazılan metin", "Cinsellik");
  expect(row.textContent).toMatch(/Bütün kademelerin eşiği aynı/);
  expect(row.textContent).not.toMatch(/Hassasiyet:/);
  expect(within(row).queryByRole("button")).toBeNull();
});

test("ölçülmemiş eşiğin yanında kaynağı yazar", async () => {
  await open();
  expect(rowOf("Yüklenen görsel", "Şiddet").textContent).toMatch(
    /Eşik: 0,70 · Ölçülmedi \(elle seçildi, görsel ölçülmedi\)/,
  );
});

test("servise ulaşılamazsa hata görünür", async () => {
  await open(() => problem(500, "internal_error"));
  expect(screen.getByRole("alert").textContent).toMatch(/Model servisine şu an ulaşılamıyor/);
});

test("yetkisi olmayan kullanıcı için ayarlar okunmaz", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  await open();
  expect(servers.calls).toEqual([]);
});
