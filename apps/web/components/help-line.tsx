// Destek hattının numarası. Mesajın ve eklenen görselin hata satırının altında çıkar.
import { HELP_LINE, HELP_LINE_NUMBER, HELP_TEXT } from "@/lib/problem-text";

// Kendine zarar verme konusunda engellenen isteğin ya da görselin ardından gösterilir (#368). Hata metninin kırmızı
// alarm paragrafından ayrı duruyor: aynı paragrafa konsa ton sertleşir ve ekran okuyucu üst üste iki
// kez kesinti yapardı. Numara hem okunur metin hem bağlantı, çünkü masaüstünde tel: bağlantısı çoğu
// kullanıcıda bir şey açmaz.
export function HelpLine() {
  return (
    <p role="status" className="mb-2 px-2 text-sm text-muted-foreground">
      {HELP_LINE}:{" "}
      <a
        href={`tel:${HELP_LINE_NUMBER}`}
        aria-label={`${HELP_LINE}, ${HELP_LINE_NUMBER}`}
        className="font-medium underline underline-offset-4"
      >
        {HELP_LINE_NUMBER}
      </a>
      . {HELP_TEXT}
    </p>
  );
}
