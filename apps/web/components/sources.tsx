// İnternette aranan cevabın altındaki kaynak listesi.
import type { WebSource } from "@codit/api-client";
import { Globe } from "lucide-react";
import { useState } from "react";

import { Button } from "@codit/ui/components/button";

import { siteOf } from "@codit/markdown/citations";

const FIRST = 4;

export function Sources({ sources }: { sources: WebSource[] }) {
  const [isOpen, setIsOpen] = useState(false);
  // Adresi model süzüyor, burada bir kez daha bakılır.
  const shown = sources.flatMap((source) => {
    const site = siteOf(source.url);
    return site ? [{ ...source, site }] : [];
  });
  if (shown.length === 0) {
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Globe aria-hidden className="size-4" />
        İnternette arandı, kaynak verilmedi.
      </p>
    );
  }
  const hidden = isOpen ? 0 : Math.max(shown.length - FIRST, 0);
  return (
    <section aria-label="Kaynaklar" className="flex flex-col items-start gap-2 text-sm">
      <h2 className="flex items-center gap-2 font-medium text-muted-foreground">
        <Globe aria-hidden className="size-4" />
        Kaynaklar
      </h2>
      <ul className="grid w-full gap-2 sm:grid-cols-2">
        {shown.slice(0, shown.length - hidden).map(({ url, title, site }) => (
          <li key={url} className="min-w-0">
            <a
              href={url}
              target="_blank"
              rel="noopener noreferrer"
              className="flex flex-col rounded-lg border px-3 py-2 leading-5 hover:bg-accent hover:text-accent-foreground"
            >
              <span className="truncate font-medium">{title.trim() || site}</span>
              <span className="truncate text-xs text-muted-foreground">{site}</span>
            </a>
          </li>
        ))}
      </ul>
      {hidden > 0 && (
        <Button variant="ghost" size="sm" className="-ml-2" onClick={() => setIsOpen(true)}>
          {`${hidden} kaynak daha`}
        </Button>
      )}
    </section>
  );
}
