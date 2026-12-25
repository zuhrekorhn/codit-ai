// Görselin büyük hali. Üretilen ve mesaja eklenen görseller bunu birlikte kullanır.
import { Download } from "lucide-react";

import { Button } from "@codit/ui/components/button";
import { Dialog, DialogContent } from "@codit/ui/components/dialog";

type Props = {
  url: string;
  // Ekran okuyucu görseli bununla anlatır.
  alt: string;
  downloadLabel?: string;
  isOpen: boolean;
  onOpenChange: (isOpen: boolean) => void;
};

export function ImageDialog({ url, alt, downloadLabel, isOpen, onOpenChange }: Props) {
  return (
    <Dialog open={isOpen} onOpenChange={onOpenChange}>
      <DialogContent title="Görsel" description={alt} className="max-w-3xl">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={url} alt={alt} className="max-h-[75vh] w-full rounded-md object-contain" />
        <div className="flex justify-end">
          <DownloadLink url={url} label={downloadLabel} />
        </div>
      </DialogContent>
    </Dialog>
  );
}

// Gerçek bir bağlantı: dosya ucu ?download=true ile indirme başlığı gönderir.
export function DownloadLink({ url, label = "İndir" }: { url: string; label?: string }) {
  return (
    <Button asChild variant="secondary" size="sm">
      <a href={`${url}?download=true`} download>
        <Download />
        {label}
      </a>
    </Button>
  );
}
