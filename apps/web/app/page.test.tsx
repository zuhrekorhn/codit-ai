import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { Home } from "./home";

afterEach(cleanup);

test("giriş yapmamış kullanıcı giriş düğmesini görür", () => {
  render(<Home signedIn={false} loginFailed={false} />);

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Codit AI");
  expect(screen.getByRole("link", { name: "Giriş yap" }).getAttribute("href")).toBe("/auth/login");
  expect(screen.queryByRole("alert")).toBeNull();
});

test("giriş başarısız olunca kullanıcıya söylenir", () => {
  render(<Home signedIn={false} loginFailed />);

  expect(screen.getByRole("alert").textContent).toBe("Giriş tamamlanamadı. Tekrar dener misin?");
});

test("giriş yapmış kullanıcı POST ile çıkış yapar", () => {
  render(<Home signedIn loginFailed={false} />);

  const form = screen.getByRole<HTMLButtonElement>("button", { name: "Çıkış yap" }).form;
  expect(form?.getAttribute("action")).toBe("/auth/logout");
  expect(form?.method).toBe("post");
  expect(screen.queryByRole("link", { name: "Giriş yap" })).toBeNull();
});
