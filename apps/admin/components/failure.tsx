// Yapılamayan işlemin nedeni. Oturum bittiyse giriş bağlantısı da çıkar.
import type { Failure } from "@/lib/failure";

export function FailureText({ failure }: { failure: Failure }) {
  return (
    <>
      <p className="text-destructive">{failure.text}</p>
      {failure.signedOut && (
        <a href="/auth/login" className="underline">
          Yeniden giriş yap
        </a>
      )}
    </>
  );
}
