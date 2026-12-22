// Sistem promptu sürümlerinin tablosu. En yeni sürüm üstte durur.
// Dar ekranda yalnızca sürüm ve durum sütunları kalır, not sürümün altına iner.
import type { SystemPrompt } from "@codit/api-client";
import { Pencil } from "lucide-react";
import Link from "next/link";

import { Button } from "@codit/ui/components/button";

import { budgetText, editHref, PROMPTS_HREF } from "@/lib/prompt-text";
import { timeText } from "@/lib/time-text";

import { PromptStatus } from "./prompt-status";

type Props = { prompts: SystemPrompt[]; maxTokens: number };

export function PromptList({ prompts, maxTokens }: Props) {
  if (prompts.length === 0) return <p>Henüz sürüm yok.</p>;
  return (
    <div className="overflow-hidden rounded-xl border bg-card text-card-foreground">
      <table className="w-full text-left text-sm">
        <thead className="border-b text-muted-foreground">
          <tr className="[&>th]:px-4 [&>th]:py-2.5 [&>th]:font-medium">
            <th scope="col">Sürüm</th>
            <th scope="col" className="hidden sm:table-cell">
              Not
            </th>
            <th scope="col" className="hidden text-right lg:table-cell">
              Uzunluk
            </th>
            <th scope="col" className="hidden lg:table-cell">
              Soru seti
            </th>
            <th scope="col">Durum</th>
            <th scope="col">
              <span className="sr-only">Düzenle</span>
            </th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {prompts.map((prompt) => (
            <PromptRow key={prompt.version} prompt={prompt} maxTokens={maxTokens} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PromptRow({ prompt, maxTokens }: { prompt: SystemPrompt; maxTokens: number }) {
  return (
    <tr className="relative hover:bg-muted/60 [&>td]:px-4 [&>td]:py-3">
      <td>
        {/* Bağlantının alanı bütün satırı kaplar, satırın her yerine tıklanabilir. */}
        <Link
          href={`${PROMPTS_HREF}/${prompt.version}`}
          className="font-medium outline-none after:absolute after:inset-0 focus-visible:after:ring-[3px] focus-visible:after:ring-ring/50 focus-visible:after:ring-inset"
        >
          {prompt.version}
        </Link>
        <p className="text-muted-foreground">{timeText(prompt.created_at)}</p>
        <p className="wrap-anywhere sm:hidden">{prompt.note}</p>
      </td>
      <td className="hidden wrap-anywhere sm:table-cell">{prompt.note}</td>
      <td className="hidden text-right tabular-nums lg:table-cell">
        {budgetText(prompt.tokens, maxTokens)}
      </td>
      <td className="hidden lg:table-cell">
        {prompt.eval_note ? "Sonuç yazıldı" : <span className="text-muted-foreground">Yok</span>}
      </td>
      <td>
        <PromptStatus prompt={prompt} />
      </td>
      <td className="text-right">
        {/* Satırı kaplayan bağlantının üstünde durur. */}
        <Button asChild variant="outline" size="sm" className="relative">
          <Link href={editHref(prompt.version)} aria-label={`Düzenle: ${prompt.version}`}>
            <Pencil aria-hidden />
            <span className="hidden sm:inline">Düzenle</span>
          </Link>
        </Button>
      </td>
    </tr>
  );
}
