// Başlığı, açıklaması ve hatası olan form alanları. Ekran okuyucu alana gelince ikisini de okur.
import type { ComponentProps, ReactNode } from "react";

type FieldProps = { name: string; label: string; hint?: string; error?: string };

export const CONTROL =
  "h-10 rounded-md border border-input bg-background px-3 outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive";

export function TextField({
  name,
  label,
  hint,
  error,
  ...props
}: FieldProps & ComponentProps<"input">) {
  return (
    <Frame name={name} label={label} hint={hint} error={error}>
      <input
        autoComplete="off"
        className={CONTROL}
        {...controlProps({ name, hint, error })}
        {...props}
      />
    </Frame>
  );
}

export function SelectField({
  name,
  label,
  hint,
  error,
  ...props
}: FieldProps & ComponentProps<"select">) {
  return (
    <Frame name={name} label={label} hint={hint} error={error}>
      <select className={CONTROL} {...controlProps({ name, hint, error })} {...props} />
    </Frame>
  );
}

export function controlProps({ name, hint, error }: Omit<FieldProps, "label">) {
  const describedBy = [hint && `${name}-aciklama`, error && `${name}-hata`].filter(Boolean);
  return {
    id: name,
    name,
    "aria-invalid": error ? true : undefined,
    "aria-describedby": describedBy.join(" ") || undefined,
  };
}

export function Frame({
  name,
  label,
  hint,
  error,
  children,
}: FieldProps & { children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5 text-sm">
      <label htmlFor={name} className="font-medium">
        {label}
      </label>
      {children}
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
