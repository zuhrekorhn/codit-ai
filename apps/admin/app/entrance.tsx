// Panelin içine giremeyen ziyaretçinin gördüğü ekran.
import { Alert } from "@codit/ui/components/alert";
import { LinkButton } from "@codit/ui/components/link-button";
import { LogoutButton } from "@codit/ui/components/logout-button";

import type { Access } from "@/lib/access";

type Props = { access: Exclude<Access, "ready">; loginFailed?: boolean };

export function Entrance(props: Props) {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-6 p-6 text-center">
      <h1 className="text-4xl font-semibold tracking-tight">Yönetim paneli</h1>
      <Content {...props} />
    </main>
  );
}

function Content({ access, loginFailed }: Props) {
  switch (access) {
    case "anonymous":
      return (
        <>
          {loginFailed && <Alert>Giriş tamamlanamadı. Tekrar dener misin?</Alert>}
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
