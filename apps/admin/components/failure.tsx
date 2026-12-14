// Yapılamayan işlemin nedeni. Oturum bittiyse giriş bağlantısı da çıkar.
import type { Failure } from "@/lib/failure";

// inNewTab: formda yazılanlar silinmesin diye giriş yeni sekmede açılır.
type Props = { failure: Failure; inNewTab?: boolean };

export function FailureText({ failure, inNewTab }: Props) {
  return (
    <>
      <p className="text-destructive">{failure.text}</p>
      {failure.signedOut && (
        <a href="/auth/login" target={inNewTab ? "_blank" : undefined} className="underline">
          Yeniden giriş yap
        </a>
      )}
    </>
  );
}
