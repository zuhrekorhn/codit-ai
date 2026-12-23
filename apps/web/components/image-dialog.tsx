// Görselin büyük hali. Üretilen ve mesaja eklenen görseller bunu birlikte kullanır.
import { Download } from "lucide-react";

import { Button } from "@codit/ui/components/button";
import { Dialog, DialogContent } from "@codit/ui/components/dialog";

type Props = {
  url: string;
  // Ekran okuyucu görseli bununla anlatır.
  alt: string;
  isOpen: boolean;
  onOpenChange: (isOpen: boolean) => void;
};

export function ImageDialog({ url, alt, isOpen, onOpenChange }: Props) {
  return (
    <Dialog open={isOpen} onOpenChange={onOpenChange}>
      <DialogContent title="Görsel" description={alt} className="max-w-3xl">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={url} alt={alt} className="max-h-[75vh] w-full rounded-md object-contain" />
        <div className="flex justify-end">
          <DownloadLink url={url} />
        </div>
      </DialogContent>
    </Dialog>
  );
}

// Gerçek bir bağlantı: dosya ucu ?download=true ile indirme başlığı gönderir.
export function DownloadLink({ url }: { url: string }) {
  return (
    <Button asChild variant="secondary" size="sm">
      <a href={`${url}?download=true`} download>
        <Download />
        İndir
      </a>
    </Button>
  );
}
