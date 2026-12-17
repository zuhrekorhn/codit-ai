// Cevaptaki formüllerin testleri: hangi yazı formüldür, nasıl çizilir ve akarken nasıl bekler.
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { Markdown } from "./markdown";

afterEach(cleanup);

const show = (text: string, isStreaming = false) =>
  render(<Markdown text={text} isStreaming={isStreaming} />).container;
// KaTeX, çizdiği formülün LaTeX halini ekran okuyucular için sayfada saklar.
const formulas = (page: Element) =>
  [...page.querySelectorAll("annotation")].map((item) => item.textContent);
// Formül paketi ilk formülde yüklenir, bu yüzden beklenir.
async function showMath(text: string) {
  const page = show(text);
  await waitFor(() => expect(page.querySelector(".katex")).not.toBeNull());
  return page;
}

test("satır içi formül yazının arasında, ayrı formül kendi satırında çizilir", async () => {
  const page = await showMath("Alan \\(x^2\\) olur:\n\n\\[\n\\frac{1}{2}\n\\]\n\nBitti.");

  expect(formulas(page)).toEqual(["x^2", "\\frac{1}{2}"]);
  expect(page.querySelector("p .katex")?.closest(".katex-display")).toBeNull();
  expect(formulas(page.querySelector(".katex-display")!)).toEqual(["\\frac{1}{2}"]);
  expect(page.textContent).toContain("Bitti.");
});

test("ayrı formülün kutusu klavyeyle de kaydırılabilir", async () => {
  await showMath("\\[a + b\\] ve \\(c\\)");

  expect(screen.getAllByRole("group", { name: "Formül" }).map((box) => box.tabIndex)).toEqual([0]);
});

test("cümlenin içinde açılan ayrı formül de kendi satırında çizilir", async () => {
  const page = await showMath("Sonuç \\[ x = 1 \\] olur.");

  expect(formulas(page.querySelector(".katex-display")!)).toEqual(["x = 1"]);
});

test("formül listenin girintisini bozmaz", async () => {
  const page = await showMath(
    "1. Böl:\n   \\[\n   a = 2\n   \\]\n   sonra topla.\n2. \\[b\\]\n\n    \\(c\\)\n3. Bitir.",
  );

  expect(page.querySelectorAll("ol")).toHaveLength(1);
  const items = [...page.querySelectorAll("li")];
  expect(items.map(formulas)).toEqual([["a = 2"], ["b", "c"], []]);
  expect(items[0]!.textContent).toContain("sonra topla.");
});

test("alıntının içindeki formüle alıntının işareti karışmaz", async () => {
  const page = await showMath("> Kural:\n> \\[\n> a\n> = b\n> \\]");

  expect(formulas(page.querySelector("blockquote")!)).toEqual(["a\n= b"]);
});

test("satır aralığı yazan \\\\[4pt] yeni bir formül başlatmaz", async () => {
  const source = "\\begin{aligned} a &= 1 \\\\[4pt] b &= 2 \\end{aligned}";
  const page = await showMath(`\\[${source}\\]`);

  expect(formulas(page)).toEqual([source]);
  expect(page.querySelector(".katex-error")).toBeNull();
});

test("içinde boş satır olan formül bölünmez", async () => {
  const page = await showMath("\\[\na = 1\n\n+ 2\n\\]");

  expect(formulas(page)).toEqual(["a = 1\n\n+ 2"]);
});

test("tablodaki formül hücreyi bozmaz", async () => {
  const page = await showMath("| Ad | Değer |\n| --- | --- |\n| Mutlak | \\(|x| + \\|y\\|\\) |");

  expect(page.querySelectorAll("td")).toHaveLength(2);
  expect(formulas(page.querySelectorAll("td")[1]!)).toEqual(["|x| + \\|y\\|"]);
});

test("koddaki formül olduğu gibi kalır", async () => {
  const page = await showMath(
    "`\\(a\\)` ile `\\(` ve `\\)`\n\n```tex\n\\[b\\] $$\n```\n\n- liste\n\n    ```\n    \\(c\\)\n    ```\n\nara\n\n    \\(d\\)\n\n\\(e\\)",
  );

  expect(formulas(page)).toEqual(["e"]);
  expect([...page.querySelectorAll("code")].map((code) => code.textContent.trim())).toEqual([
    "\\(a\\)",
    "\\(",
    "\\)",
    "\\[b\\] $$",
    "\\(c\\)",
    "\\(d\\)",
  ]);
});

