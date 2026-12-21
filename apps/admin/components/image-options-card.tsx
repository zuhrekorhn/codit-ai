// Görsel modelinin boyut tablosu, model sayfasında. Görselin tutarı bu tablodan hesaplanır.
import Link from "next/link";

import type { AdminModel } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { ASPECT_TEXT, imageCost, QUALITY_TEXT } from "@/lib/image-options";
import { usdText } from "@/lib/price-text";
import { tokenCountText } from "@/lib/token-count";

import { Card } from "./card";
import { Badge } from "./status-badge";

export function ImageOptionsCard({ model }: { model: AdminModel }) {
  const rows = model.image_options;
  return (
    <Card
      title="Boyut tablosu"
      note="Her oran ve kalitede sağlayıcıya giden boyut ve görselin token'ı. Görselin tutarı bu token'dan hesaplanır, açık modelde her satır ölçülmüş olmalı."
      action={
        <Button asChild variant="outline" size="sm">
          <Link href={`/modeller/${model.id}/boyutlar`}>Tabloyu düzenle</Link>
        </Button>
      }
    >
      {rows.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className="border-b text-muted-foreground">
              <tr className="[&>th]:py-2 [&>th]:pr-4 [&>th]:font-medium [&>th]:whitespace-nowrap">
                <th scope="col">Oran</th>
                <th scope="col">Kalite</th>
                <th scope="col">Boyut</th>
                <th scope="col">Görsel token&apos;ı</th>
                <th scope="col">Görselin ücreti</th>
                <th scope="col">Değer</th>
              </tr>
            </thead>
            <tbody className="divide-y tabular-nums">
              {rows.map((row) => {
                const cost = imageCost(row, model.current_price);
                return (
                  <tr
                    key={`${row.aspect}.${row.quality}`}
                    className="[&>td]:py-2 [&>td]:pr-4 [&>td]:whitespace-nowrap"
                  >
                    <td>{ASPECT_TEXT[row.aspect]}</td>
                    <td>{QUALITY_TEXT[row.quality]}</td>
                    <td>
                      {row.width} × {row.height}
                    </td>
                    <td>
                      {row.expected_output_tokens === null
                        ? "Yok"
                        : tokenCountText(row.expected_output_tokens)}
                    </td>
                    <td>{cost === null ? "Yok" : usdText(cost)}</td>
                    <td>
                      {row.measured ? (
                        <Badge tone="success">Ölçüldü</Badge>
                      ) : (
                        <Badge tone="warning">Tahmin</Badge>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="mt-2 text-muted-foreground">
            Görselin ücretine kullanıcının yazdığı tarifin birkaç yüz token&apos;lık ücreti eklenir.
          </p>
        </div>
      ) : (
        <p className="text-muted-foreground">Tablo boş. Doldurmadan model açılamaz.</p>
      )}
    </Card>
  );
}
