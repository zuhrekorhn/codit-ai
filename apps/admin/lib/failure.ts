// Tarayıcıdan gönderilen isteklerin ortak parçaları: ne kadar beklenir, yapılamayınca ne yazılır.

// Panelin sunucusu servisin cevabını en fazla 30 saniye bekler, tarayıcı ondan önce vazgeçmez.
export const TIMEOUT_MS = 35_000;

// Yapılamayan bir işlemin ekranda yazılacak nedeni. signedOut doğruysa giriş bağlantısı da çıkar.
export type Failure = { text: string; signedOut: boolean };

// Bir işlemin hata yazıları. unknown: sonucu bilinmiyor, işlem yapılmış da olabilir.
type Texts = { [status: number]: string; unknown: string };

export function failureOf(status: number, texts: Texts): Failure {
  return { text: texts[status] ?? texts.unknown, signedOut: status === 401 };
}

// Başarılıysa null döner. Bağlantı koparsa da nedeni yazılır, hata fırlatılmaz.
export async function failureIn(
  request: Promise<{ response: Response }>,
  texts: Texts,
): Promise<Failure | null> {
  try {
    const { response } = await request;
    return response.ok ? null : failureOf(response.status, texts);
  } catch {
    return { text: texts.unknown, signedOut: false };
  }
}
