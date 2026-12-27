// Sohbet listesi, yeni sohbet ve hesap. Bilgisayarda solda durur, telefonda üstteki düğmeyle açılır.
import { ChevronsUpDown, LogOut, Menu, ShieldCheck, SquarePen, Trash2, X } from "lucide-react";
import {
  type ComponentProps,
  type MouseEvent,
  useEffect,
  useEffectEvent,
  useId,
  useRef,
  useState,
} from "react";

import { Button } from "@codit/ui/components/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@codit/ui/components/dropdown-menu";
import { Sheet, SheetClose, SheetContent, SheetTrigger } from "@codit/ui/components/sheet";

import type { Conversation } from "@codit/api-client";

import { creditsText } from "@/lib/credits";
import { forgetDrafts } from "@/lib/draft";
import { useCredits } from "@/lib/use-credits";
import type { ConversationList } from "@/lib/use-conversations";
import type { ConversationSearch } from "@/lib/use-conversation-search";

import { type Action, ConversationDialog, ConversationMenu } from "./conversation-actions";
import { SearchBox, SearchEnd, SectionTitle, Snippet } from "./conversation-search";

type Props = {
  name: string;
  list: ConversationList;
  search: ConversationSearch;
  // Açık olan sohbet. null: yeni sohbet.
  activeId: string | null;
  // seq verilirse sohbet o mesajda açılır.
  onOpen: (id: string | null, seq?: number) => void;
  // Başarılıysa null, değilse hata kodu döner.
  onRename: (id: string, title: string) => Promise<string | null>;
  onDelete: (id: string) => Promise<string | null>;
};

export function pathOf(id: string | null, seq?: number) {
  if (!id) return "/";
  return seq ? `/sohbet/${id}?mesaj=${seq}` : `/sohbet/${id}`;
}

export function Sidebar(props: Props) {
  const [isMenuOpen, setIsMenuOpen] = useState(false);

  function openFromMenu(id: string | null, seq?: number) {
    setIsMenuOpen(false);
    props.onOpen(id, seq);
  }

  return (
    <>
      <header className="flex shrink-0 items-center gap-2 bg-sidebar px-3 py-2 text-sidebar-foreground md:hidden">
        <Sheet open={isMenuOpen} onOpenChange={setIsMenuOpen}>
          <SheetTrigger asChild>
            <Button variant="ghost" size="icon" aria-label="Sohbetleri aç">
              <Menu />
            </Button>
          </SheetTrigger>
          <SheetContent
            title="Sohbetler"
            className="bg-sidebar text-sidebar-foreground"
            // Arama kutusunda Esc önce yazılanı siler, menüyü kapatmaz.
            onEscapeKeyDown={(event) => {
              if (props.search.text && event.target instanceof HTMLInputElement) {
                event.preventDefault();
              }
            }}
          >
            <SheetClose asChild>
              <Button
                variant="ghost"
                size="icon"
                className="absolute top-3 right-3"
                aria-label="Kapat"
              >
                <X />
              </Button>
            </SheetClose>
            <Panel {...props} onOpen={openFromMenu} />
          </SheetContent>
        </Sheet>
        <span className="font-semibold">Codit AI</span>
        <Button asChild variant="ghost" size="icon" className="ml-auto">
          <ChatLink id={null} onOpen={props.onOpen} aria-label="Yeni sohbet">
            <SquarePen />
          </ChatLink>
        </Button>
      </header>
      <aside className="hidden w-64 shrink-0 border-r bg-sidebar text-sidebar-foreground md:block">
        <Panel {...props} />
      </aside>
    </>
  );
}

