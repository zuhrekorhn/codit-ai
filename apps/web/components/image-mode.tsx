// Yazı kutusundaki görsel modu: "+" menüsü, mod çipi, ayar çipi ve yaklaşık kredi.
import type { ImageOptions, MediaEstimate } from "@codit/api-client";
import {
  Globe,
  Image as ImageIcon,
  ImagePlus,
  Plus,
  RectangleHorizontal,
  RectangleVertical,
  Square,
  X,
} from "lucide-react";

import { Button } from "@codit/ui/components/button";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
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
import { useCredits } from "@/lib/use-credits";

const SHAPES = {
  square: Square,
  landscape: RectangleHorizontal,
  portrait: RectangleVertical,
  wide: RectangleHorizontal,
  tall: RectangleVertical,
};

type SearchOption = {
  isOn: boolean;
  // Seçilen model internette arayamıyor.
  isBlocked: boolean;
  isDisabled: boolean;
  onChange: (isOn: boolean) => void;
};

type ToolsProps = {
  onAttach: () => void;
  onImage: () => void;
  // Görsel eklenmişken yeni görsel çizilemez.
  hasImages: boolean;
  search?: SearchOption;
};

// Misafir de menüyü görür. Görselle ilgili ikisine basınca kayıt penceresi açılır (chat.tsx).
// search misafirde yoktur, onda web araması hep açıktır.
export function ToolsMenu({ onAttach, onImage, hasImages, search }: ToolsProps) {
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
        <DropdownMenuItem onSelect={onAttach}>
          <ImagePlus />
          Fotoğraf ekle
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={onImage} disabled={hasImages}>
          <ImageIcon />
          <span className="flex flex-col">
            Görsel oluştur
            {hasImages && (
              <span className="text-xs text-muted-foreground">
                Önce eklediğin görselleri kaldır
              </span>
            )}
          </span>
        </DropdownMenuItem>
        {search && (
          <DropdownMenuCheckboxItem
            checked={search.isOn && !search.isBlocked}
            disabled={search.isBlocked || search.isDisabled}
            onCheckedChange={search.onChange}
          >
            <span className="flex items-center gap-2">
              <Globe />
              <span className="flex flex-col">
                Web araması
                <span className="text-xs text-muted-foreground">
                  {search.isBlocked
                    ? "Seçtiğin model internette arayamıyor"
                    : "Gerekince internette arar"}
                </span>
              </span>
            </span>
          </DropdownMenuCheckboxItem>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

// Arama kapalıyken yazı kutusunda görünür, yoksa kapalı olduğu unutulurdu. Basınca arama açılır.
export function SearchOffChip({ isDisabled, onOpen }: { isDisabled: boolean; onOpen: () => void }) {
  return (
    <Button
      type="button"
      variant="secondary"
      size="sm"
      className="rounded-full"
      aria-label="Web aramasını aç"
      title="Web aramasını aç"
      disabled={isDisabled}
      onClick={onOpen}
    >
      <Globe />
      Web araması kapalı
      <X />
    </Button>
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

// Tutar ya da kredi oranı alınamadıysa hiçbir şey gösterilmez.
export function ImageEstimate({ estimate }: { estimate: MediaEstimate | null }) {
  const rate = useCredits().credits?.rate;
  if (!estimate || !rate) return null;
  const tip = estimateTip(estimate, rate);
  return (
    <span className="px-2 text-sm text-muted-foreground" title={tip}>
      {estimateText(estimate.estimated_millicredits, rate)}
      <span className="sr-only">. {tip}</span>
    </span>
  );
}
