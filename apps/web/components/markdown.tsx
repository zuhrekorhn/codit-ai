// Modelin markdown ile yazdığı cevabı gösterir. Cevaba güvenilmez: içindeki HTML çalışmaz,
// bağlantılar yalnızca web ve e-posta adresine gider, görseller kendiliğinden yüklenmez.
"use client";
import { type ComponentProps, createContext, memo, useContext } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";

import { blocksOf, withoutPartialEnd } from "@/lib/markdown-text";

import { CodeBlock } from "./code-block";

const SAFE_ADDRESS = /^(?:https?:\/\/|mailto:)/i;

const components: Components = {
  // Sayfanın kendi başlığıyla karışmasın diye cevabın başlıkları alt düzeyden başlar.
  h1: ({ children }) => <h2 className="mt-2 text-xl font-semibold">{children}</h2>,
  h2: ({ children }) => <h3 className="mt-2 text-lg font-semibold">{children}</h3>,
  h3: ({ children }) => <h4 className="mt-1 font-semibold">{children}</h4>,
  h4: ({ children }) => <h5 className="font-semibold">{children}</h5>,
  h5: ({ children }) => <h6 className="font-semibold">{children}</h6>,
  h6: ({ children }) => <h6 className="font-semibold">{children}</h6>,
  ul: ({ children }) => <ul className="list-disc space-y-1 pl-6">{children}</ul>,
  ol: ({ children, start }) => (
    <ol start={start} className="list-decimal space-y-1 pl-6">
      {children}
    </ol>
  ),
  blockquote: ({ children }) => (
    <blockquote className="flex flex-col gap-3 border-l-2 pl-4 text-muted-foreground">
      {children}
    </blockquote>
  ),
  hr: () => <hr className="my-2" />,
  // Geniş tablo sayfayı değil, kendi kutusunu kaydırır. Kelimeleri ortadan bölünmez.
  table: ({ children }) => (
    <div className="overflow-x-auto rounded-lg border" tabIndex={0} role="group" aria-label="Tablo">
      <table className="w-full text-sm wrap-normal">{children}</table>
    </div>
  ),
  th: ({ children, style }) => (
    <th className="bg-muted px-3 py-2 text-left font-medium" style={style}>
      {children}
    </th>
  ),
  td: ({ children, style }) => (
    <td className="border-t px-3 py-2 align-top" style={style}>
      {children}
    </td>
  ),
  pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
  // Kod bloğunun içindekini CodeBlock biçimlendirir, buradaki sınıflar satır içi kod içindir.
  code: ({ children, className }) => (
    <code
      className={
        className ?? "rounded-sm bg-muted px-1.5 py-0.5 font-mono text-[0.9em] in-[pre]:p-0"
      }
    >
      {children}
    </code>
  ),
  a: ({ children, href }) => <Link href={href}>{children}</Link>,
  // Görsel yüklenseydi kullanıcının IP adresi başka bir siteye giderdi.
  img: ({ alt, src }) => (
    <Link href={typeof src === "string" ? src : undefined}>{`Görsel: ${alt || "adsız"}`}</Link>
  ),
};

const InLink = createContext(false);

type Props = { text: string; isStreaming: boolean };

export function Markdown({ text, isStreaming }: Props) {
  return (
    <div className="flex flex-col gap-3 wrap-anywhere">
      {blocksOf(isStreaming ? withoutPartialEnd(text) : text).map((block, i) => (
        <Block key={i} text={block} />
      ))}
    </div>
  );
}

// memo: metni değişmeyen blok yeniden işlenmez.
const Block = memo(function Block({ text }: { text: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      rehypePlugins={[rehypeHighlight]}
      urlTransform={(url) => (SAFE_ADDRESS.test(url) ? url : undefined)}
      components={components}
    >
      {text}
    </ReactMarkdown>
  );
});

function Link({ href, children }: Pick<ComponentProps<"a">, "href" | "children">) {
  // Bağlantının içinde görsel olabilir, iç içe iki bağlantı geçersizdir.
  const isInLink = useContext(InLink);
  if (!href || isInLink) return <span>{children}</span>;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="font-medium text-primary underline underline-offset-4"
    >
      <InLink value>{children}</InLink>
    </a>
  );
}
