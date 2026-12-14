// Başlığı, açıklaması ve hatası olan yazı alanı. Ekran okuyucu alana gelince ikisini de okur.
import type { ComponentProps } from "react";

type Props = ComponentProps<"input"> & {
  name: string;
  label: string;
  hint?: string;
  error?: string;
};

export function TextField({ name, label, hint, error, ...props }: Props) {
  const describedBy = [hint && `${name}-aciklama`, error && `${name}-hata`].filter(Boolean);
  return (
    <div className="flex flex-col gap-1.5 text-sm">
      <label htmlFor={name} className="font-medium">
        {label}
      </label>
      <input
        id={name}
        name={name}
        autoComplete="off"
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy.join(" ") || undefined}
        className="h-10 rounded-md border border-input bg-background px-3 outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive"
        {...props}
      />
      {hint && (
        <p id={`${name}-aciklama`} className="text-muted-foreground">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${name}-hata`} data-error className="text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}
