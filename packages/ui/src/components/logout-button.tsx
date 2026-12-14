// Çıkış düğmesi. Uygulamanın /auth/logout adresine gider (packages/bff).
import type { ComponentProps } from "react";

import { Button } from "#components/button";

type Props = Pick<ComponentProps<typeof Button>, "variant" | "size">;

export function LogoutButton({ variant = "outline", size = "lg" }: Props) {
  return (
    <form action="/auth/logout" method="post">
      <Button type="submit" size={size} variant={variant}>
        Çıkış yap
      </Button>
    </form>
  );
}