test.each(["Fiyatı $10.", "5$ ile 10$ arası", "ucuz ($$) ya da orta ($$)", "$$(a)$$ ve $x$"])(
  "para işareti formül olmaz: %s",
  async (text) => {
    expect(show(text).textContent).toBe(text);
    // Yanında gerçek bir formül varken de yazı kalır.
    const page = await showMath(`${text}\n\n\\(x\\)`);
    expect(formulas(page)).toEqual(["x"]);
    expect(page.querySelector("p")?.textContent).toBe(text);
  },
);

test("formüle bitişik para işareti formülü bozmaz", async () => {
  const page = await showMath("5$\\(a\\)$ ve \\(\\$b\\$\\)");

  expect(formulas(page)).toEqual(["a", "\\$b\\$"]);
  expect(page.querySelector("p")?.textContent.startsWith("5$")).toBe(true);
});

test("kapanmayan formül biten cevapta yazı olarak kalır, sonraki formülü yutmaz", async () => {
  const page = await showMath("Yarım \\(a kaldı.\n\nTam \\(b\\)");

  expect(formulas(page)).toEqual(["b"]);
  expect(page.textContent).toContain("Yarım (a kaldı.");
});

test("formül bağlantı, görsel ya da dev bir kutu ekleyemez", async () => {
  const page = await showMath(
    "\\(\\href{https://a.com}{x} \\includegraphics{https://a.com/k.png} \\rule{9999em}{9999em}\\)",
  );

  expect(page.querySelector("a, img, [href], [src]")).toBeNull();
  const sizes = [...page.querySelectorAll<HTMLElement>("[style]")].flatMap(({ style }) =>
    [style.width, style.height, style.borderRightWidth, style.borderTopWidth].map(parseFloat),
  );
  expect(Math.max(...sizes.filter(Number.isFinite))).toBeLessThan(100);
});

test("çizilemeyen formül sayfayı bozmaz, LaTeX hali görünür", async () => {
  const page = show("Önce \\(\\frac{1\\) sonra");

  await waitFor(() => expect(page.querySelector(".katex-error")).not.toBeNull());
  expect(page.textContent).toBe("Önce \\frac{1 sonra");
});

test("Türkçe harfli formül konsola uyarı yazmaz", async () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  await showMath("\\(P(\\text{arızalı, güneş}) = ağ\\)");

  expect(warn).not.toHaveBeenCalled();
});

test("akan cevabın hiçbir adımında hata ya da yarım formül görünmez", async () => {
  await showMath("\\(x\\)");
  const text =
    "Alan \\(\\frac{a}{b}\\) ve:\n\n\\[\n\\begin{aligned}\na &= 1 \\\\[4pt]\n\nb &= \\left| 2 \\right|\n\\end{aligned}\n\\]\n\n- `\\(k\\)` ve \\(c\\)\n\n| A | B |\n| --- | --- |\n| \\(|x|\\) | 5$ |\n\nSon.";
  const { container, rerender } = render(<Markdown text="" isStreaming />);

  let seen = 0;
  for (let end = 1; end <= text.length; end++) {
    rerender(<Markdown text={text.slice(0, end)} isStreaming />);
    const step = `${end}: ${text.slice(0, end)}`;
    expect(container.querySelector(".katex-error"), step).toBeNull();
    const visible = container.cloneNode(true) as Element;
    visible.querySelectorAll(".katex, code").forEach((item) => item.replaceWith(""));
    expect(visible.textContent, step).not.toMatch(/frac|aligned|%|\$\$/);
    // Çizilen formül sonraki adımlarda kaybolmaz, kod da bir an bile formül olmaz.
    const count = formulas(container).length;
    expect(formulas(container), step).not.toContain("k");
    expect(count, step).toBeGreaterThanOrEqual(seen);
    seen = count;
  }
  expect(seen).toBe(4);
});
