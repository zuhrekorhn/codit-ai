// Bilinen modellerin kısa beklemeyle okunması.
import { afterEach, expect, test, vi } from "vitest";

import { knownModel } from "@/test/models";

import { loadKnownModelsQuickly } from "./known-models";

type Client = Parameters<typeof loadKnownModelsQuickly>[0];
const clientOf = (answer: Promise<unknown>) => ({ GET: () => answer }) as unknown as Client;

afterEach(() => vi.useRealTimers());

test("liste gecikirse sayfa beklemez", async () => {
  vi.useFakeTimers();
  const loaded = loadKnownModelsQuickly(clientOf(new Promise(() => {})));
  await vi.advanceTimersByTimeAsync(3_000);
  expect(await loaded).toBeNull();
});

test("zamanında gelen liste döner", async () => {
  const items = [knownModel()];
  expect(await loadKnownModelsQuickly(clientOf(Promise.resolve({ data: { items } })))).toEqual(
    items,
  );
});
