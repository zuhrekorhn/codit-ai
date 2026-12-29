// Üyeliğin kime açık olduğu.
import type { SignupSettings } from "@codit/api-client";

import { ownDomainWarning } from "@/lib/signup-settings";

import { Card } from "./card";
import { EditSignupSettings } from "./edit-signup-settings";
import { Field } from "./field";

// ownDomain: yöneticinin e-postasındaki alan adı. Okunamadıysa null.
type Props = { settings: SignupSettings; ownDomain: string | null };

export function SignupSettingsCard({ settings, ownDomain }: Props) {
  const isRestricted = settings.open_to === "domains";
  const warning = isRestricted ? ownDomainWarning(settings.domains, ownDomain) : null;
  return (
    <Card
      title="Üyelik"
      note="Değişiklik yalnızca yeni üyeleri etkiler, bugünkü üyeler girmeye devam eder."
      action={<EditSignupSettings ownDomain={ownDomain} />}
    >
      <dl className="grid gap-4 sm:grid-cols-2">
        <Field name="Kimler üye olabilir">
          {isRestricted ? "Yalnızca belirli alan adları" : "Herkes"}
        </Field>
        {isRestricted && <Field name="Alan adları">{settings.domains.join(", ")}</Field>}
      </dl>
      {warning && <p className="text-warning">{warning}</p>}
    </Card>
  );
}
