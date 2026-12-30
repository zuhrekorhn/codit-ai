// Hesap silme ekranının testleri: silmeden önce ne söylendiği ve dönüş mesajları.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { DeleteAccount } from "./delete-account";

afterEach(cleanup);

test("silmeden önce geri alınamadığı ve e-postanın 25 gün kullanılamadığı yazar", () => {
  render(<DeleteAccount name="Ayşe" notice={null} />);

  expect(screen.getByText(/geri alamazsın/)).toBeDefined();
  expect(screen.getByText(/Aynı e-postayla .*25 gün sonra/)).toBeDefined();
  expect(screen.getByText("Ayşe")).toBeDefined();
});

test("silme düğmesi POST ile gider, kullanıcı vazgeçebilir", () => {
  render(<DeleteAccount name="Ayşe" notice={null} />);

  const button = screen.getByRole<HTMLButtonElement>("button", {
    name: "Hesabımı kalıcı olarak sil",
  });
  expect(button.form?.getAttribute("action")).toBe("/auth/delete-account");
  expect(button.form?.method).toBe("post");
  expect(screen.getByRole("link", { name: "Vazgeç" }).getAttribute("href")).toBe("/");
});

test("parolası doğrulanan kullanıcıya hesabın henüz silinmediği söylenir", () => {
  render(<DeleteAccount name="Ayşe" notice="verified" />);

  expect(screen.getByRole("status").textContent).toMatch(/henüz silinmedi/);
});

test.each([
  ["login_failed", /Parolan doğrulanamadı/],
  ["delete_failed", /Hesabın silinemedi/],
  ["last_admin", /tek yöneticisi sensin/],
] as const)("%s durumunda hata yazar", (notice, text) => {
  render(<DeleteAccount name="Ayşe" notice={notice} />);

  expect(screen.getByRole("alert").textContent).toMatch(text);
});
