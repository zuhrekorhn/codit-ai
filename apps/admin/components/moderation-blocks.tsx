// Denetimin engellediği isteklerin tablosu, en yenisi üstte. Dar ekranda yana kayar.
import type { ModerationBlock } from "@codit/api-client";

import { CHANNEL_TEXT, LEVEL_TEXT, thresholdText, TOPIC_TEXT } from "@/lib/moderation-text";
import { timeText } from "@/lib/time-text";

export function ModerationBlocks({ blocks }: { blocks: ModerationBlock[] }) {
  return (
    // tabIndex: dar ekranda tablo klavyeyle de kaydırılabilir.
    <div
      role="region"
      aria-label="Engellenen istekler"
      tabIndex={0}
      className="overflow-x-auto rounded-xl border bg-card text-card-foreground outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
    >
      <table className="w-full text-left text-sm whitespace-nowrap tabular-nums">
        <thead className="border-b text-muted-foreground">
          <tr className="[&>th]:px-4 [&>th]:py-2.5 [&>th]:font-medium">
            <th scope="col">Zaman</th>
            <th scope="col">Konu</th>
            <th scope="col">Kanal</th>
            <th scope="col">Hassasiyet</th>
            <th scope="col" className="text-right">
              Puan
            </th>
            <th scope="col" className="text-right">
              Eşik
            </th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {blocks.map((block) => (
            <tr key={block.id} className="[&>td]:px-4 [&>td]:py-3">
              <td>
                <time dateTime={block.blocked_at}>{timeText(block.blocked_at)}</time>
              </td>
              <td>{TOPIC_TEXT[block.topic]}</td>
              <td>{CHANNEL_TEXT[block.channel]}</td>
              <td>{LEVEL_TEXT[block.level]}</td>
              <td className="text-right">{thresholdText(block.score)}</td>
              <td className="text-right">{thresholdText(block.threshold)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
