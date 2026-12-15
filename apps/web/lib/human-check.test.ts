// Turnstile'ın betiği taklit edilir: kod onu bir kez yükler, cevabını verir, kutuyu kaldırır.
import { afterEach, beforeEach, expect, test, vi } from "vitest";

type Options = { sitekey: string } & Record<string, (value?: string) => void>;
const render = vi.fn<(box: HTMLElement, options: Options) => string>(() => "k1");
const remove = vi.fn();
let proveHuman: typeof import("./human-check").proveHuman;

const scripts = () => [...document.head.querySelectorAll("script")];
const prove = () => proveHuman(document.createElement("div"), "anahtar");
const lastOptions = () => render.mock.calls.at(-1)![1];

async function rendered(times: number) {
  await vi.waitFor(() => expect(render).toHaveBeenCalledTimes(times));
}

beforeEach(async () => {
  vi.resetModules();
  render.mockClear();
  remove.mockClear();
  vi.stubGlobal("turnstile", { render, remove });
  ({ proveHuman } = await import("./human-check"));
});
afterEach(() => document.head.replaceChildren());

test("cevap alınır ve kutu kaldırılır, betik bir kez yüklenir", async () => {
  const first = prove();
  expect(new URL(scripts()[0]!.src).origin).toBe("https://challenges.cloudflare.com");
  scripts()[0]!.dispatchEvent(new Event("load"));
  await rendered(1);
  expect(lastOptions().sitekey).toBe("anahtar");
  lastOptions().callback!("cevap");

  expect(await first).toBe("cevap");
  expect(remove).toHaveBeenCalledWith("k1");

  const second = prove();
  await rendered(2);
  lastOptions()["error-callback"]!();
  await expect(second).rejects.toThrow("turnstile_failed");
  expect(scripts()).toHaveLength(1);
});

test("betik engellenirse hata verir, sonraki mesajda yeniden yüklenir", async () => {
  const blocked = prove();
  scripts()[0]!.dispatchEvent(new Event("error"));
  await expect(blocked).rejects.toThrow("turnstile_unreachable");

  const second = prove();
  expect(scripts()).toHaveLength(2);
  scripts()[1]!.dispatchEvent(new Event("load"));
  await rendered(1);
  lastOptions().callback!("cevap");
  expect(await second).toBe("cevap");
});
