import { Alert } from "@codit/ui/components/alert";
import { LinkButton } from "@codit/ui/components/link-button";
import { LogoutButton } from "@codit/ui/components/logout-button";

import { SignupRejected, SignupRule } from "@/components/signup-rule";
import type { Visitor } from "@/lib/profile";

// Giriş yapmamış ya da bilgileri henüz alınamamış ziyaretçi. Onayı eksik olan consent.tsx'i görür.
type Outsider = Exclude<Visitor, { status: "ready" | "consent" }>;

type Props = {
  visitor: Outsider;
  loginFailed: boolean;
  // Kullanıcı hesabını az önce sildi.
  accountDeleted?: boolean;
  // Kayıt formunu bitirdi ama üyelik onun adresine kapalı.
  isRejected?: boolean;
  // "Tekrar dene"nin açacağı adres.
  retryHref?: string;
};

export function Home(props: Props) {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-6 p-6 text-center">
      <h1 className="text-4xl font-semibold tracking-tight">Codit AI</h1>
      <p className="text-muted-foreground">Bütün yapay zekâ modelleri tek bir yerde.</p>
      <Actions {...props} />
    </main>
  );
}

export function AnonymousNotice({
  loginFailed,
  accountDeleted,
  isRejected,
}: Pick<Props, "loginFailed" | "accountDeleted" | "isRejected">) {
  return (
    <>
      {accountDeleted && <p role="status">Hesabın silindi ve oturumun kapandı.</p>}
      {loginFailed && <Alert>Giriş tamamlanamadı. Tekrar dener misin?</Alert>}
      {isRejected && <SignupRejected />}
    </>
  );
}

function Actions({ visitor, retryHref = "/", ...notices }: Props) {
  switch (visitor.status) {
    case "anonymous":
      return (
        <>
          <AnonymousNotice {...notices} />
          <LinkButton href="/auth/login">Giriş yap</LinkButton>
          {!notices.isRejected && <SignupRule />}
        </>
      );
    case "preparing":
      // Keycloak oturumu açık olduğu için parola sormadan geri döner ve profil yeniden denenir.
      return (
        <>
          <Alert>Hesabın henüz hazır değil. Biraz sonra tekrar dener misin?</Alert>
          <LinkButton href="/auth/login">Tekrar dene</LinkButton>
          <LogoutButton />
        </>
      );
    case "unavailable":
      return (
        <>
          <Alert>Şu an bilgilerine ulaşamıyoruz. Biraz sonra tekrar dener misin?</Alert>
          <LinkButton href={retryHref}>Tekrar dene</LinkButton>
          <LogoutButton />
        </>
      );
  }
}
