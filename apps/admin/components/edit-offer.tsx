"use client";
// Planı ya da ek paketi ekleyen ve düzenleyen düğme ile penceresi.
import { useRef, useState } from "react";

import type { CreditsPerUsd } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import {
  creditCostOf,
  creditInput,
  creditRange,
  marginOf,
  marginText,
  NAME_MAX_LENGTH,
  type Offer,
  type OfferKind,
  priceCents,
  priceCostOf,
  readOffer,
  saveOffer,
  typedMillicredits,
} from "@/lib/offers";
import { usdInput, usdText } from "@/lib/price-text";

import { type FieldErrors, OperationDialog } from "./operation-dialog";
import { TextField } from "./text-field";

const TITLES = {
  plan: { add: "Plan ekle", edit: "Planı düzenle", credits: "Aylık kredi", price: "Aylık fiyat" },
  credit_pack: {
    add: "Ek paket ekle",
    edit: "Ek paketi düzenle",
    credits: "Kredi",
    price: "Fiyat",
  },
};

// offer verilmezse yeni kayıt eklenir.
type Props = { kind: OfferKind; rate: CreditsPerUsd; offer?: Offer };

export function EditOffer({ kind, rate, offer }: Props) {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isOpen, setIsOpen] = useState(false);
  const { add, edit } = TITLES[kind];
  return (
    <>
      <Button
        ref={openerRef}
        variant="outline"
        size={offer ? "sm" : "default"}
        aria-label={offer && `${offer.name}: düzenle`}
        onClick={() => setIsOpen(true)}
      >
        {offer ? "Düzenle" : add}
      </Button>
      {isOpen && (
        <OperationDialog
          title={offer ? edit : add}
          submitText="Kaydet"
          read={(form) => readOffer(form, offer ?? null, rate)}
          send={(content) => saveOffer(kind, offer ?? null, content)}
          onClose={() => setIsOpen(false)}
          returnFocus={() => openerRef.current}
        >
          {(errors) => <Fields kind={kind} rate={rate} offer={offer ?? null} errors={errors} />}
        </OperationDialog>
      )}
    </>
  );
}

type FieldsProps = {
  kind: OfferKind;
  rate: CreditsPerUsd;
  offer: Offer | null;
  errors: FieldErrors;
};

function Fields({ kind, rate, offer, errors }: FieldsProps) {
  const [price, setPrice] = useState(offer ? usdInput(priceCostOf(offer.price_usd_cents)) : "");
  const [credits, setCredits] = useState(offer ? creditInput(offer, rate) : "");
  const titles = TITLES[kind];
  return (
    <>
      <TextField
        name="name"
        label="Ad"
        hint="Üye sitede bu adı görecek."
        maxLength={NAME_MAX_LENGTH}
        defaultValue={offer?.name}
        error={errors.name}
      />
      <TextField
        name="price"
        label={`${titles.price} ($)`}
        hint="Üyenin ödeyeceği tutar, KDV dahil."
        inputMode="decimal"
        value={price}
        onChange={(event) => setPrice(event.target.value)}
        error={errors.price}
      />
      <TextField
        name="credits"
        label={titles.credits}
        hint={`${creditRange(rate)}.`}
        inputMode="numeric"
        value={credits}
        onChange={(event) => setCredits(event.target.value)}
        error={errors.credits}
      />
      <div role="status" className="text-sm empty:hidden">
        <Margin cents={priceCents(price)} millicredits={typedMillicredits(credits, offer, rate)} />
      </div>
      {kind === "plan" && (
        <CheckField
          name="image"
          label="Görsel oluşturma bu plana dahil"
          hint="Henüz uygulanmıyor, satışla birlikte başlayacak. Şu an kredisi olan her üye görsel oluşturabilir."
          defaultChecked={offer?.features?.includes("image") ?? false}
        />
      )}
      <CheckField
        name="is_active"
        label="Satışa açık"
        hint="Ödeme henüz yok. Açsan da üyeler satın alamaz."
        defaultChecked={offer?.is_active ?? false}
      />
    </>
  );
}

function Margin({ cents, millicredits }: { cents: number | string; millicredits: number | null }) {
  if (typeof cents === "string" || millicredits === null) return null;
  const margin = marginOf(cents, millicredits);
  const cost = `Kredinin tamamı harcanırsa modele yaklaşık ${usdText(creditCostOf(millicredits))} öderiz.`;
  if (margin >= 0) {
    return (
      <p className="text-muted-foreground">
        {cost} KDV ve komisyondan sonra bize yaklaşık {marginText(margin)} kalır.
      </p>
    );
  }
  return (
    <p className="text-warning">
      {cost} KDV ve komisyondan sonra kalan para buna yetmez, yaklaşık {usdText(-margin)} zarar
      ederiz.
    </p>
  );
}

type CheckProps = { name: string; label: string; hint: string; defaultChecked: boolean };

function CheckField({ name, label, hint, defaultChecked }: CheckProps) {
  return (
    <div className="flex flex-col gap-1.5 text-sm">
      <label className="flex items-center gap-2 font-medium">
        <input
          type="checkbox"
          name={name}
          defaultChecked={defaultChecked}
          aria-describedby={`${name}-aciklama`}
          className="size-4 accent-primary"
        />
        {label}
      </label>
      <p id={`${name}-aciklama`} className="text-muted-foreground">
        {hint}
      </p>
    </div>
  );
}
