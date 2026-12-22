// Cevabın markdown gösteriminin testleri: görünüm, güvenlik ve yarım gelmiş metin.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { Markdown } from "./markdown";

const show = (text: string, isStreaming = false) =>
  render(<Markdown text={text} isStreaming={isStreaming} />).container;
let written: string[];

beforeEach(() => {
  written = [];
  vi.stubGlobal("navigator", {
    clipboard: { writeText: async (text: string) => void written.push(text) },
  });
});
afterEach(cleanup);

test("başlık, liste, tablo ve bağlantı kendi öğeleriyle görünür", () => {
  show(
    "# Plan\n\n- **bir**\n- iki\n\n| Ad | Yaş |\n| --- | --- |\n| Ali | 5 |\n\n[site](https://a.com)",
  );

  expect(screen.getByRole("heading").textContent).toBe("Plan");
  expect(screen.getAllByRole("listitem").map((item) => item.textContent)).toEqual(["bir", "iki"]);
  expect(screen.getByRole("cell", { name: "Ali" })).toBeDefined();
  const link = screen.getByRole("link", { name: "site" });
  expect(link.getAttribute("href")).toBe("https://a.com");
  expect(link.getAttribute("target")).toBe("_blank");
  expect(link.getAttribute("rel")).toBe("noopener noreferrer");
});

test("cevabın içindeki HTML çalışmaz, yazı olarak görünür", () => {
  const html = '<img src="x" onerror="alert(1)"><script>alert(2)</script>';
  const page = show(`Bak:\n\n${html}\n\nve <b onclick="alert(3)">kalın</b>`);

  expect(page.querySelector("img, script, b, [onclick], [onerror]")).toBeNull();
  expect(page.textContent).toContain(html);
});

test.each([
  "javascript:alert(1)",
  "JaVaScRiPt:alert(1)",
  "java&#x0A;script:alert(1)",
  "data:text/html,alert(1)",
  "vbscript:msgbox(1)",
  "//baska.site/x",
  "/auth/logout",
])("%s bağlantı olmaz, yazısı kalır", (address) => {
  const page = show(`[tıkla](<${address}>)`);

  expect(page.querySelector("a")).toBeNull();
  expect(page.textContent).toBe("tıkla");
});

test("dış görsel yüklenmez, yerine bağlantısı çıkar", () => {
  const page = show("![Kedi](https://a.com/kedi.png?gizli=1)");

  expect(page.querySelector("img, picture, [src], [style]")).toBeNull();
  const link = screen.getByRole("link", { name: "Görsel: Kedi" });
  expect(link.getAttribute("href")).toBe("https://a.com/kedi.png?gizli=1");
});

test("bağlantının içindeki görsel iç içe bağlantı oluşturmaz", () => {
  const page = show("[![Kedi](https://a.com/k.png)](https://b.com)");

  expect(page.querySelectorAll("a a")).toHaveLength(0);
  expect(page.querySelector("img")).toBeNull();
});

test("kod bloğu renklenir, dili yazar ve olduğu gibi kopyalanır", async () => {
  const code = 'const a = "<b>";\n  return a;';
  const page = show(`\`\`\`js\n${code}\n\`\`\``);

  expect(screen.getByText("js")).toBeDefined();
  expect(page.querySelector("code .hljs-keyword")?.textContent).toBe("const");

  await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Kopyala" })));
  expect(written).toEqual([code]);
  expect(screen.getByRole("button", { name: "Kopyalandı" })).toBeDefined();
});

test("kopyalanamazsa söylenir", async () => {
  vi.stubGlobal("navigator", { clipboard: { writeText: () => Promise.reject(new Error()) } });
  show("```\nkod\n```");

  await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Kopyala" })));

  expect(screen.getByRole("button", { name: "Kopyalanamadı" })).toBeDefined();
});

test("bilinmeyen dil ve dilsiz kod da görünür", () => {
  show("```uydurma\nbir\n```\n\n```\niki\n```");

  expect(screen.getByText("bir")).toBeDefined();
  expect(screen.getByText("iki")).toBeDefined();
});

