// İşlem geçmişi sayfasının testleri. Değerlerin yazımı lib/audit-text.test.ts dosyasında.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { loadAdmins } from "@/lib/admins";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { plan } from "@/test/offers";
import { auditLog, model, TOKEN_PRICE } from "@/test/models";
import { user } from "@/test/users";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("@/lib/admins", () => ({ loadAdmins: vi.fn() }));

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
  vi.mocked(loadAdmins).mockResolvedValue({ status: "ready", admins: [] });
});
afterEach(cleanup);

const LOGS = "/v1/admin/model/audit-logs";
const page =
  (items: object[], next_cursor: string | null = null) =>
  () =>
    Response.json({ items, next_cursor });

type Answers = { logs: () => Response; models?: () => Response; query?: Record<string, string> };

// Servise giden adresi döner.
async function open({ logs, models, query = {} }: Answers) {
  let asked = "";
  servers.service = (request: Request) => {
    const { pathname, search } = new URL(request.url);
    if (pathname !== LOGS) {
      return models?.() ?? Response.json({ items: [model({ id: "m1", display_name: "Birinci" })] });
    }
    asked = search;
    return logs();
  };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));
  return new URLSearchParams(asked);
}

const rows = () =>
  screen.getAllByRole("listitem").filter((item) => item.querySelector("time") !== null);

test("kim, ne zaman, neyi değiştirdi görünür", async () => {
  await open({
    logs: page([
      auditLog(),
      auditLog({ id: "l2", actor_user_id: "12345678-abcd" }),
      auditLog({
        id: "l3",
        actor_type: "system",
        actor_user_id: null,
        action: "routing_rule.updated",
        target_type: "routing_rule",
        target_id: "default",
        before: { primary_model_id: "m9" },
        after: { primary_model_id: "m1" },
      }),
    ]),
  });

  const texts = rows().map((row) => row.textContent);
  expect(texts[0]).toMatch(/14 Aralık 2026 13:00Sen.*Model açıldı: Birinci.*Durum: Test Aktif/);
  expect(texts[1]).toMatch(/Yönetici 12345678(?!-)/);
  expect(texts[2]).toMatch(/Sistem.*Kural değişti: Otomatik seçim.*Model: m9 Birinci/);
  expect(within(rows()[0]!).getByRole("link", { name: "Birinci" }).getAttribute("href")).toBe(
    "/modeller/m1",
  );
  expect(screen.queryByRole("navigation", { name: "Sayfalar" })?.childElementCount).toBe(0);
});

test("yeni modelin uzun alan listesi kapalı gelir", async () => {
  const after = {
    display_name: "Yeni",
    code: "yeni",
    status: "test",
    kind: "text",
    provider: "openai",
    price: TOKEN_PRICE,
  };
  await open({
    logs: page([
      auditLog({ action: "model.created", before: null, after }),
      auditLog({ id: "l2" }),
    ]),
  });

  // Tarih seçici de açılır bir bölümdür, yalnızca kayıtların içindekiler sayılır.
  expect(rows().flatMap((row) => within(row).queryAllByRole("group"))).toHaveLength(1);
  expect(screen.getByText("6 alanı göster").closest("details")!.open).toBe(false);
});

test("sayfalar arasında imleçle gezilir", async () => {
  const first = await open({ logs: page([auditLog()], "a+b/c=") });
  expect(first.get("cursor")).toBeNull();
  expect(first.get("limit")).toBe("50");
  expect(screen.queryByRole("link", { name: "En yeni işlemler" })).toBeNull();
  const older = screen.getByRole("link", { name: "Daha eski işlemler" }).getAttribute("href")!;
  cleanup();

  const imlec = new URL(older, "http://localhost").searchParams.get("imlec")!;
  const second = await open({ logs: page([auditLog()]), query: { imlec } });
  expect(second.get("cursor")).toBe("a+b/c=");
  expect(screen.queryByRole("link", { name: "Daha eski işlemler" })).toBeNull();
  expect(screen.getByRole("link", { name: "En yeni işlemler" }).getAttribute("href")).toBe(
    "/islemler",
  );
});

