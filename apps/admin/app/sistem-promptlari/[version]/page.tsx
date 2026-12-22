// Sistem promptunun tek bir sürümü: metni, yayındakiyle farkı, soru setinin sonucu ve yayına alma.
import { notFound } from "next/navigation";

import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { PromptScreen } from "@/components/prompt-screen";
import { loadAdmin } from "@/lib/admin";
import { loadModels } from "@/lib/models";
import { PROMPTS_HREF } from "@/lib/prompt-text";
import { loadPrompts } from "@/lib/system-prompts";

export default async function Page({ params }: PageProps<"/sistem-promptlari/[version]">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const [{ version }, loaded, loadedModels] = await Promise.all([
    params,
    loadPrompts(admin.client),
    loadModels(admin.client),
  ]);
  if (loaded.status !== "ready") {
    const retryHref = `${PROMPTS_HREF}/${version}`;
    return (
      <LoadFailed
        current={PROMPTS_HREF}
        status={loaded.status}
        title="Sistem promptu"
        retryHref={retryHref}
      />
    );
  }
  const { prompts, maxTokens, maxSearchTokens } = loaded;
  const prompt = prompts.find((each) => each.version === version);
  if (!prompt) notFound();
  const live = prompts.find(({ is_live }) => is_live);
  // Modeller okunamazsa sayfa yine açılır, yalnızca deneme kartı nedenini yazar.
  const models =
    loadedModels.status === "ready"
      ? loadedModels.models.filter(({ kind, status }) => kind === "text" && status !== "inactive")
      : null;
  return (
    <PromptScreen
      prompt={prompt}
      live={live}
      maxTokens={maxTokens}
      maxSearchTokens={maxSearchTokens}
      models={models}
    />
  );
}
