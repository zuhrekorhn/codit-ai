// Ekran okuyucunun hemen okuduğu hata metni.
export function Alert({ children }: { children: string }) {
  return (
    <p role="alert" className="text-destructive">
      {children}
    </p>
  );
}
