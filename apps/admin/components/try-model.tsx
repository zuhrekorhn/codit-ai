// "Dene" düğmesi ve sonucu. Metin modeline kısa, sabit bir mesaj gider. Görsel modelinden kısa,
// sabit bir tarifle tablonun seçilen satırındaki boyutta tek görsel istenir.
import { ChevronDown } from "lucide-react";
import { useCallback } from "react";

import type { AdminModel } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@codit/ui/components/dropdown-menu";

import { imageCost, type OptionKey, optionText } from "@/lib/image-options";
import { usdText } from "@/lib/price-text";
import { tokenCountText } from "@/lib/token-count";
import { type Tried, type TriedImage, tryModel } from "@/lib/try-model";

import { FailureText } from "./failure";

const SECONDS = new Intl.NumberFormat("tr", { maximumFractionDigits: 1 });

// null: bu sayfada henüz denenmedi.
export type Attempt = Tried | "running" | null;

type ButtonProps = { model: AdminModel; attempt: Attempt; onAttempt: (attempt: Attempt) => void };

const NO_TABLE: Tried = {
  ok: false,
  isRejected: false,
  spending: null,
  text: "Görsel modeli boyut tablosundaki bir satırla denenir. Önce tabloyu doldur.",
  signedOut: false,
};

export function TryButton({ model, attempt, onAttempt }: ButtonProps) {
  const isTrying = attempt === "running";

  async function start(option?: OptionKey) {
    if (isTrying) return;
    onAttempt("running");
    onAttempt(await tryModel(model.id, undefined, option));
  }

  const label = isTrying ? "Deneniyor…" : "Dene";
  const look = { variant: "outline", "aria-disabled": isTrying } as const;
  const className = "min-w-26 aria-disabled:opacity-50";

  if (model.kind === "text") {
    return (
      // disabled yazılsaydı klavyeyle basan kullanıcının odağı kaybolurdu.
      <Button
        {...look}
        title="Modele kısa bir mesaj gider. Gerçek modelde her deneme ücretlidir."
        className={className}
        onClick={() => void start()}
      >
        {label}
      </Button>
    );
  }
  if (model.image_options.length === 0) {
    return (
      <Button {...look} className={className} onClick={() => onAttempt(NO_TABLE)}>
        {label}
      </Button>
    );
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button {...look} className={className}>
          {label}
          <ChevronDown aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {model.image_options.map((row) => {
          const cost = imageCost(row, model.current_price);
          return (
            <DropdownMenuItem
              key={`${row.aspect}.${row.quality}`}
              disabled={isTrying}
              onSelect={() => void start({ aspect: row.aspect, quality: row.quality })}
            >
              {optionText(row)}
              {cost !== null && (
                <span className="ml-auto pl-4 text-muted-foreground tabular-nums">
                  yaklaşık {usdText(cost)}
                </span>
              )}
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

type ResultProps = { attempt: Tried | "running"; model: AdminModel };

export function TryResult({ attempt: tried, model }: ResultProps) {
  if (tried === "running") {
    return model.kind === "text" ? (
      <p>Modele kısa bir mesaj gitti, cevabı bekleniyor. En fazla 20 saniye sürer.</p>
    ) : (
      <p>Modelden kısa bir tarifle tek görsel istendi. En fazla 25 saniye sürer.</p>
    );
  }
  return (
    <>
      {!tried.ok ? (
        <FailureText failure={tried} />
      ) : tried.image ? (
        <Drawn image={tried.image} latencyMs={tried.latencyMs} />
      ) : (
        <Answer {...tried} />
      )}
      {tried.spending && <p className="mt-2 text-muted-foreground">{tried.spending}</p>}
      {tried.ok && tried.image && (
        <Measured image={tried.image} outputTokens={tried.outputTokens} model={model} />
      )}
    </>
  );
}

export function Answer({ answer, latencyMs }: { answer: string; latencyMs: number }) {
  const seconds = SECONDS.format(latencyMs / 1000);
  if (!answer.trim()) return <p>Model {seconds} saniyede bağlandı ama metin yazmadı.</p>;
  return (
    <>
      <p>Model {seconds} saniyede cevap verdi.</p>
      <blockquote className="mt-2 border-l-2 pl-3 whitespace-pre-wrap">{answer}</blockquote>
    </>
  );
}

// Görsel sayfaya Blob adresiyle gelir. Adres görsel sayfadan kalkınca bırakılır, bellekte kalmaz.
function Drawn({ image, latencyMs }: { image: TriedImage; latencyMs: number }) {
  const show = useCallback(
    (node: HTMLImageElement | null) => {
      if (!node) return;
      const url = URL.createObjectURL(image.blob);
      node.src = url;
      return () => URL.revokeObjectURL(url);
    },
    [image.blob],
  );

  const seconds = SECONDS.format(latencyMs / 1000);
  return (
    <>
      <p>
        Model {seconds} saniyede {image.width} × {image.height} bir görsel çizdi (
        {optionText(image.option)}).
      </p>
      {/* Görsel kullanıcının değil sabit tarifin, yalnızca modelin çalıştığını gösterir. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        ref={show}
        width={image.width}
        height={image.height}
        alt="Modelin deneme için çizdiği görsel"
        className="mt-2 h-auto max-h-80 w-auto max-w-full rounded-md border"
      />
    </>
  );
}

// Tablodaki token'la sağlayıcının saydığını karşılaştırır. Admin tabloyu bununla ölçer.
type MeasuredProps = { image: TriedImage; outputTokens: number | null; model: AdminModel };

function Measured({ image, outputTokens, model }: MeasuredProps) {
  if (outputTokens === null) return null;
  const { aspect, quality } = image.option;
  const row = model.image_options.find(
    (option) => option.aspect === aspect && option.quality === quality,
  );
  const expected = row?.expected_output_tokens;
  if (expected == null) return null;
  const counted = tokenCountText(outputTokens);
  return (
    <p className="mt-2 text-muted-foreground">
      {expected === outputTokens
        ? `Görsel ${counted} token tuttu, tablodakiyle aynı.`
        : `Görsel ${counted} token tuttu, tabloda ${tokenCountText(expected)} yazıyor. Doğru değer buysa tabloyu düzelt.`}
    </p>
  );
}
