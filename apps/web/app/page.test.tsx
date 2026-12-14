import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { Home } from "./home";

afterEach(cleanup);

test("giriş yapmamış kullanıcı giriş düğmesini görür", () => {
  render(<Home visitor={{ status: "anonymous" }} loginFailed={false} />);

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Codit AI");
  expect(screen.getByRole("link", { name: "Giriş yap" }).getAttribute("href")).toBe("/auth/login");
  expect(screen.queryByRole("alert")).toBeNull();
});

test("giriş başarısız olunca kullanıcıya söylenir", () => {
  render(<Home visitor={{ status: "anonymous" }} loginFailed />);

  expect(screen.getByRole("alert").textContent).toBe("Giriş tamamlanamadı. Tekrar dener misin?");
});

test("hesabını silen kullanıcıya silindiği söylenir", () => {
  render(<Home visitor={{ status: "anonymous" }} loginFailed={false} accountDeleted />);

  expect(screen.getByRole("status").textContent).toMatch(/Hesabın silindi/);
  expect(screen.getByRole("link", { name: "Giriş yap" })).toBeDefined();
});

test("profili açılamayan kullanıcı POST ile çıkış yapabilir", () => {
  render(<Home visitor={{ status: "preparing" }} loginFailed={false} />);

  const form = screen.getByRole<HTMLButtonElement>("button", { name: "Çıkış yap" }).form;
  expect(form?.getAttribute("action")).toBe("/auth/logout");
  expect(form?.method).toBe("post");
});

test.each([
  ["preparing", "Hesabın henüz hazır değil. Biraz sonra tekrar dener misin?", "/auth/login"],
  ["unavailable", "Şu an bilgilerine ulaşamıyoruz. Biraz sonra tekrar dener misin?", "/"],
] as const)("%s durumunda ne yapacağı söylenir, çıkış da yapabilir", (status, text, href) => {
  render(<Home visitor={{ status }} loginFailed={false} />);

  expect(screen.getByRole("alert").textContent).toBe(text);
  expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe(href);
  expect(screen.getByRole("button", { name: "Çıkış yap" })).toBeDefined();
});
