// Bir bilginin adı ve değeri. <dl> içinde kullanılır.
import type { ReactNode } from "react";

export function Field({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-muted-foreground">{name}</dt>
      <dd className="wrap-anywhere">{children}</dd>
    </div>
  );
}
