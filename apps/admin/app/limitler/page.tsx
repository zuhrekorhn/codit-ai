// Günlük harcama sınırları, bugün ne kadarının dolduğu ve mesaj sınırları.
import { Alert } from "@codit/ui/components/alert";

import { Entrance } from "@/app/entrance";
import { Card } from "@/components/card";
import { CreditRateCard } from "@/components/credit-rate";
import { DailySpending } from "@/components/daily-spending";
import { EditGuestLimit } from "@/components/edit-guest-limit";
import { EditTrialSettings } from "@/components/edit-trial-settings";
import { EditUploadLimit } from "@/components/edit-upload-limit";
import { Field } from "@/components/field";
import { Panel } from "@/components/panel";
import { SignupSettingsCard } from "@/components/signup-settings";
import { WelcomeCreditCard } from "@/components/welcome-credit";
import { loadAdmin } from "@/lib/admin";
import { loadLimits } from "@/lib/limits";
import { loadUser } from "@/lib/user-account";

const NUMBER = new Intl.NumberFormat("tr");
const UNREADABLE = "Şu an okunamıyor. Biraz sonra sayfayı yenile.";
const FIXED = "Üyenin dakikadaki cevap sayısı servisin ayarında durur, panelden değişmez.";

export default async function Page() {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const [{ spending, welcome, trial, signup, chat, upload }, own] = await Promise.all([
    loadLimits(admin.client),
    loadUser(admin.client, admin.userId),
  ]);
  const ownEmail = own.status === "ready" ? own.user.email : null;
  const ownDomain = ownEmail?.split("@").at(-1)?.toLowerCase() ?? null;
  return (
    <Panel
      current="/limitler"
      title="Kota ve limitler"
      description="Bir günde en fazla ne kadar harcanabileceği, kaç mesaj yazılabileceği ve kimin üye olabileceği."
    >
      {spending ? (
        <DailySpending limits={spending} />
      ) : (
        <Alert>Harcama sınırları şu an okunamıyor. Biraz sonra sayfayı yenile.</Alert>
      )}
      {welcome ? (
        <>
          <CreditRateCard rate={welcome.credits_per_usd} />
          <WelcomeCreditCard
            setting={welcome}
            dailyLimit={spending?.free_workspace_limit_cost ?? null}
          />
        </>
      ) : (
        <Alert>
          Kredi oranı ve hoş geldin kredisi şu an okunamıyor. Biraz sonra sayfayı yenile.
        </Alert>
      )}
      {signup ? (
        <SignupSettingsCard settings={signup} ownDomain={ownDomain} />
      ) : (
        <Alert>Üyelik ayarı şu an okunamıyor. Biraz sonra sayfayı yenile.</Alert>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card
          title="Misafir sınırları"
          note="Üye olmadan yazanların günlük hakkı."
          action={<EditTrialSettings />}
        >
          {trial ? (
            <dl className="grid gap-4 sm:grid-cols-2">
              <Field name="Misafir sohbeti">{trial.is_open ? "Açık" : "Kapalı"}</Field>
              <Field name="Bir cihaz">{perDay(trial.messages_per_device)}</Field>
              <Field name="Bir IP adresi">{perDay(trial.messages_per_ip)}</Field>
              <Field name="Bütün misafirler">{perDay(trial.daily_cap)}</Field>
            </dl>
          ) : (
            <p>{UNREADABLE}</p>
          )}
        </Card>
        <Card title="Mesaj sınırları" note={FIXED} action={<EditGuestLimit />}>
          {chat ? (
            <dl className="grid gap-4 sm:grid-cols-2">
              <Field name="Bir üye">Dakikada {NUMBER.format(chat.answers_per_minute)} cevap</Field>
              <Field name="Misafirin bir mesajı">
                En fazla {NUMBER.format(chat.guest_max_characters)} karakter
              </Field>
            </dl>
          ) : (
            <p>{UNREADABLE}</p>
          )}
        </Card>
        <Card
          title="Görsel yükleme"
          note="Mesaja eklenen görseller. Oluşturulan görseller sayılmaz."
          action={<EditUploadLimit />}
        >
          {upload ? (
            <dl>
              <Field name="Bir üyenin yüklemesi">
                Saatte en fazla {NUMBER.format(upload.images_per_hour)} görsel
              </Field>
            </dl>
          ) : (
            <p>{UNREADABLE}</p>
          )}
        </Card>
      </div>
    </Panel>
  );
}

const perDay = (count: number) => `Günde ${NUMBER.format(count)} mesaj`;
