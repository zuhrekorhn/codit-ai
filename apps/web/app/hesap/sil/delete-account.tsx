// Hesap silme ekranı. Ne silineceğini söyler. Düz bir HTML formudur, düğmesi /auth/delete-account'a
// gider. Süreler docs/DATA_RETENTION.md'den gelir, orada değişirse buradaki metin de değişir.
import Link from "next/link";

import { Alert } from "@codit/ui/components/alert";
import { Button } from "@codit/ui/components/button";

export type Notice = "verified" | "login_failed" | "delete_failed" | "last_admin" | null;

type Props = { name: string; notice: Notice };

export function DeleteAccount({ name, notice }: Props) {
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col justify-center gap-6 p-6">
      <h1 className="text-2xl font-semibold tracking-tight">Hesabını sil</h1>
      <p>
        <span className="font-medium wrap-anywhere">{name}</span> adlı hesabı silmek üzeresin.
      </p>
      <ul className="flex list-disc flex-col gap-3 pl-5">
        <li>
          <strong>Bunu geri alamazsın.</strong> Bütün sohbetlerin ve mesajların kalıcı olarak
          silinir.
        </li>
        <li>
          Oturumun bütün cihazlarda kapanır. Aynı e-postayla ancak 25 gün sonra yeniden üye
          olabilirsin ve boş bir hesapla başlarsın.
        </li>
        <li>
          Onay geçmişin 3 yıl saklanır. Kullanım sayıların kimliğin olmadan kalır. İkisinde de
          mesajların yoktur.
        </li>
      </ul>
      <NoticeText notice={notice} />
      <form action="/auth/delete-account" method="post" className="flex flex-wrap gap-3">
        <Button type="submit" size="lg" variant="destructive">
          Hesabımı kalıcı olarak sil
        </Button>
        <Button asChild size="lg" variant="outline">
          <Link href="/">Vazgeç</Link>
        </Button>
      </form>
    </main>
  );
}

function NoticeText({ notice }: { notice: Notice }) {
  switch (notice) {
    case "verified":
      return (
        <p role="status" className="rounded-md border p-3 text-sm">
          Parolan doğrulandı. Hesabın henüz silinmedi, silmek için düğmeye bir kez daha bas.
        </p>
      );
    case "login_failed":
      return <Alert>Parolan doğrulanamadı, hesabın silinmedi. Yeniden dener misin?</Alert>;
    case "delete_failed":
      return <Alert>Hesabın silinemedi. Biraz sonra yeniden dener misin?</Alert>;
    case "last_admin":
      return (
        <Alert>
          Yönetim panelinin tek yöneticisi sensin, bu yüzden hesabın silinmedi. Önce başka birini
          yönetici yapmalısın.
        </Alert>
      );
    case null:
      return (
        <p className="text-sm text-muted-foreground">
          Parolanı son 5 dakikada girmediysen önce yeniden girmeni isteriz.
        </p>
      );
  }
}
