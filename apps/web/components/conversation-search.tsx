// Kenar çubuğundaki arama kutusu ve sonuçların parçaları.
import type { FoundMessage } from "@codit/api-client";
import { Search, X } from "lucide-react";
import { type ReactNode, useRef } from "react";

import { Button } from "@codit/ui/components/button";

import type { ConversationSearch, SearchState } from "@/lib/use-conversation-search";

// Sözleşmedeki sınır.
const MAX_QUERY = 100;

export function SearchBox({ search }: { search: ConversationSearch }) {
  const inputRef = useRef<HTMLInputElement>(null);

  function clear() {
    search.clear();
    inputRef.current?.focus();
  }

  return (
    <form role="search" className="relative" onSubmit={(event) => event.preventDefault()}>
      <Search
        aria-hidden
        className="pointer-events-none absolute top-1/2 left-2 size-4 -translate-y-1/2 text-muted-foreground"
      />
      <input
        ref={inputRef}
        type="search"
        aria-label="Sohbetlerde ara"
        placeholder="Sohbetlerde ara"
        autoComplete="off"
        enterKeyHint="search"
        maxLength={MAX_QUERY}
        value={search.text}
        onChange={(event) => search.change(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Escape") clear();
        }}
        // Telefonda yazı 16 pikselden küçük olsaydı iPhone sayfayı büyütürdü.
        className="h-9 w-full rounded-md border border-input bg-background pr-9 pl-8 text-base outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 md:text-sm [&::-webkit-search-cancel-button]:hidden"
      />
      {search.text && (
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          aria-label="Aramayı temizle"
          className="absolute top-1/2 right-0.5 -translate-y-1/2"
          onClick={clear}
        >
          <X />
        </Button>
      )}
    </form>
  );
}

// Bir bölümün altındaki yazı.
export function SearchEnd({ state, empty }: { state: SearchState<Found>; empty: string }) {
  const { status, found, refresh } = state;
  if (status === "failed") {
    return (
      <div className="flex flex-col items-start gap-2 p-2 text-sm">
        <p role="alert">Arama yapılamadı. Biraz sonra yeniden dene.</p>
        <Button variant="outline" size="sm" onClick={refresh}>
          Tekrar dene
        </Button>
      </div>
    );
  }
  const count = found?.items.length ?? 0;
  return (
    <>
      <p role="status" className="p-2 text-sm break-words text-muted-foreground">
        {status === "searching" ? "Aranıyor" : count > 0 ? `${count} sohbet bulundu.` : empty}
      </p>
      {found?.hasMore && status === "idle" && (
        <p className="px-2 pb-2 text-sm text-muted-foreground">
          Başka eşleşen sohbetler de olabilir. Daha uzun bir şey yazarak ara.
        </p>
      )}
      {found?.isPartial && status === "idle" && (
        <p className="px-2 pb-2 text-sm text-muted-foreground">
          Yalnızca son mesajlarında arandı. Daha eskilere bakılamadı.
        </p>
      )}
    </>
  );
}

type Found = { items: unknown[]; hasMore: boolean; isPartial?: boolean };

export function SectionTitle({ id, children }: { id: string; children: ReactNode }) {
  return (
    <h2 id={id} className="px-2 pt-1 pb-1 text-xs font-medium text-muted-foreground">
      {children}
    </h2>
  );
}

// Mesajın aranan yeri. Uzun metin üç satırda kesilir.
export function Snippet({ parts }: { parts: FoundMessage["snippet"] }) {
  return (
    <span className="mt-0.5 line-clamp-3 text-xs wrap-anywhere text-muted-foreground">
      {parts.map((part, index) =>
        part.is_match ? (
          <mark key={index} className="bg-transparent font-semibold text-foreground">
            {part.text}
          </mark>
        ) : (
          part.text
        ),
      )}
    </span>
  );
}
