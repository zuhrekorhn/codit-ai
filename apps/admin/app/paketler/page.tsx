// Satılacak aylık planlar ve ek kredi paketleri. Ödeme gelene kadar yalnızca menüdür.
import { Alert } from "@codit/ui/components/alert";

import { Entrance } from "@/app/entrance";
import { OfferTable } from "@/components/offer-table";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadMenus, NET_PERCENT, OFFERS_HREF } from "@/lib/offers";

export default async function Page() {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { plans, packs } = await loadMenus(admin.client);
  return (
    <Panel
      current={OFFERS_HREF}
      title="Abonelik paketleri"
      description="Üyelere satılacak planlar ve ek krediler. Ödeme henüz yok, satışa açtığın paketi üyeler şimdilik göremez ve satın alamaz."
    >
      {plans ? (
        <OfferTable kind="plan" menu={plans} />
      ) : (
        <Alert>Planlar şu an okunamıyor. Biraz sonra sayfayı yenile.</Alert>
      )}
      {packs ? (
        <OfferTable kind="credit_pack" menu={packs} />
      ) : (
        <Alert>Ek paketler şu an okunamıyor. Biraz sonra sayfayı yenile.</Alert>
      )}
      <p className="text-sm text-muted-foreground">
        {`Bize kalan tutar tahmindir. Fiyattan %20 KDV ile ödeme komisyonu düşünce %${NET_PERCENT} kaldığı varsayıldı. Komisyon oranı ödeme şirketiyle anlaşınca kesinleşecek. Üye kredisinin bir kısmını harcamazsa daha çok kalır.`}
      </p>
    </Panel>
  );
}