function Panel({ name, list, search, activeId, onOpen, onRename, onDelete }: Props) {
  const [action, setAction] = useState<Action | null>(null);
  const listRef = useRef<HTMLElement>(null);
  const items = { activeId, onOpen, onPick: setAction };

  return (
    <div className="flex h-full flex-col gap-3 py-4">
      <div className="flex items-center gap-2 px-4">
        <span
          aria-hidden
          className="flex size-9 items-center justify-center rounded-lg bg-primary font-semibold text-primary-foreground"
        >
          C
        </span>
        <span className="font-semibold">Codit AI</span>
      </div>
      <div className="flex flex-col gap-2 px-2">
        <Button asChild variant="ghost" className="w-full justify-start px-2 has-[>svg]:px-2">
          <ChatLink id={null} onOpen={onOpen}>
            <SquarePen />
            Yeni sohbet
          </ChatLink>
        </Button>
        {!list.isEmpty && <SearchBox search={search} />}
      </div>
      <nav
        ref={listRef}
        tabIndex={-1}
        aria-label="Sohbetler"
        className="min-h-0 flex-1 [scrollbar-width:thin] overflow-y-auto px-2 outline-none"
      >
        {search.isActive ? (
          <SearchResults search={search} {...items} />
        ) : (
          <>
            <Conversations shown={list.items} {...items} />
            <ListEnd list={list} />
          </>
        )}
      </nav>
      {action && (
        <ConversationDialog
          action={action}
          onRename={onRename}
          onDelete={onDelete}
          listRef={listRef}
          // Kayıt sürerken başka bir pencere açıldıysa o kapanmaz.
          onClose={() => setAction((now) => (now === action ? null : now))}
        />
      )}
      <div className="flex items-center gap-1 px-2">
        <AccountMenu name={name} />
        <form action="/auth/logout" method="post" onSubmit={forgetDrafts}>
          <Button
            type="submit"
            variant="ghost"
            size="icon"
            aria-label="Çıkış yap"
            title="Çıkış yap"
          >
            <LogOut />
          </Button>
        </form>
      </div>
    </div>
  );
}

type ItemsProps = Pick<Props, "activeId" | "onOpen"> & { onPick: (action: Action) => void };

function SearchResults({ search, ...items }: ItemsProps & { search: ConversationSearch }) {
  const { titles, messages } = search;
  const id = useId();
  return (
    <div className="flex flex-col gap-3">
      <section aria-labelledby={`${id}-titles`}>
        <SectionTitle id={`${id}-titles`}>Başlıklarda</SectionTitle>
        <Conversations
          shown={titles.found?.items ?? []}
          isBusy={titles.status === "searching"}
          {...items}
        />
        <SearchEnd state={titles} empty={`Başlığında "${titles.found?.query}" geçen sohbet yok.`} />
      </section>
      <section aria-labelledby={`${id}-messages`}>
        <SectionTitle id={`${id}-messages`}>Mesajlarda</SectionTitle>
        {messages ? (
          <>
            <ul aria-busy={messages.status === "searching"} className={LIST}>
              {messages.found?.items.map((found) => (
                <li key={found.conversation_id}>
                  <ChatLink
                    id={found.conversation_id}
                    seq={found.seq}
                    onOpen={items.onOpen}
                    className={`block p-2 ${ITEM}`}
                  >
                    <span className="block truncate">{found.title}</span>
                    <Snippet parts={found.snippet} />
                  </ChatLink>
                </li>
              ))}
            </ul>
            <SearchEnd
              state={messages}
              empty={`Mesajlarında "${messages.found?.query}" geçen sohbet yok.`}
            />
          </>
        ) : (
          <p className="p-2 text-sm text-muted-foreground">
            Mesajlarında aramak için en az 3 harf yaz.
          </p>
        )}
      </section>
    </div>
  );
}

const LIST = "flex flex-col gap-0.5 aria-busy:opacity-60";
const ITEM =
  "rounded-md text-sm outline-none hover:bg-accent/60 focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset";

type ConversationsProps = ItemsProps & { shown: Conversation[]; isBusy?: boolean };

