// Yazı kutusundaki görsel modu: "+" menüsü, mod çipi, ayar çipi ve yaklaşık kredi.
import type { ImageOptions, MediaEstimate } from "@codit/api-client";
import {
  Image as ImageIcon,
  Plus,
  RectangleHorizontal,
  RectangleVertical,
  Square,
  X,
} from "lucide-react";

import { Button } from "@codit/ui/components/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@codit/ui/components/dropdown-menu";

import {
  type Aspect,
  ASPECT_NAMES,
  ASPECTS,
  estimateText,
  estimateTip,
  optionsText,
  QUALITIES,
  QUALITY_NAMES,
  type Quality,
} from "@/lib/image-options";

const SHAPES = { square: Square, landscape: RectangleHorizontal, portrait: RectangleVertical };

// Misafir de menüyü görür. "Görsel oluştur"a basınca kayıt penceresi açılır (chat.tsx).
export function ToolsMenu({ onImage }: { onImage: () => void }) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="rounded-xl text-muted-foreground"
          aria-label="Araçlar"
          title="Araçlar"
        >
          <Plus />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start">
        <DropdownMenuItem onSelect={onImage}>
          <ImageIcon />
          Görsel oluştur
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

type ChipsProps = {
  options: ImageOptions;
  onChange: (options: ImageOptions) => void;
  onClose: () => void;
};

export function ImageChips({ options, onChange, onClose }: ChipsProps) {
  const Shape = SHAPES[options.aspect];
  return (
    <>
      <Button
        type="button"
        variant="secondary"
        size="sm"
        className="rounded-full"
        aria-label="Görsel modunu kapat"
        onClick={onClose}
      >
        <ImageIcon />
        Görsel
        <X />
      </Button>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="rounded-full font-normal text-muted-foreground"
            aria-label={`Görsel ayarları: ${optionsText(options)}`}
          >
            <Shape />
            {optionsText(options)}
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start">
          <DropdownMenuLabel>Oran</DropdownMenuLabel>
          <DropdownMenuRadioGroup
            value={options.aspect}
            onValueChange={(aspect) => onChange({ ...options, aspect: aspect as Aspect })}
          >
            {ASPECTS.map((aspect) => {
              const Icon = SHAPES[aspect];
              return (
                <DropdownMenuRadioItem key={aspect} value={aspect}>
                  <span className="flex items-center gap-2">
                    <Icon />
                    {ASPECT_NAMES[aspect]}
                  </span>
                </DropdownMenuRadioItem>
              );
            })}
          </DropdownMenuRadioGroup>
          <DropdownMenuLabel>Kalite</DropdownMenuLabel>
          <DropdownMenuRadioGroup
            value={options.quality}
            onValueChange={(quality) => onChange({ ...options, quality: quality as Quality })}
          >
            {QUALITIES.map((quality) => (
              <DropdownMenuRadioItem key={quality} value={quality}>
                {QUALITY_NAMES[quality]}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>
    </>
  );
}

// Tutar alınamadıysa hiçbir şey gösterilmez.
export function ImageEstimate({ estimate }: { estimate: MediaEstimate | null }) {
  if (!estimate) return null;
  const tip = estimateTip(estimate);
  return (
    <span className="px-2 text-sm text-muted-foreground" title={tip}>
      {estimateText(estimate.estimated_millicredits)}
      <span className="sr-only">. {tip}</span>
    </span>
  );
}
