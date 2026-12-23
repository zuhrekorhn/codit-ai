// Sunucunun yerine geçen fetch. Sohbet ekranı her cevaptan sonra doluluğu arkada sorar. Konusu o
// olmayan testler bu isteği görmez, özet kapalıymış gibi cevap alır.
import { vi } from "vitest";

const DISABLED = {
  enabled: false,
  fullness_percent: 0,
  state: "idle",
  can_summarize: false,
  summarized_until_seq: null,
};

export function stubServer(reply: (request: Request) => Promise<Response>) {
  vi.stubGlobal("fetch", async (request: Request) =>
    new URL(request.url).pathname.endsWith("/context") ? Response.json(DISABLED) : reply(request),
  );
}
