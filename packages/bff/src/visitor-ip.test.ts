// Ziyaretçinin IP'sinin hangi başlıktan okunduğunu dener.
import { afterEach, expect, test, vi } from "vitest";

import { visitorIp } from "./visitor-ip";

afterEach(() => vi.unstubAllEnvs());

function read(headers: Record<string, string>) {
  return visitorIp(new Headers(headers));
}

test("ayar yoksa tarayıcının yazdığı başlığa güvenilmez", () => {
  vi.stubEnv("CLIENT_IP_HEADER", "");

  expect(read({ "x-forwarded-for": "203.0.113.7" })).toBeUndefined();
});

test("IP ayarda adı yazan başlıktan okunur", () => {
  vi.stubEnv("CLIENT_IP_HEADER", "cf-connecting-ip");

  expect(read({ "cf-connecting-ip": "203.0.113.7", "x-forwarded-for": "198.51.100.1" })).toBe(
    "203.0.113.7",
  );
});

test("birden çok adres varsa en sağdakini öndeki sunucu yazmıştır, o okunur", () => {
  vi.stubEnv("CLIENT_IP_HEADER", "x-forwarded-for");

  expect(read({ "x-forwarded-for": "198.51.100.1, 2001:db8::7" })).toBe("2001:db8::7");
});

test("başlık yoksa ya da IP değilse boş döner", () => {
  vi.stubEnv("CLIENT_IP_HEADER", "cf-connecting-ip");

  expect(read({})).toBeUndefined();
  expect(read({ "cf-connecting-ip": "adres-degil" })).toBeUndefined();
});
