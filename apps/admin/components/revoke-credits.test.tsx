// "Geri al" penceresinin testleri. Panelin sunucusuna giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { entry } from "@/test/credits";

import { RevokeCredits } from "./revoke-credits";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  send.mockReset();
  refresh.mockReset();
  vi.stubGlobal("fetch", send);
  render(
    <>
      <h2 id="hareketler" tabIndex={-1}>
        Kredi hareketleri
      </h2>
      <RevokeCredits rate={1000} entry={entry()} />
    </>,
  );
  fireEvent.click(screen.getByRole("button", { name: /^Hoş geldin kredisi, .*: geri al$/ }));
});
afterEach(cleanup);

const dialog = () => within(screen.getByRole("dialog"));
const press = (name: string) => fireEvent.click(dialog().getByRole("button", { name }));
const alertText = () => dialog().getByRole("alert").textContent;
const problem = (status: number, code: string) =>
  Response.json({ type: "", title: code, status, code, trace_id: "t" }, { status });

function submit() {
  fireEvent.change(dialog().getByLabelText("Neden"), { target: { value: "Yanlış verildi" } });
  press("Geri al");
}

test("servisin gerçekten geri aldığı tutar yazar", async () => {
  expect(dialog().getByText(/Harcanmamış 95,3 kredi geri alınır/)).toBeDefined();
  send.mockResolvedValue(Response.json(entry({ type: "revoke", amount_millicredits: -90_000 })));
  submit();

  expect((await dialog().findByRole("status")).textContent).toBe("90 kredi geri alındı.");
  const request = send.mock.calls[0]![0];
  expect(new URL(request.url).pathname).toContain(`/credit-grants/${entry().grant_id}/revoke`);
  expect(await request.json()).toEqual({ note: "Yanlış verildi" });
  press("Tamam");
  await waitFor(() => expect(document.activeElement?.textContent).toBe("Kredi hareketleri"));
});

test("neden yazılmadan geri alınmaz", () => {
  press("Geri al");
  expect(dialog().getByText("Nedenini yaz.")).toBeDefined();
  expect(send).not.toHaveBeenCalled();
});

test.each([
  ["nothing_to_revoke", /Geri alınacak kredi kalmamış/],
  ["grant_not_revocable", /Satın alınan kredi/],
])("%s hatasının nedeni yazar", async (code, text) => {
  send.mockResolvedValue(problem(409, code));
  submit();
  await waitFor(() => expect(alertText()).toMatch(text));
});

test("cevap gelmezse geri alınmış olabileceği yazar", async () => {
  send.mockRejectedValue(new TypeError("fetch failed"));
  submit();
  await waitFor(() => expect(alertText()).toMatch(/geri alınmış olabilir/));
  expect(dialog().getByRole("button", { name: "Tekrar dene" })).toBeDefined();
});
