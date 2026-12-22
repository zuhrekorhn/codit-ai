// Sistem promptunun yeni sürümü. Metin yayındaki sürümden ya da ?kaynak= ile seçilen sürümden başlar.
import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { NewPrompt } from "@/components/new-prompt";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { editHref, PROMPTS_HREF } from "@/lib/prompt-text";
import { loadPrompts } from "@/lib/system-prompts";

const TITLE = "Yeni sürüm";

export default async function Page({ searchParams }: PageProps<"/sistem-promptlari/yeni">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const [loaded, { kaynak }] = await Promise.all([loadPrompts(admin.client), searchParams]);
  if (loaded.status !== "ready") {
    const retryHref =
      typeof kaynak === "string" ? editHref(encodeURIComponent(kaynak)) : `${PROMPTS_HREF}/yeni`;
    return (
      <LoadFailed
        current={PROMPTS_HREF}
        status={loaded.status}
        title={TITLE}
        retryHref={retryHref}
      />
    );
  }
  const { prompts, maxTokens, maxSearchTokens } = loaded;
  const edited = prompts.find(({ version }) => version === kaynak);
  const source = edited ?? prompts.find(({ is_live }) => is_live);
  return (
    <Panel
      current={PROMPTS_HREF}
      back={{ href: PROMPTS_HREF, name: "Sistem promptlarına dön" }}
      title={edited ? `${edited.version} sürümünü düzenle` : TITLE}
      description={`${edited ? `Kaydedince yeni bir sürüm oluşur, ${edited.version} değişmez.` : "Kaydedince yeni bir sürüm oluşur, eskiler değişmez."} Yeni sürüm taslaktır, kullanıcılar onu görmez. Kaydettikten sonra sürümün sayfasında dene, soru setinin sonucunu yaz ve yayına al.`}
    >
      <NewPrompt source={source} maxTokens={maxTokens} maxSearchTokens={maxSearchTokens} />
    </Panel>
  );
}