test("denetim ayarı konusunun adıyla yazar ve sayfasına bağlanır", async () => {
  const asked = await open({
    logs: page([
      auditLog({
        action: "moderation_topic.updated",
        target_type: "moderation_topic",
        target_id: "text/hate",
        before: { is_enabled: true, level: "low" },
        after: { is_enabled: false, level: "low" },
      }),
    ]),
    query: { konu: "denetim" },
  });

  expect(asked.get("topic")).toBe("moderation");
  expect(rows()[0]!.textContent).toMatch(/Denetim ayarı değişti: Nefret söylemi, yazılan metin/);
  const link = screen.getByRole("link", { name: "Nefret söylemi, yazılan metin" });
  expect(link.getAttribute("href")).toBe("/denetim");
});

test("tarih ve konu servise gider, sonraki sayfada ve sekmede doğru taşınır", async () => {
  const query = { baslangic: "2026-12-01", bitis: "2026-12-05", konu: "fiyatlar", imlec: "a" };
  const asked = await open({ logs: page([auditLog()], "c&d"), query });

  expect(Object.fromEntries(asked)).toEqual({
    limit: "50",
    cursor: "a",
    from: "2026-12-01",
    to: "2026-12-05",
    topic: "prices",
  });
  const hrefOf = (name: string) => screen.getByRole("link", { name }).getAttribute("href");
  const filtered = "/islemler?baslangic=2026-12-01&bitis=2026-12-05&konu=fiyatlar";
  expect(hrefOf("Daha eski işlemler")).toBe(`${filtered}&imlec=c%26d`);
  expect(hrefOf("En yeni işlemler")).toBe(filtered);
  expect(hrefOf("Hepsi")).toBe("/islemler?konu=fiyatlar");
  // Konular sekmeye özeldir, öbür sekmeye geçince süzgeç kalmaz.
  expect(hrefOf("Krediler, paketler ve sınırlar")).toBe("/islemler?sekme=krediler");
  const form = screen.getByRole("button", { name: "Uygula" }).closest("form")!;
  expect(Object.fromEntries(new FormData(form))).toEqual({
    baslangic: "2026-12-01",
    bitis: "2026-12-05",
    konu: "fiyatlar",
    yonetici: "",
  });
});

test("süzgece uyan kayıt yoksa temizleme bağlantısı çıkar", async () => {
  await open({ logs: page([]), query: { konu: "kurallar" } });

  expect(screen.getByText(/Seçtiğin süzgeçlere uyan kayıt yok/)).toBeDefined();
  const clear = screen.getByRole("link", { name: "Süzgeçleri temizle" });
  expect(clear.getAttribute("href")).toBe("/islemler");
});

test("uygun olmayan tarihte nedeni yazar, servise sorulmaz", async () => {
  const query = { baslangic: "2026-12-05", bitis: "2026-12-01" };
  const asked = await open({ logs: page([auditLog()]), query });

  expect([...asked]).toEqual([]);
  expect(screen.getByRole("alert").textContent).toBe("Başlangıç tarihi bitişten sonra olamaz.");
  expect(screen.getByLabelText<HTMLInputElement>("Başlangıç").value).toBe("2026-12-05");
});

test("tanınmayan konu yok sayılır", async () => {
  const asked = await open({ logs: page([]), query: { konu: "krediler" } });

  expect(asked.get("topic")).toBeNull();
  expect(screen.getByText("Henüz bir işlem yok.")).toBeDefined();
});

// Hesabını silen herkesin adı aynıdır, kısa kimliği yazmazsa ikisi karışır.
test("işlemi yapan yöneticinin adı yazar, okunamazsa ya da silinmişse kısa kimliği", async () => {
  const actors = ["u1", "u7", "u7", "12345678-a", "87654321-b"];
  const asked: string[] = [];
  servers.service = (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === LOGS) {
      return page(actors.map((id, n) => auditLog({ id: `l${n}`, actor_user_id: id })))();
    }
    if (!pathname.startsWith("/v1/admin/users/")) return Response.json({ items: [] });
    asked.push(pathname.split("/").at(-1)!);
    if (pathname.endsWith("/u7")) {
      return Response.json({ ...user({ display_name: "Deniz Can" }), email_available: true });
    }
    if (pathname.endsWith("/12345678-a")) return problem(500, "internal_error");
    const deleted = user({
      display_name: "Silinmiş kullanıcı",
      deleted_at: "2026-12-01T00:00:00Z",
    });
    return Response.json({ ...deleted, email_available: true });
  };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve({}) }));

  expect(asked.sort()).toEqual(["12345678-a", "87654321-b", "u7"]);
  const people = rows().map((row) => row.querySelector("time")!.nextElementSibling!.textContent);
  expect(people).toEqual([
    "Sen",
    "Deniz Can",
    "Deniz Can",
    "Yönetici 12345678",
    "Yönetici 87654321",
  ]);
});

