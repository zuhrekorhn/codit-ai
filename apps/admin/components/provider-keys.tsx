"use client";

// Sağlayıcının anahtarları: adı, bu ayki harcaması, durumu ve "⋯" menüsündeki işlemler.
import { Ellipsis, Plus } from "lucide-react";
import { useRef, useState } from "react";

import type { AdminModel, KeyUsage, SavedProviderKey } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@codit/ui/components/dropdown-menu";

import type { KeyProvider } from "@/lib/provider-key";
import { addKey, editKey, type KeyStep, MAX_KEYS, readValues } from "@/lib/saved-keys";
import { dayText } from "@/lib/time-text";
import { shortUsdText } from "@/lib/usage-text";

import { Card } from "./card";
import { KeyStepDialog } from "./key-step-dialog";
import { OperationDialog } from "./operation-dialog";
import { KeyField } from "./provider-key";
import { Badge } from "./status-badge";
import { TextField } from "./text-field";

type Props = {
  provider: KeyProvider;
  keys: SavedProviderKey[];
  // null ise harcama okunamadı.
  usage: KeyUsage[] | null;
  // Sağlayıcının bu ayki bütün harcaması, okunamadıysa null.
  total: number | null;
  models: AdminModel[];
};
type Action = "rename" | "replace" | KeyStep;
type Asking = { action: "add" } | { action: Action; saved: SavedProviderKey };

const NOTE =
  "Birden fazla anahtar açıksa sohbetler aralarında paylaşılır. Biri geçersiz olursa sohbetleri diğeriyle sürer. Hız sınırına takılınca diğerine geçilmez.";

export function ProviderKeys({ provider, keys, usage, total, models }: Props) {
  const other = otherSpending(keys, usage, total);
  // Silinen anahtarın satırı kalkar, klavye o zaman tablonun yerine gider.
  const groupRef = useRef<HTMLDivElement>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  const [asking, setAsking] = useState<Asking | null>(null);
  const shared = {
    onClose: () => setAsking(null),
    returnFocus: () => (openerRef.current?.isConnected ? openerRef.current : groupRef.current),
  };
  return (
    <Card
      title="API anahtarları"
      note={NOTE}
      action={
        keys.length < MAX_KEYS && (
          <Button
            variant="outline"
            onClick={(event) => {
              openerRef.current = event.currentTarget;
              setAsking({ action: "add" });
            }}
          >
            <Plus aria-hidden />
            Anahtar ekle
          </Button>
        )
      }
    >
      <div ref={groupRef} tabIndex={-1} className="overflow-x-auto outline-none">
        {keys.length === 0 ? (
          <p>Kayıtlı anahtar yok. Anahtar eklenene kadar bu sağlayıcının modelleri çalışmaz.</p>
        ) : (
          <table className="w-full text-left tabular-nums">
            <thead className="border-b text-muted-foreground">
              <tr className="[&>th]:pr-4 [&>th]:pb-2 [&>th]:font-medium">
                <th scope="col">Ad</th>
                <th scope="col" className="hidden sm:table-cell">
                  Kaydedildi
                </th>
                <th scope="col">Bu ay</th>
                <th scope="col">Durum</th>
                <th scope="col">
                  <span className="sr-only">İşlemler</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {keys.map((saved) => (
                <tr key={saved.id} className="[&>td]:py-2 [&>td]:pr-4">
                  <th scope="row" className="py-2 pr-4 font-medium wrap-anywhere">
                    {saved.name}
                  </th>
                  <td className="hidden sm:table-cell">
                    {saved.saved_at ? dayText(saved.saved_at) : "—"}
                  </td>
                  <td className="whitespace-nowrap">{spendingText(saved.id, usage)}</td>
                  <td>
                    <KeyStatus saved={saved} />
                  </td>
                  <td className="text-right">
                    <KeyMenu
                      saved={saved}
                      onChoose={(action, opener) => {
                        openerRef.current = opener;
                        setAsking({ action, saved });
                      }}
                    />
                  </td>
                </tr>
              ))}
              {other > 0 && (
                <tr className="[&>td]:py-2 [&>td]:pr-4">
                  <th scope="row" className="py-2 pr-4 font-normal">
                    Diğer
                    <span className="block text-sm text-muted-foreground">
                      Hangi anahtardan gittiği o gün kaydedilmeyen harcama ve silinen anahtarlar
                    </span>
                  </th>
                  <td className="hidden sm:table-cell" />
                  <td className="whitespace-nowrap">{shortUsdText(other)}</td>
                  <td colSpan={2} />
                </tr>
              )}
            </tbody>
          </table>
        )}
      </div>
      {asking?.action === "add" && (
        <OperationDialog
          {...shared}
          title="Anahtar ekle"
          description="Anahtar önce ücretsiz bir istekle denenir. Şifreli saklanır ve bir daha gösterilmez."
          submitText="Dene ve kaydet"
          read={readValues}
          send={(values) => addKey(provider, values)}
        >
          {(errors) => (
            <>
              <NameField error={errors.name} />
              <KeyField error={errors.api_key} />
            </>
          )}
        </OperationDialog>
      )}
      {(asking?.action === "rename" || asking?.action === "replace") && (
        <OperationDialog
          {...shared}
          title={
            asking.action === "rename" ? "Adı değiştir" : `${asking.saved.name} değiştirilsin mi?`
          }
          description={
            asking.action === "rename"
              ? "Ad yalnızca panelde görünür."
              : "Yeni anahtar önce ücretsiz bir istekle denenir. Kabul edilmezse bugünkü anahtar kullanılmaya devam eder."
          }
          submitText={asking.action === "rename" ? "Kaydet" : "Dene ve kaydet"}
          read={readValues}
          send={(values) => editKey(provider, asking.saved, values)}
        >
          {(errors) =>
            asking.action === "rename" ? (
              <NameField error={errors.name} defaultValue={asking.saved.name} />
            ) : (
              <KeyField error={errors.api_key} />
            )
          }
        </OperationDialog>
      )}
      {(asking?.action === "close" || asking?.action === "open" || asking?.action === "remove") && (
        <KeyStepDialog
          {...shared}
          provider={provider}
          saved={asking.saved}
          step={asking.action}
          models={models}
        />
      )}
    </Card>
  );
}

