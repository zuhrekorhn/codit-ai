// Panel menüsünün testleri.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { PanelMenu } from "./panel-menu";

afterEach(cleanup);

test("sayfalar gruplarının altında, açık sayfa işaretli", () => {
  render(<PanelMenu current="/modeller" />);

  const groups = within(screen.getByRole("navigation")).getAllByRole("heading");
  expect(groups.map((group) => group.textContent)).toEqual([
    "Genel",
    "Yapay zekâ yönetimi",
    "Ticari yönetim",
    "Sistem yönetimi",
  ]);
  const current = screen.getAllByRole("link").filter((link) => link.ariaCurrent === "page");
  expect(current.map((link) => link.textContent)).toEqual(["Modeller"]);
});

test("dar ekranın menüsü düğmeyle açılır, sayfa seçilince kapanır", () => {
  render(<PanelMenu current="/dashboard" />);
  fireEvent.click(screen.getByRole("button", { name: "Menüyü aç" }));

  const menu = within(screen.getByRole("dialog", { name: "Menü" }));
  expect(menu.getByRole("button", { name: "Çıkış yap" })).toBeDefined();
  const link = menu.getByRole("link", { name: "Modeller" });
  link.addEventListener("click", (event) => event.preventDefault());
  fireEvent.click(link);

  expect(screen.queryByRole("dialog")).toBeNull();
});
