// Biten cevabın altındaki düğmeler: sürümler arasında gezme ve yeniden üretme.
import { ChevronLeft, ChevronRight, RotateCcw } from "lucide-react";

import { Button } from "@codit/ui/components/button";

type Props = {
  variant: number;
  variants: number;
  onShow: (variant: number) => void;
  isFailed: boolean;
  // Yalnızca son cevapta vardır.
  onRegenerate?: () => void;
};

export function AnswerActions({ variant, variants, onShow, isFailed, onRegenerate }: Props) {
  return (
    <div className="-ml-2 flex items-center gap-1 text-muted-foreground">
      {variants > 1 && (
        <>
          <Step label="Önceki cevap" isEnd={variant === 1} onClick={() => onShow(variant - 1)}>
            <ChevronLeft />
          </Step>
          <span className="text-sm tabular-nums">{`${variant}/${variants}`}</span>
          <Step
            label="Sonraki cevap"
            isEnd={variant === variants}
            onClick={() => onShow(variant + 1)}
          >
            <ChevronRight />
          </Step>
        </>
      )}
      {onRegenerate && (
        <Button variant="ghost" size="sm" className="font-normal" onClick={onRegenerate}>
          <RotateCcw />
          {isFailed ? "Yeniden dene" : "Yeniden üret"}
        </Button>
      )}
    </div>
  );
}

type StepProps = {
  label: string;
  isEnd: boolean;
  onClick: () => void;
  children: React.ReactNode;
};

// Uçtaki düğme kapatılmaz, yalnızca soluk görünür. Yoksa klavyeyle gezen kullanıcı yerini kaybederdi.
function Step({ label, isEnd, onClick, children }: StepProps) {
  return (
    <Button
      variant="ghost"
      size="icon-sm"
      aria-label={label}
      title={label}
      aria-disabled={isEnd}
      className="aria-disabled:opacity-40"
      onClick={onClick}
    >
      {children}
    </Button>
  );
}
