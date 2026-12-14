// Düğme görünümlü bağlantı. Next'in Link'i değil: Link adresi önceden yükler, giriş adresinde bu
// boşuna giriş başlatırdı.
import { Button } from "#components/button";

export function LinkButton({ href, children }: { href: string; children: string }) {
  return (
    <Button asChild size="lg">
      <a href={href}>{children}</a>
    </Button>
  );
}
