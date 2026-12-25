"use client";

// Hangi modelin hangi anahtarda kullanılacağını gösteren izin tablosu.
import { useEffect, useRef, useState } from "react";

import type { AdminModel, SavedProviderKey } from "@codit/api-client";

import type { Failure } from "@/lib/failure";
import { type AccessByKey, isUsed, loadKeyModels, type Saved, setKeyModel } from "@/lib/key-models";
import type { KeyProvider } from "@/lib/provider-key";

import { Card } from "./card";
import { FailureText } from "./failure";
import { OperationDialog, type Outcome } from "./operation-dialog";
import { Badge } from "./status-badge";

type Props = { provider: KeyProvider; keys: SavedProviderKey[]; models: AdminModel[] };
type Cell = { saved: SavedProviderKey; model: AdminModel };

const NOTE =
  "İşareti kaldırırsan model o anahtarla çağrılmaz, diğerlerinde çalışmaya devam eder. Yeni modeller işaretli gelir.";

export function KeyModels({ provider, keys, models }: Props) {
  // undefined: yükleniyor. null: okunamadı.
  const [access, setAccess] = useState<AccessByKey | null>();
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  // Son işareti kaldırılan hücre, onay penceresi bunun için açılır.
  const [asking, setAsking] = useState<Cell | null>(null);
  const openerRef = useRef<HTMLElement | null>(null);

  // Anahtar eklenince, değişince ya da kapanınca liste yeniden okunur.
  const version = keys.map((key) => `${key.id} ${key.saved_at} ${key.is_active}`).join();
  useEffect(() => {
    let isCurrent = true;
    void loadKeyModels(provider).then((loaded) => {
      if (isCurrent) setAccess(loaded);
    });
    return () => {
      isCurrent = false;
    };
  }, [provider, version]);

  function mark({ saved, model }: Cell, isOpen: boolean) {
    setAccess((before) => {
      const row = before?.[saved.id];
      if (!before || !row) return before;
      const others = row.closed.filter((id) => id !== model.id);
      return { ...before, [saved.id]: { ...row, closed: isOpen ? others : [...others, model.id] } };
    });
  }

  async function change(cell: Cell, isOpen: boolean) {
    // Önceki değişiklik bitmeden ikincisi gitmez. Kutu kilitlenseydi klavye yerini kaybederdi.
    if (isSaving) return;
    setFailure(null);
    setIsSaving(true);
    const result = await setKeyModel(provider, cell.saved, cell.model, isOpen);
    setIsSaving(false);
    if ("saved" in result) mark(cell, isOpen);
    else if ("closing" in result) setAsking(cell);
    else setFailure(result.failure);
  }

  async function closeForUsers(cell: Cell): Promise<Outcome> {
    const result: Saved = await setKeyModel(provider, cell.saved, cell.model, false, true);
    if ("failure" in result) return { failure: result.failure };
    mark(cell, false);
    return { done: `${cell.model.display_name} kullanıcılara kapandı.` };
  }

  return (
    <Card title="Hangi model hangi anahtarda" note={NOTE}>
      <div role="alert" className="empty:hidden">
        {failure && <FailureText failure={failure} />}
      </div>
      {access === undefined && <p role="status">Anahtarların açtığı modeller okunuyor…</p>}
      {access === null && (
        <p>Anahtarların açtığı modeller şu an okunamıyor. Sayfayı yenileyip tekrar dene.</p>
      )}
      {access && (
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className="border-b text-muted-foreground">
              <tr className="[&>th]:pr-4 [&>th]:pb-2 [&>th]:align-bottom [&>th]:font-medium">
                <th scope="col">Model</th>
                {keys.map((saved) => (
                  <th key={saved.id} scope="col" className="wrap-anywhere">
                    {saved.name}
                    {!saved.is_active && " (kapalı)"}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y">
              {models.map((model) => (
                <tr key={model.id} className="[&>td]:py-2 [&>td]:pr-4">
                  <th scope="row" className="py-2 pr-4 font-normal wrap-anywhere">
                    {model.display_name} <Backup model={model} keys={keys} access={access} />
                  </th>
                  {keys.map((saved) => (
                    <td key={saved.id}>
                      {access[saved.id]?.opened.includes(model.id) ? (
                        <input
                          type="checkbox"
                          aria-label={`${model.display_name}, ${saved.name}`}
                          checked={isUsed(access[saved.id], model.id)}
                          onChange={(event) => {
                            openerRef.current = event.currentTarget;
                            void change({ saved, model }, event.currentTarget.checked);
                          }}
                          className="size-4 accent-primary"
                        />
                      ) : (
                        <span title="Sağlayıcı bu modeli bu anahtara açmıyor">
                          <span aria-hidden>—</span>
                          <span className="sr-only">Bu anahtar modeli açmıyor</span>
                        </span>
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {asking && (
        <OperationDialog
          title={`${asking.model.display_name} kullanıcılara kapansın mı?`}
          description={`Bu modeli çalıştıran başka anahtar yok. ${asking.saved.name} işaretini kaldırırsan model kullanıcılara kapanır. Sonra modelin sayfasından yeniden açabilirsin.`}
          submitText="Modeli kapat"
          isDestructive
          read={() => ({ request: asking })}
          send={closeForUsers}
          onClose={() => setAsking(null)}
          returnFocus={() => openerRef.current}
        >
          {() => null}
        </OperationDialog>
      )}
    </Card>
  );
}

type BackupProps = { model: AdminModel; keys: SavedProviderKey[]; access: AccessByKey };

// Tek anahtarı olan sağlayıcıda hiçbir modelin yedeği yoktur, bunu her satıra yazmak gereksiz.
function Backup({ model, keys, access }: BackupProps) {
  if (keys.length < 2) return null;
  const count = keys.filter((key) => key.is_active && isUsed(access[key.id], model.id)).length;
  if (count > 1) return null;
  return count === 1 ? (
    <Badge tone="warning">Yedeği yok</Badge>
  ) : (
    <Badge tone="danger">Hiçbir anahtarda açık değil</Badge>
  );
}
