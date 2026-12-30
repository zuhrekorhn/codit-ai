// Mesaj kredi ya da günlük sınır yüzünden gönderilemedi. Nedenini ve ne yapılabileceğini söyler.
import { type ReactNode, useEffect } from "react";

import { Button } from "@codit/ui/components/button";

import { creditsOf } from "@codit/api-client";
import { type Credits, creditsText } from "@/lib/credits";
import { saveDraft } from "@/lib/draft";
import { useCredits } from "@/lib/use-credits";

type Props = {
  code: string;
  isGuest: boolean;
  // Geri dönen soru. Yeniden üretmede yoktur.
  question?: { key: string; text: string };
  // Model elle seçilmişse vardır.
  onAuto?: () => void;
  // Sohbette önceki mesajlar varsa vardır.
  onNewChat?: () => void;
};

export function SpendingNotice({ code, isGuest, question, onAuto, onNewChat }: Props) {
  const { credits, refresh } = useCredits();

  // Ekrandaki sayı eski olabilir, neden ona bakılarak yazılır.
  useEffect(() => void refresh(), [refresh]);

  const { title, text, canSaveCredit } = explain(code, credits, isGuest, onNewChat !== undefined);
  const save = () => question && saveDraft(question.key, question.text, { forLogin: true });
  return (
    <div role="alert" className="mb-2 flex flex-col gap-2 rounded-2xl border bg-card p-4 text-sm">
      <p className="font-medium">{title}</p>
      <p className="text-muted-foreground">
        {text}
        {canSaveCredit && onAuto && " Otomatik seçim çoğu mesajda daha az kredi harcar."}
        {canSaveCredit && onNewChat && " Yeni sohbette eski mesajlar modele yeniden gönderilmez."}
        {question && " Yazdığın mesaj kutuda duruyor."}
      </p>
      {canSaveCredit && (onAuto || onNewChat) && (
        <Actions>
          {onAuto && (
            <Button variant="outline" size="sm" onClick={onAuto}>
              Otomatik&apos;e geç
            </Button>
          )}
          {onNewChat && (
            <Button variant="outline" size="sm" onClick={onNewChat}>
              Yeni sohbette yaz
            </Button>
          )}
        </Actions>
      )}
      {isGuest && code === "free_daily_limit_reached" && question && (
        <Actions>
          <Button asChild variant="outline" size="sm">
            <a href={`/auth/login?taslak=${question.key}`} onClick={save}>
              Hesabım var, giriş yap
            </a>
          </Button>
        </Actions>
      )}
    </div>
  );
}

function Actions({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap gap-2">{children}</div>;
}

type Explanation = { title: string; text: string; canSaveCredit?: boolean };

function explain(
  code: string,
  credits: Credits | null,
  isGuest: boolean,
  hasHistory: boolean,
): Explanation {
  // Dolan sınıra uzun mesaj takılır, üyenin kısa mesajı yine de sığabilir.
  const tomorrow = isGuest
    ? "Yarın yeniden yazabilirsin."
    : "Yarın yeniden yazabilirsin. Kısa bir mesaj bugün de geçebilir.";
  switch (code) {
    case "insufficient_credit":
      return explainCredit(credits);
    case "free_workspace_limit_reached":
      return {
        title: "Bugünkü ücretsiz kullanımın doldu.",
        text: "Yarın yeniden yazabilirsin.",
      };
    case "free_message_too_expensive":
      // Sohbetin eski mesajları da modele gider. Yer kaplayan onlarsa kısaltmak işe yaramaz.
      if (hasHistory) {
        return {
          title: "Bu sohbet ücretsiz kullanım için fazla uzun.",
          text: "Yeni sohbette yaz ya da mesajını kısalt.",
          canSaveCredit: true,
        };
      }
      return {
        title: "Bu mesaj ücretsiz kullanım için fazla uzun.",
        text: "Mesajını kısaltıp yeniden dene.",
        canSaveCredit: true,
      };
    case "free_daily_limit_reached":
      return {
        title: "Bugünkü ücretsiz kullanım doldu.",
        text: `Sitenin herkese açık günlük sınırına ulaşıldı. ${tomorrow}`,
        canSaveCredit: !isGuest,
      };
    case "too_many_open_answers":
      return {
        title: "Aynı anda çok fazla cevap hazırlanıyor.",
        text: "Süren cevaplardan biri bitince yeniden dene. Birini durdurursan da yer açılır.",
      };
    case "workspace_share_reached":
      return {
        title: "Bugünkü kullanım payın doldu.",
        text: tomorrow,
        canSaveCredit: true,
      };
    case "answer_over_workspace_share":
      return hasHistory
        ? {
            title: "Bu sohbet günlük payın için fazla uzun.",
            text: "Yeni sohbette yaz ya da mesajını kısalt.",
            canSaveCredit: true,
          }
        : {
            title: "Bu istek günlük payın için fazla büyük.",
            text: "Mesajını kısaltıp yeniden dene.",
            canSaveCredit: true,
          };
    case "spending_capacity_busy":
      return {
        title: "Şu an yoğunluk var.",
        text: "Süren cevaplar bitince yer açılır. Birkaç dakika sonra yeniden dene.",
      };
    default:
      return {
        title: "Bugün yeni mesaj alamıyoruz.",
        text: `Sitenin günlük kullanım sınırına ulaşıldı. ${tomorrow}`,
        canSaveCredit: !isGuest,
      };
  }
}

function explainCredit(credits: Credits | null): Explanation {
  if (credits && credits.reserved > 0) {
    return {
      title: "Kredinin bir bölümü başka bir cevap için ayrıldı.",
      text: "O cevap bitince kullanılmayan kredi geri döner. Sonra yeniden dene.",
    };
  }
  if (credits && creditsOf(credits.available, credits.rate) < 1) {
    return {
      // Kredisi biten de, kredi verilmeden üye olan da bunu görür.
      title: "Kullanılabilir kredin yok.",
      text: "Yeni mesaj yazmak için krediye ihtiyacın var. Sohbetlerini okumaya devam edebilirsin.",
    };
  }
  const left = credits ? ` Kalan: ${creditsText(credits.available, credits.rate)}.` : "";
  return {
    title: "Kredin bu mesaja yetmiyor.",
    text: `Uzun mesajlar, uzun sohbetler ve eklenen görseller daha çok kredi harcar.${left}`,
    canSaveCredit: true,
  };
}
