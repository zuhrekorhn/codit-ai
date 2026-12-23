// Yazı kutusundaki doluluk halkası. Basınca açılan menüde "Topla" durur.
import type { ConversationContext } from "@codit/api-client";
import { FileText, ListCollapse } from "lucide-react";

import { Button } from "@codit/ui/components/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@codit/ui/components/dropdown-menu";

type Props = {
  context: ConversationContext;
  canGather: boolean;
  onGather: () => void;
  onShowSummary: () => void;
};

export function ContextRing({ context, canGather, onGather, onShowSummary }: Props) {
  const percent = context.fullness_percent;
  const label = `Sohbetin doluluğu: %${percent}`;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="rounded-xl text-muted-foreground"
          aria-label={label}
          title={label}
        >
          <Ring percent={percent} />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
        <div className="flex flex-col gap-1 px-2 pt-2 pb-1 text-sm">
          <p className="font-medium">{label}</p>
          <p className="text-xs text-muted-foreground">
            Sohbet dolunca eski mesajların yerine modele özetleri gider. Mesajların silinmez.
          </p>
        </div>
        <DropdownMenuItem
          className="data-[disabled]:opacity-60"
          disabled={!canGather}
          onSelect={onGather}
        >
          <ListCollapse />
          <span className="flex flex-col">
            Topla
            <span className="text-xs text-muted-foreground">{gatherHint(context)}</span>
          </span>
        </DropdownMenuItem>
        {context.summarized_until_seq && (
          <DropdownMenuItem onSelect={onShowSummary}>
            <FileText />
            Özeti göster
          </DropdownMenuItem>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function gatherHint({ state, can_summarize }: ConversationContext) {
  if (state === "summarizing") return "Düşünceler toplanıyor";
  return can_summarize ? "Eski mesajları şimdi özetler" : "Henüz yeterince eski mesaj yok";
}

function Ring({ percent }: { percent: number }) {
  const circle = { cx: 8, cy: 8, r: 6, fill: "none", stroke: "currentColor", strokeWidth: 2.5 };
  return (
    <svg aria-hidden viewBox="0 0 16 16" className="-rotate-90">
      <circle {...circle} className="opacity-25" />
      <circle {...circle} pathLength={100} strokeDasharray={`${percent} 100`} />
    </svg>
  );
}