// Akarken yarım kalan satır önce başka bir şey gibi görünüp sonra değişseydi ekran zıplardı.
test.each([
  ["tablonun başlığı", "Liste:\n\n| Ad | Yaş |", "Liste:"],
  ["tablonun biten başlık satırı", "Liste:\n\n| Ad | Yaş |\n", "Liste:"],
  ["tablonun ayırıcı satırı", "Liste:\n\n| Ad | Yaş |\n| --- | -", "Liste:"],
  ["bağlantının adresi", "Bak: [belge](https://docs.py", "Bak: belge"],
  ["görselin adı", "Bak: ![Ked", "Bak:"],
  ["görselin adresi", "Bak: ![Kedi](https://a.com/k", "Bak:"],
  ["listeye başlayan çizgi", "Önce\n-", "Önce"],
  ["kod bloğunun başı", "Önce\n\n``", "Önce"],
  ["başlığın başı", "Önce\n\n##", "Önce"],
])("akarken yarım gelen %s bekletilir", (_, text, visible) => {
  const page = show(text, true);

  expect(page.textContent).toBe(visible);
  expect(page.querySelector("h1, h2, h3, h4, table, ul")).toBeNull();
});

test("akarken kapanmamış kod bloğu kod olarak görünür", () => {
  const page = show("```py\nx = 1\n``", true);

  expect(page.querySelector("pre")?.textContent.trim()).toBe("x = 1");
});

test("kodun içindeki tabloya benzeyen satır akarken de görünür", () => {
  const page = show("```\n| a | b |", true);

  expect(page.querySelector("pre")?.textContent.trim()).toBe("| a | b |");
});

test("kodun içindeki bağlantıya benzeyen yazı akarken de görünür", () => {
  expect(show("```\na[0](x", true).querySelector("pre")?.textContent.trim()).toBe("a[0](x");
});

test("biten cevapta hiçbir satır saklanmaz", () => {
  expect(show("Sonuç:\n\n| Ad | Yaş |").textContent).toContain("| Ad | Yaş |");
});

const CITED =
  "1 dolar 51,47 TL ([investing.com](https://www.investing.com/usd?a=1&utm_source=openai)).";

test("cümlenin sonundaki kaynak, sitenin adını taşıyan bağlantı olur", () => {
  const page = show(CITED);

  const link = screen.getByRole("link", { name: /^Kaynak: ?investing\.com$/ });
  expect(link.getAttribute("href")).toBe("https://www.investing.com/usd?a=1");
  expect(link.getAttribute("rel")).toBe("noopener noreferrer");
  expect(page.textContent).toBe("1 dolar 51,47 TL Kaynak: investing.com.");
});

test("aynı parantezdeki kaynakların hepsi bağlantı olur", () => {
  const page = show("Yağmurlu ([a.com](https://a.com/x), [b.com](https://www.b.com/y)) bugün.");

  expect(screen.getAllByRole("link").map((link) => link.textContent)).toEqual([
    "Kaynak: a.com",
    "Kaynak: b.com",
  ]);
  expect(page.textContent).toBe("Yağmurlu Kaynak: a.com Kaynak: b.com bugün.");
});

test("kaynağın adı modelin yazdığından değil adresten gelir", () => {
  show("Bak ([banka.com](https://kotu.site/x?utm_source=openai))");

  expect(screen.getByRole("link").textContent).toBe("Kaynak: kotu.site");
});

test("başka adlı bağlantı ve koddaki parantez olduğu gibi kalır", () => {
  const page = show("Bak ([belge](https://a.com)) ve `([a.com](https://a.com))`");

  expect(page.textContent).toBe("Bak (belge) ve ([a.com](https://a.com))");
});

test.each([5, 20, 45, 1])("akarken yarım gelen kaynak bekletilir (%d harf eksik)", (missing) => {
  const text = CITED.slice(0, -1);

  expect(show(text.slice(0, -missing), true).textContent).toBe("1 dolar 51,47 TL");
});
