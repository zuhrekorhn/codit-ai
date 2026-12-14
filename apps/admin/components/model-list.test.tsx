// Model tablosunun araması ve durum süzgeci.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test } from "vitest";

import { model } from "@/test/models";

import { ModelList } from "./model-list";

const MODELS = [
  model({ id: "m1", code: "fake-chat", display_name: "Işık Mini", status: "active" }),
  model({ id: "m2", code: "fake-slow", display_name: "Yavaş model", status: "test" }),
  model({ id: "m3", code: "fake-old", display_name: "İnce model", status: "inactive" }),
];

beforeEach(() => {
  render(<ModelList models={MODELS} />);
});
afterEach(cleanup);

const shown = () => screen.queryAllByRole("link").map((link) => link.textContent);
const search = (text: string) =>
  fireEvent.change(screen.getByRole("searchbox", { name: "Model ara" }), {
    target: { value: text },
  });
const filter = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

// Büyük I ve İ, Türkçe ve İngilizce adlarda farklı küçülür. Arama ikisini de bulur.
test.each([
  ["yavaş", ["Yavaş model"]],
  ["SLOW", ["Yavaş model"]],
  ["MINI", ["Işık Mini"]],
  ["ışık", ["Işık Mini"]],
  ["ince", ["İnce model"]],
  ["  slow ", ["Yavaş model"]],
  ["model", ["Yavaş model", "İnce model"]],
])("%s araması ada ve koda bakar", (text, names) => {
  search(text);

  expect(shown()).toEqual(names);
});

test.each([
  ["Aktif", "Işık Mini"],
  ["Test", "Yavaş model"],
  ["Pasif", "İnce model"],
])("%s süzgeci yalnızca o durumdaki modelleri gösterir", (status, name) => {
  filter(status);

  expect(shown()).toEqual([name]);
  expect(screen.getByRole("button", { name: status }).getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByRole("button", { name: "Hepsi" }).getAttribute("aria-pressed")).toBe("false");

  filter("Hepsi");
  expect(shown()).toHaveLength(3);
});

test("arama ile süzgeç birlikte çalışır, sonuç yoksa yazar", () => {
  filter("Test");
  search("model");
  expect(shown()).toEqual(["Yavaş model"]);
  expect(screen.getByRole("status").textContent).toBe("1 model gösteriliyor.");

  search("mini");
  expect(shown()).toEqual([]);
  expect(screen.getByRole("status").textContent).toBe("Bu aramaya uyan model yok.");
  expect(screen.queryByRole("table")).toBeNull();
});