describe("yönetici süzgeci", () => {
  const DENIZ = "a1000000-0000-4000-8000-000000000002";
  const FORMER = "b2000000-0000-4000-8000-000000000003";
  const account = (user_id: string | null, display_name: string) => ({
    user_id,
    display_name,
    email: null,
    has_phone: true,
    is_blocked: false,
  });
  const admins = [account("u1", "Ayşe"), account(DENIZ, "Deniz Can"), account(null, "Elif")];
  const box = () => screen.getByLabelText<HTMLSelectElement>("Yönetici");
  const options = () => [...box().options].map((option) => option.text);

  beforeEach(() => {
    vi.mocked(loadAdmins).mockResolvedValue({ status: "ready", admins });
  });

  test("seçilen yönetici servise gider, sonraki sayfada ve öbür sekmede kalır", async () => {
    const asked = await open({
      logs: page([auditLog()], "c"),
      query: { yonetici: DENIZ, konu: "fiyatlar" },
    });

    expect(asked.get("actor_user_id")).toBe(DENIZ);
    expect(box().value).toBe(DENIZ);
    const hrefOf = (name: string) => screen.getByRole("link", { name }).getAttribute("href");
    expect(hrefOf("Daha eski işlemler")).toBe(`/islemler?konu=fiyatlar&yonetici=${DENIZ}&imlec=c`);
    expect(hrefOf("Krediler, paketler ve sınırlar")).toBe(
      `/islemler?sekme=krediler&yonetici=${DENIZ}`,
    );
    expect(hrefOf("Hepsi")).toBe(`/islemler?konu=fiyatlar&yonetici=${DENIZ}`);
    const current = screen.getByRole("link", { name: "Modeller, kurallar ve promptlar" });
    expect(current.getAttribute("aria-current")).toBe("page");
  });

  // Yetkisi kaldırılanın yaptıkları da süzülebilmeli. Siteye girmemiş kişinin kaydı olamaz.
  test("kutuda şu anki yöneticiler ve sayfadaki işlemleri yapanlar var", async () => {
    await open({ logs: page([auditLog({ actor_user_id: FORMER }), auditLog({ id: "l2" })]) });

    expect(options()).toEqual(["Bütün yöneticiler", "Sen", "Deniz Can", "Yönetici b2000000"]);
  });

  test("liste okunamazsa kayıtlar ve seçilen yönetici yine görünür", async () => {
    vi.mocked(loadAdmins).mockResolvedValue({ status: "unavailable" });
    await open({ logs: page([]), query: { yonetici: DENIZ } });

    expect(options()).toEqual(["Bütün yöneticiler", "Sen", "Yönetici a1000000"]);
    expect(screen.getByText(/Seçtiğin süzgeçlere uyan kayıt yok/)).toBeDefined();
    const clear = screen.getByRole("link", { name: "Süzgeçleri temizle" });
    expect(clear.getAttribute("href")).toBe("/islemler");
  });

  // Servis bozuk kimliğe 422 döner. Sayfa onu bozuk imleç sanıp durmadan yeniden açılırdı.
  test("bozuk kimlik yok sayılır", async () => {
    const asked = await open({ logs: page([auditLog()]), query: { yonetici: "deniz" } });

    expect(asked.get("actor_user_id")).toBeNull();
    expect(box().value).toBe("");
  });

  test("tek konusu olan sekmede de yönetici seçilir", async () => {
    let asked = "";
    servers.service = (request: Request) => {
      asked = new URL(request.url).pathname + new URL(request.url).search;
      return page([])();
    };
    const query = { sekme: "yuklemeler", yonetici: DENIZ };
    render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));

    expect(asked).toBe(`/v1/admin/media-jobs/audit-logs?limit=50&actor_user_id=${DENIZ}`);
    expect(box().value).toBe(DENIZ);
    expect(screen.queryByLabelText("Konu")).toBeNull();
  });
});

