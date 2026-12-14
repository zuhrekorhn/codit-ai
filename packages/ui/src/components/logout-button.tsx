// Çıkış düğmesi. Uygulamanın /auth/logout adresine gider (packages/bff).
import { Button } from "#components/button";

export function LogoutButton() {
  return (
    <form action="/auth/logout" method="post">
      <Button type="submit" size="lg" variant="outline">
        Çıkış yap
      </Button>
    </form>
  );
}
