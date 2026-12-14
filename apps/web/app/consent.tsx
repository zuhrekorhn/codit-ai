// Onay ekranı. Zorunlu onayı eksik olan kullanıcı sohbet yerine bunu görür (ADR 0013).
// Düz bir HTML formudur. Boş bırakılan zorunlu kutuyu tarayıcı kendisi gösterir.
import type { ConsentType } from "@codit/api-client";
import { Alert } from "@codit/ui/components/alert";
import { Button } from "@codit/ui/components/button";
import { LogoutButton } from "@codit/ui/components/logout-button";

import { isDraft, legalPath } from "@/lib/legal";
import type { AskedConsent } from "@/lib/profile";

// Danışman başka bir cümle isterse burası değişir. Aydınlatma metni için onay istenmez,
// yalnızca okunduğu sorulur.
export const CONSENT_TEXTS: Record<ConsentType, { statement: string; link: string }> = {
  terms: {
    statement: "Kullanıcı sözleşmesini kabul ediyorum.",
    link: "Kullanıcı sözleşmesini oku",
  },
  privacy_notice: {
    statement: "Aydınlatma metnini okudum ve anladım.",
    link: "Aydınlatma metnini oku",
  },
  product_improvement: {
    statement: "Mesajlarımın ürünü geliştirmek için kullanılmasına izin veriyorum.",
    link: "Ürünü geliştirme iznini oku",
  },
  marketing: {
    statement: "Kampanya e-postaları almak istiyorum.",
    link: "Kampanya e-postaları iznini oku",
  },
  cross_border_transfer: {
    statement: "Mesajlarımın yurt dışındaki modellere gönderilmesine izin veriyorum.",
    link: "Yurt dışına aktarım iznini oku",
  },
};

type Props = { asked: AskedConsent[]; saveFailed: boolean };

export function Consent({ asked, saveFailed }: Props) {
  const required = asked.filter((consent) => consent.isRequired);
  const optional = asked.filter((consent) => !consent.isRequired);
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col justify-center gap-6 p-6">
      <h1 className="text-2xl font-semibold tracking-tight">Başlamadan önce</h1>
      <p className="text-muted-foreground">
        Codit AI sorularını yapay zekâ modellerine gönderir. Modellerin sunucuları yurt dışındadır.
        Ayrıntılar aşağıdaki metinlerde.
      </p>
      {asked.some(isDraft) && (
        <p className="rounded-md border border-dashed p-3 text-sm">
          Bu metinler taslaktır. Nihai halleri hazır olunca yeniden soracağız.
        </p>
      )}
      {saveFailed && <Alert>Seçimlerin kaydedilemedi. Yeniden dener misin?</Alert>}
      <form action="/auth/consents" method="post" className="flex flex-col gap-6">
        <Group title="Gerekli" consents={required} />
        {optional.length > 0 && <Group title="İsteğe bağlı" consents={optional} />}
        <Button type="submit" size="lg">
          Devam et
        </Button>
      </form>
      <div className="flex flex-wrap justify-center gap-3">
        <LogoutButton />
        {/* Onay vermek istemeyen kullanıcı da hesabını silebilir. */}
        <Button asChild size="lg" variant="ghost">
          <a href="/hesap/sil">Hesabımı sil</a>
        </Button>
      </div>
    </main>
  );
}

function Group({ title, consents }: { title: string; consents: AskedConsent[] }) {
  return (
    <fieldset className="flex flex-col gap-4">
      <legend className="mb-3 text-sm font-medium text-muted-foreground">{title}</legend>
      {consents.map((consent) => (
        <Item key={consent.type} consent={consent} />
      ))}
    </fieldset>
  );
}

function Item({ consent }: { consent: AskedConsent }) {
  const { statement, link } = CONSENT_TEXTS[consent.type];
  return (
    <div className="flex flex-col gap-1">
      {/* Boş bırakılan kutu formla gitmez. Hangi metinlerin sorulduğu bu yüzden ayrıca gönderilir. */}
      <input type="hidden" name="document" value={`${consent.type}:${consent.version}`} />
      <label className="flex items-start gap-3 py-1">
        <input
          type="checkbox"
          name="granted"
          value={consent.type}
          required={consent.isRequired}
          className="mt-0.5 size-5 shrink-0 accent-primary"
        />
        <span>{statement}</span>
      </label>
      {consent.isUpdated && (
        <p className="pl-8 text-sm text-muted-foreground">Son onayından sonra bu metin değişti.</p>
      )}
      <a
        href={legalPath(consent)}
        target="_blank"
        className="self-start py-1 pl-8 text-sm font-medium text-primary underline underline-offset-4"
      >
        {link}
      </a>
    </div>
  );
}
