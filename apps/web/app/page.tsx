import { Button } from "@codit/ui/components/button";

export default function Home() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-6 p-6 text-center">
      <h1 className="text-4xl font-semibold tracking-tight">Codit AI</h1>
      <p className="text-muted-foreground">Bütün yapay zekâ modelleri tek bir yerde.</p>
      {/* Keycloak girişi bağlanana kadar düğme kapalı. */}
      <Button size="lg" disabled>
        Giriş yap
      </Button>
    </main>
  );
}
