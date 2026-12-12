// Hatanın yalnızca adını yazar. Hata nesnesinin içinde token ya da kişisel veri olabilir.
export function logError(event: string, error: unknown) {
  const { name, code } = error as { name?: string; code?: string };
  console.error(JSON.stringify({ level: "error", event, error: code ?? name ?? "unknown" }));
}
