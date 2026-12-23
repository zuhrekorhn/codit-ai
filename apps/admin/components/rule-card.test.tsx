// Kural kartının testleri. Panelin sunucusuna giden istek taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { imageModel, model, rule } from "@/test/models";

import { RuleCard } from "./rule-card";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  send.mockReset();
  refresh.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const MODELS = ["m1", "m2", "m3"].map((id) => model({ id, display_name: `Model ${id}` }));

const select = (label: string) => screen.getByLabelText<HTMLSelectElement>(label);
const choose = (label: string, value: string) =>
  fireEvent.change(select(label), { target: { value } });
const save = () => fireEvent.click(screen.getByRole("button", { name: "Kaydet" }));
const result = () => screen.getByRole("status").textContent;

const card = (fallback: string | null = null) => (
  <RuleCard rule={rule({ primary_model_id: "m1", fallback_model_id: fallback })} models={MODELS} />
);

test("kuralın adı, modeli ve yedeği görünür", () => {
  render(card("m2"));

  expect(screen.getByRole("heading").textContent).toBe("Otomatik seçim");
  expect(select("Model").selectedOptions[0]!.textContent).toBe("Model m1");
  expect(select("Yedek model").selectedOptions[0]!.textContent).toBe("Model m2");
  // Ana model kendisinin yedeği olarak seçilemez.
  const fallbacks = [...select("Yedek model").options].map((option) => option.textContent);
  expect(fallbacks).toEqual(["Yok", "Model m2", "Model m3"]);
});

test("yeni seçim kaydedilir ve sayfa yenilenir", async () => {
  send.mockResolvedValue(Response.json(rule()));
  const { rerender } = render(card());
  choose("Model", "m2");
  choose("Yedek model", "m3");
  save();

  await waitFor(() => expect(refresh).toHaveBeenCalled());
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PUT");
  expect(new URL(request.url).pathname).toBe("/api/v1/admin/routing-rules/default");
  expect(await request.json()).toEqual({ primary_model_id: "m2", fallback_model_id: "m3" });
  expect(result()).toMatch(/^Kaydedildi/);

  // Servisten gelen yeni kuralla düğme yeniden kapanır.
  const saved = rule({ primary_model_id: "m2", fallback_model_id: "m3" });
  rerender(<RuleCard rule={saved} models={MODELS} />);
  save();
  expect(send).toHaveBeenCalledTimes(1);

  choose("Yedek model", "");
  expect(result()).toBe("");
  save();
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2));
  expect(await send.mock.calls[1]![0].json()).toMatchObject({ fallback_model_id: null });
});

test("yedek ana model yapılınca yedek boşalır", async () => {
  send.mockResolvedValue(Response.json(rule()));
  render(card("m2"));
  choose("Model", "m2");
  expect(select("Yedek model").value).toBe("");
  save();

  await waitFor(() => expect(send).toHaveBeenCalled());
  const sent = await send.mock.calls[0]![0].json();
  expect(sent).toEqual({ primary_model_id: "m2", fallback_model_id: null });
});

test("seçim değişmediyse istek gitmez", () => {
  render(card());
  save();
  choose("Model", "m2");
  choose("Model", "m1");
  save();

  expect(send).not.toHaveBeenCalled();
});

test.each([
  [401, /kural değişmedi/],
  [403, /yetkisi yok/],
  [422, /kapatılmış olabilir/],
  [502, /kural değişmiş olabilir/],
])("%d gelirse nedeni yazar, seçim durur", async (status, text) => {
  send.mockResolvedValue(Response.json({ code: "kod" }, { status }));
  render(card());
  choose("Model", "m2");
  save();

  await waitFor(() => expect(result()).toMatch(text));
  expect(select("Model").value).toBe("m2");
  expect(refresh).not.toHaveBeenCalled();
  expect(screen.queryByRole("link", { name: "Yeniden giriş yap" }) !== null).toBe(status === 401);
});

test("kaydederken ikinci istek gitmez, bağlantı koparsa söylenir", async () => {
  let fail!: (error: Error) => void;
  send.mockReturnValue(new Promise((_, reject) => (fail = reject)));
  render(card());
  choose("Model", "m2");
  save();
  fireEvent.submit(screen.getByRole("form"));
  expect(send).toHaveBeenCalledTimes(1);
  expect(select("Model").disabled).toBe(true);

  await act(async () => fail(new TypeError("Failed to fetch")));
  expect(result()).toMatch(/Yeniden kaydetmeyi dene/);
});

const IMAGES = ["g1", "g2"].map((id) => imageModel({ id, display_name: `Görsel ${id}` }));
const noImageRule = { task_type: "image", primary_model_id: null, fallback_model_id: null };

