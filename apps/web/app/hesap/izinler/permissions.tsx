// İzinler ekranı. Kullanıcı verdiği kararları görür, isteğe bağlı izinleri tek düğmeyle değiştirir.
// Her düğme kendi düz HTML formudur ve onay ekranıyla aynı adrese, /auth/consents'e gider.
import Link from "next/link";

import type { ConsentType } from "@codit/api-client";
import { Alert } from "@codit/ui/components/alert";
import { Button } from "@codit/ui/components/button";

import { CONSENT_TEXTS } from "@/app/consent";
import { legalPath } from "@/lib/legal";
import type { ConsentRecord } from "@/lib/profile";

// Onay ekranındaki cümle kullanıcının ağzından yazılı ("izin veriyorum"). İzin yokken burada
// yanlış okunurdu, bu yüzden iznin ne işe yaradığı ayrıca yazılır.
const PURPOSES: Partial<Record<ConsentType, string>> = {
  product_improvement: "İzin verirsen mesajlarını ürünü geliştirmek için kullanabiliriz.",
  marketing: "İzin verirsen yeni özellikleri ve kampanyaları e-postayla haber veririz.",
  cross_border_transfer: "İzin verirsen mesajların yurt dışındaki modellere gönderilir.",
};

type Props = {
  records: ConsentRecord[];
  // Az önce değiştirilen izin.
  savedType: string | undefined;
  saveFailed: boolean;
};

export function Permissions({ records, savedType, saveFailed }: Props) {
  const optional = records.filter((record) => !record.isRequired);
  const required = records.filter((record) => record.isRequired);
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col gap-8 p-6 py-10">
      <h1 className="text-2xl font-semibold tracking-tight">İzinlerim</h1>
      {saveFailed && (
        <Alert>Değişikliğin kaydedilemedi. Aşağıdaki duruma bakıp yeniden dener misin?</Alert>
      )}
      {optional.length > 0 && (
        <Section
          title="İsteğe bağlı"
          description="Bu izinleri istediğin zaman verip geri alabilirsin. Vermezsen de Codit AI'ı aynı şekilde kullanırsın."
        >
          {optional.map((record) => (
            <Row key={record.type} record={record}>
              {record.type === savedType && (
                <p role="status" className="text-sm">
                  Kaydedildi.
                </p>
              )}
              <ChangeButton record={record} />
            </Row>
          ))}
        </Section>
      )}
      {required.length > 0 && (
        <Section
          title="Gerekli"
          description="Codit AI'ı bunlar olmadan kullanamazsın. Bir onayı geri almak için hesabını silmen gerekir."
        >
          {required.map((record) => (
            <Row key={record.type} record={record} />
          ))}
        </Section>
      )}
      <div className="flex flex-wrap gap-3">
        <Button asChild size="lg" variant="outline">
          <Link href="/">Sohbete dön</Link>
        </Button>
        <Button asChild size="lg" variant="ghost">
          <Link href="/hesap/sil">Hesabımı sil</Link>
        </Button>
      </div>
    </main>
  );
}

type SectionProps = { title: string; description: string; children: React.ReactNode };

function Section({ title, description, children }: SectionProps) {
  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="text-lg font-medium">{title}</h2>
        <p className="text-sm text-muted-foreground">{description}</p>
      </div>
      <ul className="flex flex-col gap-3">{children}</ul>
    </section>
  );
}

function Row({ record, children }: { record: ConsentRecord; children?: React.ReactNode }) {
  const { type, title, isGranted, currentVersion } = record;
  // Onaylanmış metnin kendisi açılır. Onay yoksa kullanıcı şimdi neyi onaylayacağını okur.
  const version = (isGranted && record.version) || currentVersion;
  return (
    // Kayıttan sonra sayfa bu satırda açılır, klavyeyle gezen kullanıcı kaldığı yerden devam eder.
    <li
      id={type}
      aria-labelledby={`${type}-baslik`}
      className="flex scroll-mt-6 flex-col items-start gap-2 rounded-md border p-4"
    >
      <h3 id={`${type}-baslik`} className="font-medium">
        {title}
      </h3>
      {!record.isRequired && <p className="text-sm">{PURPOSES[type]}</p>}
      <p className="text-sm text-muted-foreground">{statusOf(record)}</p>
      {isGranted && version !== currentVersion && (
        <p className="text-sm text-muted-foreground">Metin bu kararından sonra değişti.</p>
      )}
      <a
        href={legalPath({ type, version })}
        target="_blank"
        className="py-1 text-sm font-medium text-primary underline underline-offset-4"
      >
        {CONSENT_TEXTS[type].link}
      </a>
      {children}
    </li>
  );
}

function ChangeButton({ record }: { record: ConsentRecord }) {
  const { type, title, isGranted, currentVersion } = record;
  const label = isGranted ? "İzni geri al" : "İzin ver";
  return (
    <form action="/auth/consents?ekran=izinler" method="post">
      {/* "granted" yoksa karar "hayır" olarak kaydedilir. */}
      <input type="hidden" name="document" value={`${type}:${currentVersion}`} />
      {!isGranted && <input type="hidden" name="granted" value={type} />}
      <Button
        type="submit"
        size="lg"
        variant={isGranted ? "outline" : "default"}
        aria-label={`${label}: ${title}`}
      >
        {label}
      </Button>
    </form>
  );
}

// Sunucunun saati başka bir bölgede olabilir, tarih Türkiye'ye göre yazılır.
const DATE = new Intl.DateTimeFormat("tr", { dateStyle: "long", timeZone: "Europe/Istanbul" });

function statusOf({ type, isRequired, isGranted, decidedAt }: ConsentRecord) {
  if (!decidedAt) return isRequired ? "Henüz onaylamadın." : "İzin yok. Henüz karar vermedin.";
  const date = DATE.format(new Date(decidedAt));
  if (!isGranted) return `İzin yok. Son kararın: ${date}`;
  if (!isRequired) return `İzin verdin: ${date}`;
  // Aydınlatma metni için onay alınmaz, yalnızca okunduğu kaydedilir (ADR 0013).
  return type === "privacy_notice" ? `Okuduğunu belirttin: ${date}` : `Kabul ettin: ${date}`;
}
