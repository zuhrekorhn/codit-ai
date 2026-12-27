// Aylık planların ya da ek paketlerin tablosu.
import { creditText } from "@/lib/credit-text";
import {
  creditCostOf,
  marginOf,
  marginText,
  type Menu,
  type Offer,
  type OfferKind,
  priceCostOf,
} from "@/lib/offers";
import { usdText } from "@/lib/price-text";

import { Card } from "./card";
import { EditOffer } from "./edit-offer";
import { SimpleRow, SimpleTable } from "./simple-table";
import { Badge } from "./status-badge";

const TEXTS = {
  plan: { title: "Aylık planlar", note: "Kredi her ay yeniden verilecek.", empty: "Plan yok." },
  credit_pack: {
    title: "Ek kredi paketleri",
    note: "Kredi bir kez verilecek. Süreli olup olmayacağı belli değil.",
    empty: "Ek paket yok.",
  },
};

export function OfferTable({ kind, menu }: { kind: OfferKind; menu: Menu }) {
  const { title, note, empty } = TEXTS[kind];
  const { items, credits_per_usd: rate } = menu;
  return (
    <Card title={title} note={note} action={<EditOffer kind={kind} rate={rate} />}>
      {items.length === 0 ? (
        <p>{empty}</p>
      ) : (
        <SimpleTable
          label={title}
          heads={["Ad", "Fiyat", "Kredi", "En fazla model maliyeti", "Bize kalan", "İşlem"]}
        >
          {items.map((offer) => (
            <SimpleRow
              key={offer.id}
              name={<OfferName offer={offer} />}
              cells={[
                usdText(priceCostOf(offer.price_usd_cents)),
                creditText(offer.millicredits, rate),
                usdText(creditCostOf(offer.millicredits)),
                <Margin key="margin" offer={offer} />,
                <EditOffer key="edit" kind={kind} rate={rate} offer={offer} />,
              ]}
            />
          ))}
        </SimpleTable>
      )}
    </Card>
  );
}

function OfferName({ offer }: { offer: Offer }) {
  return (
    <div className="flex flex-col items-start gap-1.5">
      <span className="font-medium">{offer.name}</span>
      {offer.features?.includes("image") && (
        <span className="text-muted-foreground">Görsel dahil</span>
      )}
      <Badge tone={offer.is_active ? "success" : "muted"}>
        {offer.is_active ? "Satışa açık" : "Satışa kapalı"}
      </Badge>
    </div>
  );
}

function Margin({ offer }: { offer: Offer }) {
  const margin = marginOf(offer.price_usd_cents, offer.millicredits);
  if (margin >= 0) return marginText(margin);
  return <span className="text-destructive">{marginText(margin)} (zarar)</span>;
}
