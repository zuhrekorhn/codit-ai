// "Bakıldı" düğmesinin testleri. Giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { problem } from "@/test/fake-servers";

import { ReviewReport } from "./review-report";

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const press = () => fireEvent.click(screen.getByRole("button", { name: "Bakıldı işaretle" }));

test("işaretlenen satırda düğmenin yerine Bakıldı yazar, odak oraya geçer", async () => {
  send.mockResolvedValue(new Response(null, { status: 204 }));
  render(<ReviewReport messageId="k1" isReviewed={false} />);
  press();
  // İkinci basış yeni istek göndermez.
  press();

  await waitFor(() => expect(screen.queryByRole("button")).toBeNull());
  expect(send).toHaveBeenCalledTimes(1);
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PUT");
  expect(new URL(request.url).pathname).toMatch(/\/v1\/admin\/chat\/reports\/k1\/review$/);
  expect(document.activeElement?.textContent).toBe("Bakıldı");
});

test("işaretlenemezse nedeni yazar ve düğme kalır", async () => {
  send.mockResolvedValueOnce(problem(404, "not_found"));
  render(<ReviewReport messageId="k1" isReviewed={false} />);
  press();
  expect((await screen.findByRole("alert")).textContent).toMatch(/şikâyet artık yok/);

  send.mockRejectedValueOnce(new Error("bağlantı koptu"));
  press();
  await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/Sonuç alınamadı/));
  expect(screen.getByRole("button")).toBeDefined();
});
