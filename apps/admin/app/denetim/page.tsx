// İçerik denetiminin ayarları: hangi konu hangi kanalda açık ve hangi eşikle çalışıyor.
import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { ModerationTopics } from "@/components/moderation-topics";
import { Panel } from "@/components/panel";
import { Tabs } from "@/components/tabs";
import { loadAdmin } from "@/lib/admin";
import {
  type Channel,
  CHANNEL_TEXT,
  MODERATION_HREF,
  MODERATION_TABS,
  MODERATION_TITLE as TITLE,
} from "@/lib/moderation-text";
import { loadModerationTopics } from "@/lib/moderation-topics";

const CHANNELS: { channel: Channel; note: string }[] = [
  {
    channel: "text",
    note: "Sohbete yazılan mesajlar ve çizim istekleri. Denetim servisi cevap vermezse istek denetlenmeden modele gider.",
  },
  {
    channel: "image_input",
    note: "Üyenin yüklediği görseller. Denetim servisi cevap vermezse görsel reddedilir.",
  },
];

export default async function Page() {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const loaded = await loadModerationTopics(admin.client);
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={MODERATION_HREF}
        status={loaded.status}
        title={TITLE}
        retryHref={MODERATION_HREF}
      />
    );
  }
  return (
    <Panel
      current={MODERATION_HREF}
      title={TITLE}
      description="Kullanıcının isteği modele gitmeden önce bu konulara bakılır."
    >
      <Tabs name="İçerik denetimi" current={MODERATION_HREF} items={MODERATION_TABS} />
      <div className="max-w-3xl text-sm text-muted-foreground">
        <p>
          Denetim servisi her isteğe konu başına 0 ile 1 arasında bir puan verir. Puan eşiğe
          ulaşırsa istek durdurulur. Eşikler ölçümle belirleniyor, bu sayfadan değişmez.
        </p>
        <p>
          &quot;Yakalanan&quot;, durması gereken örneklerden kaçının durduğudur. Örnek sayısı az
          olduğu için kesin bir oran değildir.
        </p>
      </div>
      {CHANNELS.map(({ channel, note }) => (
        <ModerationTopics
          key={channel}
          title={CHANNEL_TEXT[channel]}
          note={note}
          topics={loaded.topics.filter((topic) => topic.channel === channel)}
        />
      ))}
    </Panel>
  );
}