// Servis görselin kuralında yedeğe izin vermez, çizilemeyen görsel tekrar denenmez.
test("görselin kuralında yedek model yoktur", () => {
  render(<RuleCard rule={rule({ task_type: "image", primary_model_id: "g1" })} models={IMAGES} />);

  expect(screen.getByRole("heading").textContent).toBe("Görsel");
  expect(screen.getByText(/yedek model yok/)).toBeDefined();
  expect(screen.queryByLabelText("Yedek model")).toBeNull();
  expect([...select("Model").options].map((option) => option.textContent)).toEqual([
    "Görsel g1",
    "Görsel g2",
  ]);
});

test("açılmamış görsel kuralı model seçilince açılır", async () => {
  send.mockResolvedValue(Response.json(rule({ task_type: "image" }), { status: 201 }));
  render(<RuleCard rule={noImageRule} models={IMAGES} />);
  expect(select("Model").value).toBe("");
  save();
  expect(send).not.toHaveBeenCalled();

  choose("Model", "g2");
  save();
  await waitFor(() => expect(refresh).toHaveBeenCalled());
  const request = send.mock.calls[0]![0];
  expect(new URL(request.url).pathname).toBe("/api/v1/admin/routing-rules/image");
  expect(await request.json()).toEqual({ primary_model_id: "g2", fallback_model_id: null });
});

test("açık görsel modeli yoksa kart nedenini söyler", () => {
  render(<RuleCard rule={noImageRule} models={[]} />);

  expect(screen.getByText(/Seçilebilecek açık model yok/)).toBeDefined();
  expect(screen.queryByRole("button", { name: "Kaydet" })).toBeNull();
});

test("özet kuralı kapatılır, yedeği yoktur", async () => {
  send.mockResolvedValue(new Response(null, { status: 204 }));
  const summary = { task_type: "conversation_summary", fallback_model_id: null };
  const { rerender } = render(
    <RuleCard rule={{ ...summary, primary_model_id: "m1" }} models={MODELS} />,
  );
  expect(screen.queryByLabelText("Yedek model")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Kapat" }));
  await waitFor(() => expect(refresh).toHaveBeenCalled());

  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("DELETE");
  expect(new URL(request.url).pathname).toBe("/api/v1/admin/routing-rules/conversation_summary");
  rerender(<RuleCard rule={{ ...summary, primary_model_id: null }} models={MODELS} />);
  expect(result()).toMatch(/^Kapatıldı/);
  expect(select("Model").value).toBe("");
  expect(screen.queryByRole("button", { name: "Kapat" })).toBeNull();
});

test("kural kapatılamazsa nedeni görünür ve seçim kalır", async () => {
  send.mockResolvedValue(new Response(null, { status: 403 }));
  const summary = rule({ task_type: "conversation_summary", primary_model_id: "m1" });
  render(<RuleCard rule={summary} models={MODELS} />);

  fireEvent.click(screen.getByRole("button", { name: "Kapat" }));

  await waitFor(() => expect(result()).toMatch(/yetkisi yok/));
  expect(select("Model").value).toBe("m1");
  expect(refresh).not.toHaveBeenCalled();
});

test("cevap modelinin kuralı kapatılamaz", () => {
  render(card());

  expect(screen.queryByRole("button", { name: "Kapat" })).toBeNull();
});

test("açılmamış tür kuralında genel modelin cevapladığı yazar", () => {
  const coding = { task_type: "coding", primary_model_id: null, fallback_model_id: null };
  render(<RuleCard rule={coding} models={MODELS} />);

  expect(screen.getByRole("heading").textContent).toBe("Kod soruları");
  expect(select("Model").selectedOptions[0]!.textContent).toBe("Otomatik seçimin modeli");
  expect(select("Yedek model").value).toBe("");
  expect(screen.queryByRole("button", { name: "Kapat" })).toBeNull();
});

test("tür kuralı kapatılınca genel modele dönülür", async () => {
  send.mockResolvedValue(new Response(null, { status: 204 }));
  const coding = { task_type: "coding", fallback_model_id: null };
  const { rerender } = render(
    <RuleCard rule={{ ...coding, primary_model_id: "m1" }} models={MODELS} />,
  );

  fireEvent.click(screen.getByRole("button", { name: "Kapat" }));
  await waitFor(() => expect(refresh).toHaveBeenCalled());

  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("DELETE");
  expect(new URL(request.url).pathname).toBe("/api/v1/admin/routing-rules/coding");
  rerender(<RuleCard rule={{ ...coding, primary_model_id: null }} models={MODELS} />);
  expect(result()).toBe("Kapatıldı. Bu soruları artık otomatik seçimin modeli cevaplar.");
});
