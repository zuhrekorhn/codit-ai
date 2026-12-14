import { Button } from "@codit/ui/components/button";

import type { Visitor } from "@/lib/profile";

// Giriş yapmamış ya da bilgileri henüz alınamamış ziyaretçi. Onayı eksik olan consent.tsx'i görür.
type Outsider = Exclude<Visitor, { status: "ready" | "consent" }>;

type Props = {
  visitor: Outsider;
  loginFailed: boolean;
  // Kullanıcı hesabını az önce sildi.
  accountDeleted?: boolean;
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

function Actions({ visitor, loginFailed, accountDeleted, retryHref = "/" }: Props) {
  switch (visitor.status) {
    case "anonymous":
      return (
        <>
          {accountDeleted && <p role="status">Hesabın silindi ve oturumun kapandı.</p>}
          {loginFailed && <Alert>Giriş tamamlanamadı. Tekrar dener misin?</Alert>}
          <LinkButton href="/auth/login">Giriş yap</LinkButton>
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

export function Alert({ children }: { children: string }) {
  return (
    <p role="alert" className="text-destructive">
      {children}
    </p>
  );
}

// Next'in Link'i değil: Link adresi önceden yükler, o da boşuna giriş başlatırdı.
function LinkButton({ href, children }: { href: string; children: string }) {
  return (
    <Button asChild size="lg">
      <a href={href}>{children}</a>
    </Button>
  );
}

export function LogoutButton() {
  return (
    <form action="/auth/logout" method="post">
      <Button type="submit" size="lg" variant="outline">
        Çıkış yap
      </Button>
    </form>
  );
}
