// Tek üyenin sayfasının testleri.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { balance, entry } from "@/test/credits";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { user } from "@/test/users";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(cleanup);

const ID = user().user_id;
const CREDITS = `/v1/admin/workspaces/${user().personal_workspace_id}`;

type Answers = { [path: string]: () => Response };

async function open(answers: Answers = {}, query: Record<string, string> = {}) {
  const asked: string[] = [];
  const all: Answers = {
    [`/v1/admin/users/${ID}`]: () => Response.json({ ...user(), email_available: true }),
    [`${CREDITS}/credits`]: () => Response.json(balance()),
    [`${CREDITS}/credit-entries`]: () => Response.json({ items: [entry()], next_cursor: null }),
    ...answers,
  };
  servers.service = (request: Request) => {
    const { pathname, search } = new URL(request.url);
    asked.push(pathname + search);
    return all[pathname]!();
  };
  const params = Promise.resolve({ id: ID });
  render(await Page({ params, searchParams: Promise.resolve(query) }));
  return asked;
}

const fieldOf = (name: string) => screen.getByText(name).nextElementSibling!.textContent;
const plain = (text: string | null) => text!.replaceAll("\u00a0", " ");

test("üyenin hesabı ve kalan kredisi görünür", async () => {
  await open();

  expect(screen.getByRole("heading", { level: 1 }).textContent).toContain("Ayşe Yılmaz");
  expect(fieldOf("E-posta")).toBe("ayse@ornek.com");
  expect(fieldOf("Kullanıcı kimliği")).toBe(ID);
  expect(screen.getByText("95,3 kredi")).toBeDefined();
  expect(fieldOf("Süren cevaplar için ayrılan")).toBe("4,7 kredi");
  expect(fieldOf("Süresi ilk dolacak")).toBe("95,3 kredi, 18 Ocak 2027 15:00");
});

test("her hareketin adı, kaynağı ve tutarı yazar", async () => {
  const spend = { source: "trial", remaining_millicredits: null, expires_at: null } as const;
  const items = [
    entry({ id: "1", type: "spend", amount_millicredits: -1_234, spent_on: "chat", ...spend }),
    entry({ id: "2", type: "revoke", amount_millicredits: -50_000, note: "Yanlış", ...spend }),
    entry({ id: "3", type: "expire", amount_millicredits: -5, ...spend }),
    entry({ id: "4", source: "adjustment", amount_millicredits: 1_000_000, expires_at: null }),
  ];
  await open({ [`${CREDITS}/credit-entries`]: () => Response.json({ items, next_cursor: null }) });

  const rows = screen.getAllByRole("row").slice(1);
  const cells = rows.map((row) => within(row).getAllByRole("cell"));
  expect(cells.map((row) => plain(row[2]!.textContent))).toEqual([
    "-1,234",
    "-50",
    "-0,005",
    "+1.000",
  ]);
  expect(cells[0]![1]!.textContent).toContain("Sohbet cevabıKaynağı: hoş geldin kredisi");
  expect(cells[1]![1]!.textContent).toContain("Not: Yanlış");
  expect(cells[2]![1]!.textContent).toContain("Süresi doldu");
  expect(cells[3]![1]!.textContent).toContain("Elle verilen krediKalanı: 95,3 kredi");
});

test("hareketler sayfa sayfa gezilir", async () => {
  const page = () => Response.json({ items: [entry()], next_cursor: "c&d" });
  const asked = await open({ [`${CREDITS}/credit-entries`]: page }, { imlec: "a+b" });

  expect(asked).toContain(`${CREDITS}/credit-entries?limit=20&cursor=a%2Bb`);
  const hrefOf = (name: string) => screen.getByRole("link", { name }).getAttribute("href");
  expect(hrefOf("En yeni hareketler")).toBe(`/kullanicilar/${ID}`);
  expect(hrefOf("Daha eski hareketler")).toBe(`/kullanicilar/${ID}?imlec=c%26d`);
});

test("hareketler tarihe ve türe göre süzülür, süzgeç sonraki sayfada kalır", async () => {
  const page = () => Response.json({ items: [entry()], next_cursor: "c" });
  const query = { baslangic: "2026-12-01", bitis: "2026-12-05", tur: "geri-alinan" };
  const asked = await open({ [`${CREDITS}/credit-entries`]: page }, query);

  expect(asked).toContain(
    `${CREDITS}/credit-entries?limit=20&from=2026-12-01&to=2026-12-05&type=revoke`,
  );
  const hrefOf = (name: string) => screen.getByRole("link", { name }).getAttribute("href");
  const filtered = `/kullanicilar/${ID}?baslangic=2026-12-01&bitis=2026-12-05&tur=geri-alinan`;
  expect(hrefOf("Daha eski hareketler")).toBe(`${filtered}&imlec=c`);
  // Süzgeç değişince sayfa hareketlerin olduğu yere iner.
  expect(hrefOf("Bu ay")).toBe(`/kullanicilar/${ID}?aralik=bu-ay&tur=geri-alinan#hareketler`);
});

test("süzgece uyan hareket yoksa temizleme bağlantısı çıkar", async () => {
  const empty = () => Response.json({ items: [], next_cursor: null });
  await open({ [`${CREDITS}/credit-entries`]: empty }, { tur: "harcama" });

  expect(screen.getByText(/Seçtiğin süzgeçlere uyan kayıt yok/)).toBeDefined();
  expect(screen.queryByText(/Henüz hareket yok/)).toBeNull();
});