test("yönetici işlemleri kendi konusuyla süzülür", async () => {
  const asked: string[] = [];
  servers.service = (request: Request) => {
    const { pathname, search } = new URL(request.url);
    if (pathname.startsWith("/v1/admin/users/")) {
      return Response.json({ ...user({ display_name: "Deniz Can" }), email_available: true });
    }
    asked.push(pathname + search);
    return page([
      auditLog({
        action: "user.admin_added",
        target_type: "user",
        target_id: "u7",
        before: null,
        after: null,
      }),
    ])();
  };
  const query = { sekme: "kullanicilar", konu: "yoneticiler" };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));

  expect(asked).toEqual(["/v1/admin/account/audit-logs?limit=50&topic=admins"]);
  expect(rows()[0]!.textContent).toMatch(/Yönetici eklendi: Deniz Can/);
});

test("kullanıcı raporunu indirme, tarih aralığıyla görünür", async () => {
  const asked: string[] = [];
  servers.service = (request: Request) => {
    const { pathname, search } = new URL(request.url);
    asked.push(pathname + search);
    return page([
      auditLog({
        action: "user_report.downloaded",
        target_type: "user_report",
        target_id: "1",
        before: null,
        after: { from: "2026-12-01", to: "2026-12-18" },
      }),
    ])();
  };
  const query = { sekme: "kullanicilar", konu: "raporlar" };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));

  expect(asked).toEqual(["/v1/admin/account/audit-logs?limit=50&topic=reports"]);
  expect(rows()[0]!.textContent).toMatch(
    /Kullanıcı raporu indirildiİlk gün: +1 Aralık 2026Son gün: +18 Aralık 2026/,
  );
});

test("bozuk imleçle açılan sayfa ilk sayfaya döner", async () => {
  const opening = open({
    logs: () => problem(422, "validation_failed"),
    query: { imlec: "bozuk" },
  });

  await expect(opening).rejects.toMatchObject({ digest: expect.stringContaining("/islemler") });
});

test("model adları okunamazsa kayıtlar yine görünür", async () => {
  await open({ logs: page([auditLog()]), models: () => problem(500, "internal_error") });

  expect(rows()[0]!.textContent).toMatch(/Model açıldı: m1/);
});

test("kayıt yoksa söylenir, okunamazsa yeniden denenebilir", async () => {
  await open({ logs: page([]) });
  expect(screen.getByText("Henüz bir işlem yok.")).toBeDefined();
  cleanup();

  await open({ logs: () => problem(500, "internal_error") });
  expect(screen.getByRole("link", { name: "Tekrar dene" }).getAttribute("href")).toBe("/islemler");
  expect(screen.getByRole("link", { name: "İşlem geçmişi" }).getAttribute("aria-current")).toBe(
    "page",
  );
});