function Conversations({ shown, isBusy, activeId, onOpen, onPick }: ConversationsProps) {
  return (
    <ul aria-busy={isBusy} className={LIST}>
      {shown.map((conversation) => (
        <li key={conversation.id} className="group relative">
          <ChatLink
            id={conversation.id}
            onOpen={onOpen}
            title={conversation.title}
            aria-current={conversation.id === activeId ? "page" : undefined}
            className={`block truncate py-2 pr-10 pl-2 aria-[current]:bg-accent aria-[current]:text-accent-foreground ${ITEM}`}
          >
            {conversation.title}
          </ChatLink>
          <ConversationMenu conversation={conversation} onPick={onPick} />
        </li>
      ))}
    </ul>
  );
}

function AccountMenu({ name }: { name: string }) {
  const { credits } = useCredits();
  // Süren cevaba ayrılan kredi de sayılır, yoksa sayı cevap boyunca düşüp sonra geri çıkardı.
  const left = credits && creditsText(credits.available + credits.reserved, credits.rate);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          className="h-10 min-w-0 flex-1 justify-start px-2 font-normal has-[>svg]:px-2"
          aria-label={`${left ? `${name}, ${left}` : name}: hesap menüsü`}
          title={name}
        >
          <span
            aria-hidden
            className="flex size-8 shrink-0 items-center justify-center rounded-full bg-accent font-medium text-accent-foreground"
          >
            {name.trim().charAt(0).toLocaleUpperCase("tr")}
          </span>
          <span className="flex min-w-0 flex-1 flex-col text-left leading-tight">
            <span className="truncate">{name}</span>
            {left && <span className="text-xs text-muted-foreground tabular-nums">{left}</span>}
          </span>
          <ChevronsUpDown className="text-muted-foreground" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" side="top">
        <DropdownMenuItem asChild>
          <a href="/hesap/izinler">
            <ShieldCheck />
            İzinlerim
          </a>
        </DropdownMenuItem>
        <DropdownMenuItem asChild className="text-destructive data-[highlighted]:text-destructive">
          <a href="/hesap/sil">
            <Trash2 />
            Hesabımı sil
          </a>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

type ChatLinkProps = { id: string | null; seq?: number; onOpen: Props["onOpen"] };

// Gerçek bir bağlantı, yeni sekmede de açılabilir. Aynı sekmede sayfa baştan yüklenmez.
function ChatLink({ id, seq, onOpen, ...props }: ChatLinkProps & Omit<ComponentProps<"a">, "id">) {
  function onClick(event: MouseEvent) {
    // Ctrl, Shift ya da Cmd ile tıklayan yeni sekme ya da pencere istiyor.
    if (event.ctrlKey || event.shiftKey || event.metaKey || event.altKey) return;
    event.preventDefault();
    onOpen(id, seq);
  }

  return <a href={pathOf(id, seq)} onClick={onClick} {...props} />;
}

function ListEnd({ list }: { list: ConversationList }) {
  if (list.status === "failed") {
    return (
      <div className="flex flex-col items-start gap-2 p-2 text-sm">
        <p role="alert">Sohbetlerin yüklenemedi.</p>
        <Button variant="outline" size="sm" onClick={() => void list.loadMore()}>
          Tekrar dene
        </Button>
      </div>
    );
  }
  if (list.status === "loading") {
    return <p className="animate-pulse p-2 text-sm text-muted-foreground">Yükleniyor</p>;
  }
  if (list.isEmpty) {
    return <p className="p-2 text-sm text-muted-foreground">Henüz sohbetin yok.</p>;
  }
  return list.hasMore && <EndMarker onSeen={() => void list.loadMore()} />;
}

// Listenin sonundaki görünmez çizgi. Ekrana girince devamı yüklenir.
function EndMarker({ onSeen }: { onSeen: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const seen = useEffectEvent(onSeen);

  useEffect(() => {
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) seen();
    });
    if (ref.current) observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);

  return <div ref={ref} aria-hidden className="h-4" />;
}
