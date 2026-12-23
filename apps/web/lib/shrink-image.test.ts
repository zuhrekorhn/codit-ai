// Görselin yüklenmeden önce hazırlanmasının testleri. jsdom çizim yapmadığı için tuval sahtedir.
import { beforeEach, expect, test, vi } from "vitest";

import { shrinkImage } from "./shrink-image";

const MB = 1024 * 1024;
let size: { width: number; height: number };
let drawn: { width: number; height: number; type: string }[];
// PNG olarak çizilen görselin boyu.
let pngBytes: number;

beforeEach(() => {
  size = { width: 800, height: 600 };
  drawn = [];
  pngBytes = 10;
  vi.stubGlobal("createImageBitmap", async () => ({ ...size, close: () => {} }));
  const context = { fillRect: () => {}, drawImage: () => {} };
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(context as never);
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation(function (
    this: HTMLCanvasElement,
    reply,
    type = "",
  ) {
    drawn.push({ width: this.width, height: this.height, type });
    reply(file(type, type === "image/png" ? pngBytes : 10));
  });
});

const file = (type: string, bytes = 10) => new Blob([new Uint8Array(bytes)], { type });

test("küçük ekran görüntüsü olduğu gibi yüklenir", async () => {
  const screenshot = file("image/png");

  expect(await shrinkImage(screenshot)).toBe(screenshot);
});

test("fotoğraf küçük olsa da yeniden çizilir, yönü doğru kalır", async () => {
  const photo = await shrinkImage(file("image/jpeg"));

  expect(photo.type).toBe("image/jpeg");
  expect(drawn).toEqual([{ width: 800, height: 600, type: "image/jpeg" }]);
});

test("büyük görselin uzun kenarı 2048 piksele iner, oranı değişmez", async () => {
  size = { width: 3000, height: 4096 };

  await shrinkImage(file("image/png"));

  expect(drawn).toEqual([{ width: 1500, height: 2048, type: "image/png" }]);
});

test("PNG olarak sığmayan görsel JPEG olur", async () => {
  pngBytes = 6 * MB;

  const image = await shrinkImage(file("image/png", 7 * MB));

  expect(image.type).toBe("image/jpeg");
});

test("desteklenmeyen ve bozuk dosyanın hata kodu ayrıdır", async () => {
  await expect(shrinkImage(file("image/gif"))).rejects.toThrow("unsupported_file_type");

  vi.stubGlobal("createImageBitmap", () => Promise.reject(new Error("bozuk")));
  await expect(shrinkImage(file("image/png"))).rejects.toThrow("unreadable_image");
});