describe("krediler sekmesi", () => {
  const RATE = "/v1/admin/billing/credit-rate";
  const CREDIT_LOGS = "/v1/admin/billing/audit-logs";
  const granted = auditLog({
    action: "credit.granted",
    target_type: "workspace",
    target_id: "w1",
    before: null,
    after: { grant_id: "g1", amount_millicredits: 50_000, expires_at: null },
  });
  const updated = auditLog({
    id: "l2",
    action: "spending_limits.updated",
    target_type: "spending_limits",
    target_id: "1",
    before: { free_limit_cost: 200_000_000 },
    after: { free_limit_cost: 100_000_000 },
  });
  const owner = { user_id: "u7", display_name: "Ayşe Yılmaz", is_deleted: false };
  const owners = { items: [{ id: "w1", kind: "personal", name: "Kişisel", owner }] };

  test("kredilerin kendi konuları vardır, sekme süzgeçle birlikte kalır", async () => {
    const asked = await openCredits(page([updated], "c"), page([]), undefined, "sinirlar");

    expect(asked).toEqual([`${CREDIT_LOGS}?limit=50&topic=limits`]);
    const older = screen.getByRole("link", { name: "Daha eski işlemler" });
    expect(older.getAttribute("href")).toBe("/islemler?sekme=krediler&konu=sinirlar&imlec=c");
  });

  async function openCredits(
    logs: () => Response,
    names: () => Response,
    imlec?: string,
    konu?: string,
  ) {
    const asked: string[] = [];
    servers.service = (request: Request) => {
      const { pathname, search } = new URL(request.url);
      if (pathname === RATE) return Response.json({ credits_per_usd: 1000 });
      asked.push(pathname + search);
      return pathname === CREDIT_LOGS ? logs() : names();
    };
    const query = { sekme: "krediler", ...(imlec && { imlec }), ...(konu && { konu }) };
    render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));
    return asked;
  }

  test("değişen planın adı yazar", async () => {
    const changed = auditLog({
      action: "plan.updated",
      target_type: "plan",
      target_id: "p1",
      before: { price_usd_cents: 1000 },
      after: { price_usd_cents: 1200 },
    });
    await openCredits(page([changed]), () =>
      Response.json({ items: [plan()], credits_per_usd: 1000 }),
    );
    expect(screen.getByRole("link", { name: "Temel" }).getAttribute("href")).toBe("/paketler");
  });

  test("üyenin adı yazar ve sayfasına gider", async () => {
    const other = { ...granted, id: "l3" };
    const asked = await openCredits(page([granted, updated, other], "c"), () =>
      Response.json(owners),
    );

    expect(asked).toEqual([`${CREDIT_LOGS}?limit=50`, "/v1/admin/account/workspaces?id=w1"]);
    expect(rows()[0]!.textContent).toMatch(/Kredi verildi: Ayşe Yılmaz.*Miktar: +50 kredi/);
    const link = within(rows()[0]!).getByRole("link", { name: "Ayşe Yılmaz" });
    expect(link.getAttribute("href")).toBe("/kullanicilar/u7");
    expect(rows()[1]!.textContent).toMatch(/sınırları değiştiÜcretsiz kullanım sınırı: +2,00/);
    const hrefOf = (name: string) => screen.getByRole("link", { name }).getAttribute("href");
    expect(hrefOf("Daha eski işlemler")).toBe("/islemler?sekme=krediler&imlec=c");
    const tab = screen.getByRole("link", { name: "Krediler, paketler ve sınırlar" });
    expect(tab.getAttribute("aria-current")).toBe("page");
  });

  test("üyenin adı okunamazsa kayıt yine görünür", async () => {
    await openCredits(page([granted]), () => problem(500, "internal_error"));
    expect(rows()[0]!.textContent).toMatch(/Kredi verildi: w1/);
  });

  test("bozuk imleç aynı sekmenin başına döner", async () => {
    const opening = openCredits(() => problem(422, "validation_failed"), page([]), "bozuk");
    await expect(opening).rejects.toMatchObject({
      digest: expect.stringContaining("/islemler?sekme=krediler"),
    });
  });
});

test("kullanıcılar sekmesinde kimin neden engellendiği adıyla yazar", async () => {
  const asked: string[] = [];
  const target = { target_type: "user", target_id: "u7", before: null };
  const logs = [
    auditLog({ ...target, action: "user.unblocked", after: null }),
    auditLog({ ...target, id: "l2", action: "user.blocked", after: { reason: "abuse" } }),
    auditLog({ ...target, id: "l3", target_id: "u8", action: "user.unblocked", after: null }),
  ];
  servers.service = (request: Request) => {
    const { pathname, search } = new URL(request.url);
    asked.push(pathname + search);
    if (pathname === "/v1/admin/account/audit-logs") return page(logs, "c")();
    if (pathname === "/v1/admin/users/u7") return Response.json(user());
    return problem(500, "internal_error");
  };
  const query = { sekme: "kullanicilar" };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));

  // Aynı üye bir kez sorulur.
  expect(asked).toEqual([
    "/v1/admin/account/audit-logs?limit=50",
    "/v1/admin/users/u7",
    "/v1/admin/users/u8",
  ]);
  expect(rows()[0]!.textContent).toMatch(/Üyenin engeli kaldırıldı: Ayşe Yılmaz/);
  expect(rows()[1]!.textContent).toMatch(/Üye engellendi: Ayşe Yılmaz.*Neden: +Kötüye kullanım/);
  // Adı okunamayan üyenin kimliği yazar, bağlantısı yine çalışır.
  const link = within(rows()[2]!).getByRole("link", { name: "u8" });
  expect(link.getAttribute("href")).toBe("/kullanicilar/u8");
  const older = screen.getByRole("link", { name: "Daha eski işlemler" });
  expect(older.getAttribute("href")).toBe("/islemler?sekme=kullanicilar&imlec=c");
});

