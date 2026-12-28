// Denetim konusunu açma, kapatma ve hassasiyet seçme testleri. Giden istek taklit edilir.
import type { ModerationTopic } from "@codit/api-client";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { topic } from "@/test/moderation";

import { ModerationControls } from "./moderation-controls";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  send.mockReset();
  refresh.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const dialog = () => screen.getByRole("dialog");
const press = (name: string) => fireEvent.click(within(dialog()).getByRole("button", { name }));
const show = (changes: Partial<ModerationTopic> = {}, lockedBy?: string) =>
  render(<ModerationControls topic={topic(changes)} canChooseLevel lockedBy={lockedBy} />);

test("kapatma onay ister ve yalnızca değişen alanı gönderir", async () => {
  send.mockResolvedValue(Response.json(topic({ is_enabled: false })));
  show();
  fireEvent.click(screen.getByRole("switch", { name: "Nefret söylemi, yazılan metin" }));
  expect(send).not.toHaveBeenCalled();

  press("Kapat");
  await waitFor(() => expect(dialog().textContent).toMatch(/Konu kapatıldı\./));
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PATCH");
  expect(new URL(request.url).pathname).toMatch(/\/moderation-topics\/text\/hate$/);
  expect(await request.json()).toEqual({ is_enabled: false });

  press("Tamam");
  await waitFor(() => expect(refresh).toHaveBeenCalled());
});

test.each(["text", "image_input"] as const)(
  "%s: kendine zarar kapatılırken ALO 183 uyarısı",
  (channel) => {
    show({ channel, topic: "self_harm" });
    fireEvent.click(screen.getByRole("switch"));
    expect(dialog().textContent).toMatch(/ALO 183/);
  },
);

test("hassasiyet eşikleri görülerek seçilir", async () => {
  send.mockResolvedValue(Response.json(topic({ level: "medium" })));
  show();
  fireEvent.click(screen.getByRole("button", { name: /Hassasiyeti değiştir/ }));

  expect(screen.getByRole<HTMLInputElement>("radio", { name: /Düşük/ }).checked).toBe(true);
  fireEvent.click(screen.getByRole("radio", { name: /Orta.*Eşik 0,19.*10\/10/ }));
  press("Kaydet");

  await waitFor(() => expect(dialog().textContent).toMatch(/Hassasiyet: Orta\./));
  expect(await send.mock.calls[0]![0].json()).toEqual({ level: "medium" });
});

test("cevap gelmezse sonuç bilinmiyor yazar, kapanınca sayfa yenilenir", async () => {
  send.mockRejectedValue(new Error("koptu"));
  show({ is_enabled: false });
  fireEvent.click(screen.getByRole("switch"));
  press("Aç");

  await waitFor(() => expect(dialog().textContent).toMatch(/ayar değişmiş olabilir/));
  press("Kapat");
  await waitFor(() => expect(refresh).toHaveBeenCalled());
});

test("servis kabul etmezse nedeni yazar", async () => {
  send.mockResolvedValue(Response.json({ code: "topic_protected" }, { status: 422 }));
  show();
  fireEvent.click(screen.getByRole("switch"));
  press("Kapat");
  await waitFor(() => expect(dialog().textContent).toMatch(/kabul etmedi/));
});

test("kilitli düğme pencere açmaz", () => {
  show({}, "neden");
  fireEvent.click(screen.getByRole("switch"));
  expect(screen.queryByRole("dialog")).toBeNull();
});
