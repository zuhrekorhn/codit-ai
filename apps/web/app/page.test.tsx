import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";

import Home from "./page";

test("ana sayfada ürünün adı ve giriş düğmesi görünür", () => {
  render(<Home />);

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Codit AI");
  expect(screen.getByRole("button", { name: "Giriş yap" })).toBeDefined();
});
