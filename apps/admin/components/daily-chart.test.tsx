// Günlük grafiğin testleri.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test } from "vitest";

import { usageDay } from "@/test/usage";

import { DailyChart } from "./daily-chart";

const DAYS = [
  usageDay("2026-12-16"),
  usageDay("2026-12-17", {
    total_cost: 200_000_000,
    request_count: 4,
    failed_count: 1,
    admin_count: 2,
    unknown_cost_count: 1,
  }),
  usageDay("2026-12-18", { total_cost: 100_000_000, request_count: 1 }),
];

beforeEach(() => void render(<DailyChart days={DAYS} today="2026-12-18" />));
afterEach(cleanup);

const columns = () =>
  within(screen.getByRole("group", { name: /Günlük harcama grafiği/ })).getAllByRole("button");
const labels = () => columns().map((day) => day.getAttribute("aria-label")!.replace("\u00a0", " "));

test("her günün tutarı, istekleri ve bugünün sürdüğü okunur", () => {
  expect(labels()).toEqual([
    "16 Aralık 2026, 0,00 $, 0 istek",
    "17 Aralık 2026, En az 2,00 $, 4 istek, 1 hata, 2 yönetici denemesi",
    "18 Aralık 2026, 1,00 $, 1 istek, Gün sürüyor",
  ]);
  expect(screen.getByText(/En yüksek gün 17 Aralık 2026: En az 2,00/)).toBeDefined();
  expect(screen.getByText(/Gün sürüyor, sayılar değişebilir/)).toBeDefined();
});

test("günün üzerine gelince ayrıntısı açılır, çıkınca kapanır", () => {
  fireEvent.pointerEnter(columns()[1]!);
  expect(screen.getByText("4 istek, 1 hata")).toBeDefined();

  fireEvent.pointerLeave(screen.getByRole("group"));
  expect(screen.queryByText("4 istek, 1 hata")).toBeNull();
});

test("günler arasında ok tuşlarıyla gezilir, Tab tek bir güne uğrar", () => {
  columns()[2]!.focus();
  const press = (key: string) => fireEvent.keyDown(document.activeElement!, { key });

  press("ArrowLeft");
  expect(document.activeElement).toBe(columns()[1]);
  expect(screen.getByText("4 istek, 1 hata")).toBeDefined();
  expect(columns().map((day) => day.tabIndex)).toEqual([-1, 0, -1]);
  press("Home");
  press("ArrowLeft");
  expect(document.activeElement).toBe(columns()[0]);
  press("End");
  expect(document.activeElement).toBe(columns()[2]);
});

test("aynı sayılar tablo olarak görülebilir", () => {
  fireEvent.click(screen.getByRole("button", { name: "Tablo olarak göster" }));

  const rows = screen.getAllByRole("row").map((row) => row.textContent!.replace("\u00a0", " "));
  expect(rows).toEqual([
    "GünHarcamaİstekHata oranı",
    "16 Aralık 20260,00 $0—",
    "17 Aralık 2026En az 2,00 $4%25",
    "18 Aralık 2026 (sürüyor)1,00 $1%0",
  ]);
  fireEvent.click(screen.getByRole("button", { name: "Grafik olarak göster" }));
  expect(columns()).toHaveLength(3);
});
