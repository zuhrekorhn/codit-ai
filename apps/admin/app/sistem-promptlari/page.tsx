// Sistem promptunun sürümleri. Yeni sürüm eklenir, eskisi silinmez ve değişmez.
import { Plus } from "lucide-react";
import Link from "next/link";

import { Button } from "@codit/ui/components/button";

import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { PromptList } from "@/components/prompt-list";
import { loadAdmin } from "@/lib/admin";
import { PROMPTS_HREF } from "@/lib/prompt-text";
import { loadPrompts } from "@/lib/system-prompts";

const TITLE = "Sistem promptları";

export default async function Page() {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const loaded = await loadPrompts(admin.client);
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={PROMPTS_HREF}
        status={loaded.status}
        title={TITLE}
        retryHref={PROMPTS_HREF}
      />
    );
  }
  return (
    <Panel
      current={PROMPTS_HREF}
      title={TITLE}
      description="Sohbetteki her cevaba bu metin yön verir. Yayındaki sürüm her yeni cevapta kullanılır. Sürüm kaydedildikten sonra değişmez, yenisi eklenir. Geri dönmek için eski sürüm yeniden yayına alınır."
      actions={
        <Button asChild>
          <Link href={`${PROMPTS_HREF}/yeni`}>
            <Plus aria-hidden />
            Yeni sürüm
          </Link>
        </Button>
      }
    >
      <PromptList prompts={loaded.prompts} maxTokens={loaded.limits.text} />
    </Panel>
  );
}
