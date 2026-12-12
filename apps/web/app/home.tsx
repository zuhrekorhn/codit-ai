import { Button } from "@codit/ui/components/button";

export function Home({ signedIn, loginFailed }: { signedIn: boolean; loginFailed: boolean }) {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-6 p-6 text-center">
      <h1 className="text-4xl font-semibold tracking-tight">Codit AI</h1>
      <p className="text-muted-foreground">Bütün yapay zekâ modelleri tek bir yerde.</p>
      {loginFailed && !signedIn && (
        <p role="alert" className="text-destructive">
          Giriş tamamlanamadı. Tekrar dener misin?
        </p>
      )}
      {signedIn ? <LogoutButton /> : <LoginButton />}
    </main>
  );
}

function LoginButton() {
  return (
    <Button asChild size="lg">
      {/* Next'in Link'i değil: Link adresi önceden yükler, o da boşuna giriş başlatırdı. */}
      <a href="/auth/login">Giriş yap</a>
    </Button>
  );
}

function LogoutButton() {
  return (
    <form action="/auth/logout" method="post">
      <Button type="submit" size="lg" variant="outline">
        Çıkış yap
      </Button>
    </form>
  );
}
