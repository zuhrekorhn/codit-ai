// Sayfanın verisi servisten okunamayınca çıkan ekran.
import { Alert } from "@codit/ui/components/alert";
import { LinkButton } from "@codit/ui/components/link-button";

import { Entrance } from "@/app/entrance";
import type { LoadFailure } from "@/lib/load-failure";

import { type PageHref, Panel } from "./panel";

type Props = {
  status: LoadFailure;
  title: string;
  retryHref: string;
  current?: PageHref;
  // Ulaşılamayan servisin ekrandaki adı.
  service?: string;
};

export function LoadFailed({
  status,
  title,
  retryHref,
  current = "/modeller",
  service = "Model",
}: Props) {
  // Oturum açık ama servis onu kabul etmedi. Yeniden girmek de yetmeyebilir, o yüzden düğme çıkar.
  if (status === "signed-out") return <Entrance access="anonymous" loginFailed />;
  if (status === "forbidden") return <Entrance access="forbidden" />;
  return (
    <Panel current={current} title={title}>
      <div className="flex flex-col items-start gap-4">
        <Alert>{`${service} servisine şu an ulaşılamıyor. Biraz sonra tekrar dener misin?`}</Alert>
        <LinkButton href={retryHref}>Tekrar dene</LinkButton>
      </div>
    </Panel>
  );
}