type MenuProps = {
  saved: SavedProviderKey;
  onChoose: (action: Action, opener: HTMLElement | null) => void;
};

function KeyMenu({ saved, onChoose }: MenuProps) {
  const ref = useRef<HTMLButtonElement>(null);
  const item = (action: Action, text: string, className?: string) => (
    <DropdownMenuItem className={className} onSelect={() => onChoose(action, ref.current)}>
      {text}
    </DropdownMenuItem>
  );
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button ref={ref} variant="ghost" size="icon" aria-label={`${saved.name} işlemleri`}>
          <Ellipsis />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {item("rename", "Adı değiştir")}
        {item("replace", "Anahtarı değiştir")}
        {saved.is_active ? item("close", "Kapat") : item("open", "Aç")}
        {item("remove", "Sil", "text-destructive data-[highlighted]:text-destructive")}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

const NameField = ({ error, defaultValue }: { error?: string; defaultValue?: string }) => (
  <TextField
    name="name"
    label="Ad"
    hint="Hangi hesabın anahtarı olduğunu anlatır, ör. Hesap 2."
    maxLength={40}
    defaultValue={defaultValue}
    error={error}
  />
);

// Listede olmayan anahtar bu ay harcama yapmamıştır.
function KeyStatus({ saved }: { saved: SavedProviderKey }) {
  if (!saved.is_active) return <Badge tone="muted">Kapalı</Badge>;
  if (!saved.is_refused) return <Badge tone="success">Açık</Badge>;
  return (
    <>
      <Badge tone="danger">Çalışmıyor</Badge>
      <span className="block text-sm text-muted-foreground">
        Sağlayıcı bu anahtarı reddetti. Anahtar iptal edilmiş ya da ödemesi eksik olabilir.
      </span>
    </>
  );
}

// Sağlayıcının harcamasından listedeki anahtarlara yazılmayan kısım.
function otherSpending(keys: SavedProviderKey[], usage: KeyUsage[] | null, total: number | null) {
  if (!usage || total === null) return 0;
  const ids = new Set(keys.map(({ id }) => id));
  return usage.reduce((left, row) => (ids.has(row.key_id) ? left - row.total_cost : left), total);
}

const spendingText = (id: string, usage: KeyUsage[] | null) =>
  usage ? shortUsdText(usage.find((item) => item.key_id === id)?.total_cost ?? 0) : "Okunamadı";
