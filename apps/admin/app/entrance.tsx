// Panelin içine giremeyen ziyaretçinin gördüğü ekran. Giriş yapmamış kişi bu ekranı görmez,
// doğrudan parola sayfasına gider.
import { Alert } from "@codit/ui/components/alert";
import { LinkButton } from "@codit/ui/components/link-button";
import { LogoutButton } from "@codit/ui/components/logout-button";
import { redirect } from "next/navigation";

import type { Access } from "@/lib/access";

type Props = { access: Exclude<Access, "ready">; loginFailed?: boolean; isRejected?: boolean };

export function Entrance(props: Props) {
  // Giriş tamamlanamadıysa yeniden yollamam. Hata sürerse tarayıcı iki sayfa arasında dönüp dururdu.
  if (props.access === "anonymous" && !props.loginFailed && !props.isRejected)
    redirect("/auth/login");
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-6 p-6 text-center">
      <h1 className="text-4xl font-semibold tracking-tight">Yönetim paneli</h1>
      <Content {...props} />
    </main>
  );
}

function Content({ access, isRejected }: Props) {
  switch (access) {
    case "anonymous":
      return (
        <>
          <Alert>
            {isRejected
              ? "Bu hesabın yönetim paneline yetkisi yok."
              : "Giriş tamamlanamadı. Tekrar dener misin?"}
          </Alert>
          <LinkButton href="/auth/login">Giriş yap</LinkButton>
        </>
      );
    case "forbidden":
      return (
        <>
          <Alert>Bu hesabın yönetim paneline yetkisi yok.</Alert>
          <p className="text-muted-foreground">Buradan çıkış yaparsan siteden de çıkmış olursun.</p>
          <LogoutButton />
        </>
      );
    case "code-missing":
      return (
        <>
          <Alert>Panele girmek için paroladan sonra telefonundaki kodla da onay vermelisin.</Alert>
          <LinkButton href="/auth/login">Yeniden giriş yap</LinkButton>
        </>
      );
    case "preparing":
      return (
        <>
          <Alert>Hesabın henüz hazır değil. Biraz sonra tekrar dener misin?</Alert>
          <LinkButton href="/auth/login">Tekrar dene</LinkButton>
          <LogoutButton />
        </>
      );
  }
}
