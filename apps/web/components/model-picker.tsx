// Yazı kutusundaki model seçici. "Otomatik"te modeli model servisi seçer.
import { ChevronDown } from "lucide-react";

import { Button } from "@codit/ui/components/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@codit/ui/components/dropdown-menu";

import { useImageSupport, useModelName, useModels } from "@/lib/use-models";

// Menüde otomatik seçimin değeri. Modellerin değeri kimlikleridir.
const AUTO = "auto";

type Props = {
  // null: otomatik.
  modelId: string | null;
  onChoose: (modelId: string | null) => void;
  isDisabled: boolean;
};

export function ModelPicker({ modelId, onChoose, isDisabled }: Props) {
  const { selectable, refresh } = useModels();
  const chosenName = useModelName(modelId);
  const label = modelId ? (chosenName ?? "Seçili model") : "Otomatik";
  return (
    // Sayfa açıkken eklenen ya da kapatılan model menü açılınca görünür.
    <DropdownMenu onOpenChange={(isOpen) => void (isOpen && refresh())}>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          className="max-w-64 min-w-0 shrink rounded-xl px-2 font-normal text-muted-foreground"
          aria-label={`Model: ${label}`}
          disabled={isDisabled}
        >
          <span className="truncate">{label}</span>
          <ChevronDown />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        side="top"
        align="end"
        className="max-h-[min(24rem,var(--radix-dropdown-menu-content-available-height))] w-72 max-w-[calc(100vw-2rem)] overflow-y-auto"
      >
        <DropdownMenuRadioGroup
          value={modelId ?? AUTO}
          onValueChange={(value) => onChoose(value === AUTO ? null : value)}
        >
          <DropdownMenuRadioItem value={AUTO}>
            <span className="flex flex-col">
              Otomatik
              <span className="text-xs text-muted-foreground">Soruna uygun modeli biz seçeriz</span>
            </span>
          </DropdownMenuRadioItem>
          {selectable?.map((model) => (
            <DropdownMenuRadioItem key={model.id} value={model.id}>
              {model.display_name}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
        {!selectable && (
          <p className="px-2 py-2 text-sm text-muted-foreground">Modeller şu an yüklenemedi.</p>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

type UnseenProps = { modelId: string | null; onAuto: () => void };

// Mesajda görsel var ama seçili model onu okuyamıyor. Mesaj bu haliyle gönderilmez.
export function UnseenImagesNote({ modelId, onAuto }: UnseenProps) {
  const support = useImageSupport(modelId);
  const name = useModelName(modelId);
  if (support === "ready") return null;
  return (
    <p role="alert" className="mb-2 px-2 text-sm">
      {support === "none" ? (
        "Şu an görsel okuyabilen bir model yok. Göndermek için görselleri kaldır."
      ) : (
        <>
          {name ?? "Seçili model"} görselleri okuyamıyor.{" "}
          <button
            type="button"
            className="font-medium underline underline-offset-4"
            onClick={onAuto}
          >
            Otomatik&apos;e geç
          </button>
        </>
      )}
    </p>
  );
}

// Sohbetin modeli sonradan kapatılmış. Soru gönderilseydi sunucu da kabul etmezdi.
export function ClosedModelNote({ modelId }: { modelId: string | null }) {
  const { selectable } = useModels();
  const name = useModelName(modelId);
  if (!modelId || !selectable || selectable.some(({ id }) => id === modelId)) return null;
  return (
    <p className="mb-2 px-2 text-sm text-muted-foreground">
      {name ?? "Seçili model"} artık kullanılamıyor. Mesaj kutusundan başka bir model seç.
    </p>
  );
}
