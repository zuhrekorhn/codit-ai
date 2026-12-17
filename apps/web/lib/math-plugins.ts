// Formülleri çizen paketler. Büyük oldukları için bu dosya yalnızca formül olan cevapta yüklenir.
import "katex/dist/katex.min.css";

import type { Nodes, Root } from "mdast";
import type { Options as MarkdownOptions } from "react-markdown";
import rehypeKatex, { type Options as KatexOptions } from "rehype-katex";
import remarkMath from "remark-math";

import { decodeMath, parseMath } from "./math-text";

// Formülü de model yazar, ona da güvenilmez.
const katex: KatexOptions = {
  // Bağlantı ve görsel ekleyen komutlar çalışmaz.
  trust: false,
  // Formülün içinden verilen ölçüler en fazla bu kadar olur (em).
  maxSize: 20,
  // Türkçe harfler LaTeX'e uymuyor diye konsola uyarı yazmaz.
  strict: "ignore",
  // Çizilemeyen formülün LaTeX hali kırmızı değil, yazının renginde görünür.
  errorColor: "currentColor",
};

// Tek dolar para birimidir, formül başlatmaz.
export const remarkPlugins: NonNullable<MarkdownOptions["remarkPlugins"]> = [
  [remarkMath, { singleDollarTextMath: false }],
  () => (tree: Root) => restore(tree),
];
export const rehypePlugins: NonNullable<MarkdownOptions["rehypePlugins"]> = [[rehypeKatex, katex]];

// Kodlanmış formülleri açar. rehype-katex nasıl çizeceğini sınıf adından anlar.
function restore(node: Nodes) {
  if (node.type === "inlineMath") {
    const { isDisplay, source } = parseMath(node.value);
    node.data = {
      hName: "code",
      hProperties: { className: [isDisplay ? "math-display" : "math-inline"] },
      hChildren: [{ type: "text", value: source }],
    };
  } else if (node.type === "code" || node.type === "inlineCode") {
    node.value = decodeMath(node.value);
  } else if ("children" in node) {
    node.children.forEach(restore);
  }
}
