// Biten cevabın altındaki satır: sürümler arasında gezme, beğenme, yeniden üretme ve modelin adı.
import type { Rating } from "@codit/api-client";
import { ChevronLeft, ChevronRight, RotateCcw, ThumbsDown, ThumbsUp } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@codit/ui/components/button";

type Props = {
  variant: number;
  variants: number;
  onShow: (variant: number) => void;
  isFailed: boolean;
  // Görselde düğme "Yeniden oluştur" der.
  isImage: boolean;
  rating: Rating;
  // Yalnızca metni olan cevapta vardır.
  onRate?: (rating: Rating) => void;
  // Yalnızca son cevapta vardır.
  onRegenerate?: () => void;
  // Cevabı yazan model. Adı bilinmiyorsa yazılmaz.
  modelName?: string;
  // Düğmelerden sonra gelen menü.
  children?: ReactNode;
};

export function AnswerActions(props: Props) {
  const { variant, variants, onShow, isFailed, isImage, rating, onRate, onRegenerate, modelName } =
    props;
  return (
    <div className="-ml-2 flex flex-wrap items-center gap-1 text-muted-foreground">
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
      {onRate && (
        <>
          <Rate label="Beğendim" value="like" rating={rating} onRate={onRate}>
            <ThumbsUp />
          </Rate>
          <Rate label="Beğenmedim" value="dislike" rating={rating} onRate={onRate}>
            <ThumbsDown />
          </Rate>
        </>
      )}
      {onRegenerate && (
        <Button variant="ghost" size="sm" className="font-normal" onClick={onRegenerate}>
          <RotateCcw />
          {isFailed ? "Yeniden dene" : isImage ? "Yeniden oluştur" : "Yeniden üret"}
        </Button>
      )}
      {props.children}
      {modelName && (
        <span className="px-2 text-xs">
          <span className="sr-only">Cevaplayan model: </span>
          {modelName}
        </span>
      )}
    </div>
  );
}

type RateProps = {
  label: string;
  value: "like" | "dislike";
  rating: Rating;
  onRate: (rating: Rating) => void;
  children: ReactNode;
};

// İşaretli düğmeye yeniden basmak seçimi geri alır.
function Rate({ label, value, rating, onRate, children }: RateProps) {
  const isChosen = rating === value;
  return (
    <Button
      variant="ghost"
      size="icon-sm"
      aria-label={label}
      title={label}
      aria-pressed={isChosen}
      className="aria-pressed:text-foreground aria-pressed:[&_svg]:fill-current"
      onClick={() => onRate(isChosen ? null : value)}
    >
      {children}
    </Button>
  );
}

type StepProps = {
  label: string;
  isEnd: boolean;
  onClick: () => void;
  children: ReactNode;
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