test("uygun olmayan tarihte hesap görünür, hareketlerin yerinde hata yazar", async () => {
  await open({}, { baslangic: "2026-12-05", bitis: "2026-12-01" });

  expect(screen.getByText("95,3 kredi")).toBeDefined();
  expect(screen.getByRole("alert").textContent).toBe("Başlangıç tarihi bitişten sonra olamaz.");
  expect(screen.queryByRole("table")).toBeNull();
});

test("bozuk imleç hareketlerin başına döner", async () => {
  const bad = () => problem(422, "validation_failed");
  const opened = open({ [`${CREDITS}/credit-entries`]: bad }, { imlec: "bozuk" });
  await expect(opened).rejects.toMatchObject({
    digest: expect.stringContaining(`/kullanicilar/${ID};`),
  });
});

test("kredi okunamazsa üyenin adı ve e-postası yine görünür", async () => {
  await open({ [`${CREDITS}/credits`]: () => problem(503, "service_unavailable") });

  expect(fieldOf("E-posta")).toBe("ayse@ornek.com");
  expect(screen.getByRole("alert").textContent).toMatch(/Kredi bilgileri şu an okunamıyor/);
});

test.each([
  [{ email: null, email_available: false }, "Şu an okunamıyor"],
  [{ email: null, email_available: true }, "Yok"],
  [
    { email: null, email_available: true, deleted_at: "2026-12-19T10:00:00Z" },
    "Hesap silindiği için gösterilmiyor",
  ],
])("e-posta yoksa nedeni yazar (%#)", async (changes, text) => {
  await open({ [`/v1/admin/users/${ID}`]: () => Response.json({ ...user(), ...changes }) });
  expect(fieldOf("E-posta")).toBe(text);
});

test("yalnızca kalanı olan ve satın alınmamış kredi geri alınabilir", async () => {
  const items = [
    entry({ id: "1" }),
    entry({ id: "2", source: "adjustment" }),
    entry({ id: "3", source: "pack" }),
    entry({ id: "4", remaining_millicredits: 0 }),
    entry({ id: "5", type: "revoke", remaining_millicredits: null }),
  ];
  await open({ [`${CREDITS}/credit-entries`]: () => Response.json({ items, next_cursor: null }) });
  const rows = screen.getAllByRole("row").slice(1);
  const buttons = rows.map((row) => within(row).queryAllByRole("button").length);
  expect(buttons).toEqual([1, 1, 0, 0, 0]);
});

test("hesabını silen üyenin kredisi değiştirilemez", async () => {
  const deleted = {
    ...user(),
    email: null,
    email_available: true,
    deleted_at: "2026-12-19T10:00:00Z",
  };
  await open({ [`/v1/admin/users/${ID}`]: () => Response.json(deleted) });
  expect(screen.queryByRole("button", { name: "Kredi ver" })).toBeNull();
  expect(screen.queryByRole("button", { name: /geri al/ })).toBeNull();
});

test("olmayan üyenin sayfası açılmaz", async () => {
  const opened = open({ [`/v1/admin/users/${ID}`]: () => problem(404, "not_found") });
  await expect(opened).rejects.toThrow(/404|NOT_FOUND/);
});

describe("engelleme", () => {
  const BLOCKED = { blocked_at: "2026-12-27T06:00:00Z" };
  const openUser = (changes: object) =>
    open({
      [`/v1/admin/users/${ID}`]: () => Response.json({ ...user(changes), email_available: true }),
    });
  const button = (name: string) => screen.queryByRole("button", { name });

  test("engelli üyenin rozeti, zamanı ve engeli kaldırma düğmesi görünür", async () => {
    await openUser(BLOCKED);

    expect(screen.getByText("Engelli")).toBeDefined();
    expect(fieldOf("Engellendi")).toBe("27 Aralık 2026 09:00");
    expect(button("Engeli kaldır")).not.toBeNull();
    expect(button("Engelle")).toBeNull();
    // Engelli üyenin kredisi de yönetilebilir.
    expect(button("Kredi ver")).not.toBeNull();
    expect(screen.queryByText(/henüz uygulanmadı/)).toBeNull();
  });

  test.each([
    [BLOCKED, "Üye engellendi ama henüz uygulanmadı."],
    [{}, "Engel kaldırıldı ama henüz uygulanmadı."],
  ])("bekleyen işlem sayfada yazar", async (changes, text) => {
    await openUser({ ...changes, is_block_pending: true });

    expect(screen.getByRole("alert").textContent).toContain(text);
  });

  test("yönetici kendini, kimse de silinmiş hesabı engelleyemez", async () => {
    await open();
    expect(button("Engelle")).not.toBeNull();
    cleanup();

    await openUser({ ...BLOCKED, deleted_at: "2026-12-27T07:00:00Z" });
    expect(button("Engeli kaldır")).toBeNull();
    expect(screen.queryByText("Engelli")).toBeNull();
    cleanup();

    const client = gatewayClient("erisim");
    vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: ID });
    await open();
    expect(button("Engelle")).toBeNull();
  });
});
