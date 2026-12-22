// Cevabın içindeki kaynaklar. Model onları "([site.com](adres))" biçiminde yazar, ekranda sitenin
// adını taşıyan küçük bir bağlantıya dönüşürler.
import type { Link, Nodes, Parents, Root } from "mdast";

const WEB_ADDRESS = /^https?:\/\//i;

export function citationPlugin() {
  return (tree: Root) => mark(tree);
}

// Sitenin adı adresin kendisinden okunur. Modelin yazdığı ad başka bir siteyi gösterebilirdi.
export function siteOf(address: string): string | null {
  if (!WEB_ADDRESS.test(address)) return null;
  try {
    return new URL(address).hostname.replace(/^www\./, "");
  } catch {
    return null;
  }
}

function mark(node: Nodes) {
  if (!("children" in node)) return;
  node.children.forEach((child, i) => {
    if (child.type !== "link") return mark(child);
    const site = siteOf(child.url);
    if (!site || !isCitation(child, site)) return;
    child.url = withoutTracking(child.url);
    child.children = [{ type: "text", value: site }];
    child.data = { hProperties: { dataCitation: "" } };
    openParenthesis(node, i);
  });
}

function isCitation(link: Link, site: string) {
  const label = link.children.length === 1 && link.children[0];
  const isNamedAfterSite =
    label && label.type === "text" && label.value.toLowerCase().replace(/^www\./, "") === site;
  return isNamedAfterSite || new URL(link.url).searchParams.get("utm_source") === "openai";
}

// Ekran okuyucuya giden metin. Kaynaklar cevabın altındaki listede okunur, burada adresleri harf
// harf okunurdu.
export function withoutCitations(text: string) {
  return text.replace(/\s*\((?:[,;]?\s*\[[^\]]*\]\(https?:[^)\s]*\))+\)/g, "");
}

// OpenAI adreslere kendi takip bilgisini ekliyor. Kaynak listesindeki adreslerde de yoktur.
function withoutTracking(address: string) {
  const url = new URL(address);
  if (url.searchParams.get("utm_source") !== "openai") return address;
  url.searchParams.delete("utm_source");
  return url.href;
}

// Kaynağı saran parantez kalkar. Aynı parantezde birkaç kaynak olabilir, her biri kendi yanındaki
// işareti siler.
function openParenthesis({ children }: Parents, i: number) {
  const before = children[i - 1];
  const after = children[i + 1];
  if (before?.type === "text") before.value = before.value.replace(/\s*\($/, " ");
  if (after?.type !== "text") return;
  const isList = /^[\s,;]*$/.test(after.value) && children[i + 2]?.type === "link";
  after.value = isList ? " " : after.value.replace(/^\)/, "");
}
