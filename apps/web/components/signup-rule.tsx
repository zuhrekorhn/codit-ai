// Üyelik yalnızca belirli e-posta alan adlarına açıksa bunu söyleyen yazılar.
"use client";
import { createContext, useContext } from "react";

import { Alert } from "@codit/ui/components/alert";

const LIST = new Intl.ListFormat("tr", { type: "conjunction" });
const rule = (domains: string[]) =>
  `Üyelik şu an yalnızca ${LIST.format(domains)} adreslerine açık.`;

// Sohbetin içinden açılan üyelik penceresi de aynı kuralı yazar.
export const SignupDomains = createContext<string[]>([]);

// Üye ol düğmesinin yanında durur, kişi formu doldurmadan önce okusun. Kural yoksa görünmez.
export function SignupRule() {
  const domains = useContext(SignupDomains);
  if (domains.length === 0) return null;
  return <p className="text-xs text-muted-foreground">{rule(domains)}</p>;
}

// Kayıt formunu bitiren ama üye olamayan kişi siteye bu yazıyla döner.
export function SignupRejected() {
  const domains = useContext(SignupDomains);
  return (
    <Alert>
      {[
        "Bu e-posta adresiyle üye olamıyorsun.",
        ...(domains.length > 0 ? [rule(domains)] : []),
        "Uygun bir adresin varsa onunla yeniden deneyebilirsin.",
      ].join(" ")}
    </Alert>
  );
}
