// Panelin ilk sayfası. Şimdilik yalnızca başlığı gösterir.
export default function Page() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-6 p-6 text-center">
      <h1 className="text-4xl font-semibold tracking-tight">Yönetim paneli</h1>
      <p className="text-muted-foreground">Codit AI</p>
    </main>
  );
}