test("misafir ayarının değişikliği yazar, ayar bir üye gibi sorulmaz", async () => {
  const asked: string[] = [];
  const log = auditLog({
    action: "trial_settings.updated",
    target_type: "trial_settings",
    target_id: "1",
    before: { is_open: false, daily_cap: 200 },
    after: { is_open: true, daily_cap: 2000 },
  });
  servers.service = (request: Request) => {
    const { pathname, search } = new URL(request.url);
    asked.push(pathname + search);
    return page([log])();
  };
  const query = { sekme: "kullanicilar", konu: "ayarlar" };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));

  expect(asked).toEqual(["/v1/admin/account/audit-logs?limit=50&topic=settings"]);
  const text = rows()[0]!.textContent;
  expect(text).toMatch(/Misafir ayarı değişti/);
  expect(text).toMatch(/Misafir sohbeti: Kapalı Açık/);
  expect(text).toMatch(/Bütün misafirlerin günlük mesajı: 200 2\.000/);
});

test("şikâyetler sekmesinde hangi mesaja bakıldığı yazar", async () => {
  const asked: string[] = [];
  const log = auditLog({
    action: "report.reviewed",
    target_type: "report",
    target_id: "d39e26a8-26b1-4c20-bf05-6fa02fdfc196",
    before: null,
    after: null,
  });
  servers.service = (request: Request) => {
    const { pathname, search } = new URL(request.url);
    asked.push(pathname + search);
    return page([log])();
  };
  const query = { sekme: "sikayetler", konu: "sikayetler" };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));

  expect(asked).toEqual(["/v1/admin/chat/audit-logs?limit=50&topic=reports"]);
  expect(rows()[0]!.textContent).toMatch(/Sen.*Şikâyete bakıldı: Mesaj d39e26a8$/);
  const link = within(rows()[0]!).getByRole("link", { name: "Mesaj d39e26a8" });
  expect(link.getAttribute("href")).toBe("/sikayetler?durum=bakilan");
});

test("yükleme sınırının değişikliği kendi sekmesinde, konu süzgeci olmadan görünür", async () => {
  const asked: string[] = [];
  const log = auditLog({
    action: "upload_settings.updated",
    target_type: "upload_settings",
    target_id: "1",
    before: { images_per_hour: 60 },
    after: { images_per_hour: 100 },
  });
  servers.service = (request: Request) => {
    const { pathname, search } = new URL(request.url);
    asked.push(pathname + search);
    return page([log])();
  };
  const query = { sekme: "yuklemeler", konu: "ayarlar" };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));

  expect(asked).toEqual(["/v1/admin/media-jobs/audit-logs?limit=50"]);
  expect(rows()[0]!.textContent).toMatch(/Saatlik yükleme sınırı değişti.*60 100$/);
  expect(screen.queryByLabelText("Konu")).toBeNull();
});

test("yetkisi olmayan kullanıcı için kayıt okunmaz", async () => {
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  await open({ logs: page([]) });

  expect(screen.getByRole("alert").textContent).toMatch(/yetkisi yok/);
  expect(servers.calls).toEqual([]);
});

test("sınav ve okuma kaydından kendi sayfasına gidilir", async () => {
  await open({
    logs: page([
      auditLog({ action: "eval_run.started", target_type: "eval_run", target_id: "r1" }),
      auditLog({
        id: "l2",
        action: "eval_reading.finished",
        target_type: "eval_reading",
        target_id: "o1",
      }),
    ]),
  });

  const hrefs = rows().map((row) => within(row).getByRole("link").getAttribute("href"));
  expect(hrefs).toEqual(["/soru-setleri/r1", "/soru-setleri/okuma/o1"]);
});
