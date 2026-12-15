// Servisten okunamayan verinin nedeni. Bütün sayfalar aynı üç durumu LoadFailed ile gösterir.

// signed-out ve forbidden: panel kullanıcıyı içeri aldı, ama servis token'ı kabul etmedi.
// Örneğin Keycloak'a ulaşılamadığı için token yenilenememiş olabilir.
export type LoadFailure = "signed-out" | "forbidden" | "unavailable";

// Bu durumlardan biri değilse hata fırlatır, çağıran onu log'a yazar ve unavailable döner.
export function loadFailureOf({ status }: Response): LoadFailure {
  if (status === 401) return "signed-out";
  if (status === 403) return "forbidden";
  throw new Error(`status: ${status}`);
}
