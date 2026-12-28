// Denetimin engellediği istekler. Kişi ve isteğin içeriği saklanmadığı için burada görünmez.
import Link from "next/link";
import { redirect } from "next/navigation";

import { Button } from "@codit/ui/components/button";

import { Entrance } from "@/app/entrance";
import { ListFilter } from "@/components/list-filter";
import { LoadFailed } from "@/components/load-failed";
import { ModerationBlocks } from "@/components/moderation-blocks";
import { NothingFound } from "@/components/nothing-found";
import { Panel } from "@/components/panel";
import { Tabs } from "@/components/tabs";
import { addressOf } from "@/lib/address";
import { loadAdmin } from "@/lib/admin";
import { istanbulDay, rangeParams, readOptionalRange } from "@/lib/date-range";
import { chosenIn } from "@/lib/list-filters";
import { loadModerationBlocks } from "@/lib/moderation-blocks";
import {
  BLOCK_CHANNELS,
  BLOCK_TOPICS,
  BLOCKS_HREF as HREF,
  MODERATION_HREF,
  MODERATION_TABS,
  MODERATION_TITLE,
} from "@/lib/moderation-text";

const PANEL = {
  current: MODERATION_HREF,
  title: MODERATION_TITLE,
  description:
    "Denetimin durdurduğu istekler. Kimin gönderdiği ve ne yazdığı saklanmadığı için burada yok.",
} as const;

export default async function Page({ searchParams }: PageProps<"/denetim/engellenenler">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const query = await searchParams;
  const today = istanbulDay(new Date());
  const chosen = readOptionalRange(query, today);
  const channel = chosenIn(BLOCK_CHANNELS, query.kanal);
  const topic = chosenIn(BLOCK_TOPICS, query.konu);
  const top = (
    <>
      <Tabs name={MODERATION_TITLE} current={HREF} items={MODERATION_TABS} />
      <ListFilter
        href={HREF}
        query={query}
        today={today}
        chosen={chosen}
        choices={[
          {
            name: "kanal",
            label: "Kanal",
            all: "Bütün kanallar",
            value: channel?.key,
            options: BLOCK_CHANNELS,
          },
          {
            name: "konu",
            label: "Konu",
            all: "Bütün konular",
            value: topic?.key,
            options: BLOCK_TOPICS,
          },
        ]}
      />
    </>
  );
  if (chosen && "error" in chosen) return <Panel {...PANEL}>{top}</Panel>;

  const filters: Record<string, string> = {
    ...(chosen && rangeParams(chosen)),
    ...(channel && { kanal: channel.key }),
    ...(topic && { konu: topic.key }),
  };
  const address = (extra: Record<string, string> = {}) => addressOf(HREF, { ...filters, ...extra });
  const cursor = typeof query.imlec === "string" ? query.imlec : undefined;
  const loaded = await loadModerationBlocks(
    admin.client,
    { channel: channel?.value, topic: topic?.value, range: chosen?.range },
    cursor,
  );
  if (loaded.status === "bad-cursor") redirect(address());
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={MODERATION_HREF}
        status={loaded.status}
        title={MODERATION_TITLE}
        retryHref={address()}
      />
    );
  }
  return (
    <Panel {...PANEL}>
      {top}
      {loaded.blocks.length > 0 ? (
        <ModerationBlocks blocks={loaded.blocks} />
      ) : Object.keys(filters).length > 0 ? (
        <NothingFound clearHref={HREF} />
      ) : (
        <p className="text-sm">Engellenen istek kaydı yok.</p>
      )}
      <p className="max-w-3xl text-sm text-muted-foreground">
        Kapalı konular ve denetim servisinin cevap vermediği istekler burada görünmez. Bir istek
        birden çok konuya takıldıysa yalnızca en yüksek puanlısı yazar.
      </p>
      <nav aria-label="Sayfalar" className="flex gap-2 empty:hidden">
        {cursor && (
          <Button asChild variant="outline">
            <Link href={address()}>En yeni istekler</Link>
          </Button>
        )}
        {loaded.nextCursor && (
          <Button asChild variant="outline">
            <Link href={address({ imlec: loaded.nextCursor })}>Daha eski istekler</Link>
          </Button>
        )}
      </nav>
    </Panel>
  );
}
