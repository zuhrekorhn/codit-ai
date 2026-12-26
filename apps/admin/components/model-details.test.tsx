// Modelin sayfasındaki düşünme ortalaması.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { model } from "@/test/models";

import { ModelDetails } from "./model-details";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

afterEach(cleanup);

test("düşünen modelde ortalama ve kaç cevaptan geldiği yazar", () => {
  const thinking = { average_tokens: 1_038, answer_count: 1_201 };
  render(<ModelDetails prices={[]} model={model({ reasoning_effort: "low", thinking })} />);

  expect(screen.getByText("Bir cevapta ortalama düşünme")).toBeTruthy();
  expect(screen.getByText("1.038 token")).toBeTruthy();
  expect(screen.getByText(/1\.201 cevaptan hesaplandı/)).toBeTruthy();
});

test.each([
  [0, /henüz hiç cevap sayılmadı.*sağlayıcı düşünme sayısını göndermiyor olabilir/],
  [7, /şimdiye kadar 7 cevap sayıldı.*bilinmiyor olarak görünür/],
])("ortalama oluşmadıysa nedeni ve sonucu yazar (%i cevap)", (answer_count, note) => {
  const thinking = { average_tokens: null, answer_count };
  render(<ModelDetails prices={[]} model={model({ reasoning_effort: "medium", thinking })} />);

  expect(screen.getByText("Henüz bilinmiyor")).toBeTruthy();
  expect(screen.getByText(note)).toBeTruthy();
});

test("düşünmeyen modelde ortalama satırı yoktur", () => {
  render(<ModelDetails prices={[]} model={model({ reasoning_effort: "none" })} />);

  expect(screen.queryByText("Bir cevapta ortalama düşünme")).toBeNull();
});
