// Görsel eklemenin testleri: yükleme, kaldırma, sınır ve hatalar.
import { Blob as NodeBlob } from "node:buffer";

import { act, renderHook } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import { useAttachments } from "./use-attachments";

type Upload = { request: Request; reply: (response: Response) => void };
let uploads: Upload[];

vi.mock("./shrink-image", async (original) => ({
  ...(await original<typeof import("./shrink-image")>()),
  // vitest jsdom'un dosyasını okuyamıyor, bu yüzden Node'unki döner.
  shrinkImage: async (file: Blob) => new NodeBlob(["foto"], { type: file.type }),
}));

beforeEach(() => {
  uploads = [];
  vi.stubGlobal(
    "fetch",
    (request: Request) =>
      new Promise<Response>((reply, refuse) => {
        request.signal.addEventListener("abort", () => refuse(new Error("durduruldu")));
        uploads.push({ request, reply });
      }),
  );
  // jsdom'da önizleme adresi yok.
  URL.createObjectURL = () => "blob:onizleme";
  URL.revokeObjectURL = vi.fn();
});

const photos = (count: number) =>
  Array.from({ length: count }, () => new File(["foto"], "a.png", { type: "image/png" }));

async function start(count = 1) {
  const { result } = renderHook(() => useAttachments("w1"));
  await act(async () => result.current.add(photos(count)));
  await vi.waitFor(() => expect(uploads).toHaveLength(Math.min(count, 5)));
  return result;
}

const finish = (index: number, response: Response) =>
  act(async () => uploads[index]!.reply(response));
const uploaded = (id: string) =>
  Response.json({ file_id: id, width: 1, height: 1 }, { status: 201 });

test("seçilen görsel hemen yüklenir, gövde dosyanın kendisidir", async () => {
  const images = await start();
  expect(images.current.isUploading).toBe(true);
  const { request } = uploads[0]!;
  expect(new URL(request.url).pathname).toBe("/api/v1/workspaces/w1/files");
  expect(request.headers.get("content-type")).toBe("image/png");
  expect(await request.text()).toBe("foto");

  await finish(0, uploaded("f1"));

  expect(images.current).toMatchObject({ isUploading: false, fileIds: ["f1"] });
});

test("kimlikler yüklenme değil seçilme sırasındadır", async () => {
  const images = await start(2);

  await finish(1, uploaded("f2"));
  await finish(0, uploaded("f1"));

  expect(images.current.fileIds).toEqual(["f1", "f2"]);
});

test("kaldırılan görselin yüklemesi durur", async () => {
  const images = await start();

  await act(async () => images.current.remove(images.current.items[0]!.key));

  expect(uploads[0]!.request.signal.aborted).toBe(true);
  expect(images.current).toMatchObject({ items: [], isUploading: false });
});

test("beşten fazlası eklenmez ve bu bildirilir", async () => {
  const images = await start(6);

  expect(images.current.items).toHaveLength(5);
  expect(images.current.isOverLimit).toBe(true);
});

test("yüklenemeyen görselin hata kodu görünür", async () => {
  const images = await start();

  await finish(0, Response.json({ code: "too_many_uploads" }, { status: 429 }));

  expect(images.current.items[0]?.errorCode).toBe("too_many_uploads");
  expect(images.current).toMatchObject({ hasFailed: true, isUploading: false, fileIds: [] });
});

test("geri dönen görseller yeniden yüklenmeden eklenir", async () => {
  const { result } = renderHook(() => useAttachments("w1"));

  act(() => result.current.restore(["f1"]));

  expect(result.current.fileIds).toEqual(["f1"]);
  expect(result.current.items[0]?.url).toBe("/api/v1/workspaces/w1/files/f1/content");
  expect(uploads).toEqual([]);
});
