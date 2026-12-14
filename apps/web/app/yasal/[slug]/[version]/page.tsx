// Sözleşme ve aydınlatma metinleri. Giriş yapmadan da okunur, derlenirken hazırlanır.
import { notFound } from "next/navigation";

import { Markdown } from "@/components/markdown";
import { legalText, publishedTexts } from "@/lib/legal";

// Yayımlanmamış bir metnin adresi "bulunamadı" sayfasını açar.
export const dynamicParams = false;

export function generateStaticParams() {
  return publishedTexts().map(({ slug, version }) => ({ slug, version }));
}

export default async function Page({ params }: PageProps<"/yasal/[slug]/[version]">) {
  const { slug, version } = await params;
  const text = legalText(slug, version);
  if (!text) notFound();
  return (
    <main className="mx-auto flex max-w-2xl flex-col gap-4 p-6 py-10">
      <h1 className="text-3xl font-semibold tracking-tight">{text.title}</h1>
      <p className="text-sm text-muted-foreground">Sürüm: {version}</p>
      <Markdown text={text.body} isStreaming={false} />
    </main>
  );
}
