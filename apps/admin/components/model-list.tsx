"use client";
// Katalogdaki modellerin tablosu. Üstünde arama ve durum süzgeci durur.
// Dar ekranda yalnızca model ve durum sütunları kalır, fiyat modelin adının altına iner.
import Link from "next/link";
import { useState } from "react";

import type { AdminModel } from "@codit/api-client";

import { PROVIDER_TEXT, STATUS_TEXT } from "@/lib/model-text";
import { shortPriceText } from "@/lib/price-text";

import { StatusBadge } from "./status-badge";

type Status = AdminModel["status"];

const FILTERS: { status: Status | null; name: string }[] = [
  { status: null, name: "Hepsi" },
  { status: "active", name: STATUS_TEXT.active },
  { status: "test", name: STATUS_TEXT.test },
  { status: "inactive", name: STATUS_TEXT.inactive },
];

export function ModelList({ models }: { models: AdminModel[] }) {
  const [text, setText] = useState("");
  const [status, setStatus] = useState<Status | null>(null);

  if (models.length === 0) return <p>Katalogda henüz model yok.</p>;

  const wanted = searchable(text.trim());
  const found = models.filter(
    (model) =>
      (status === null || model.status === status) &&
      [model.display_name, model.code].some((name) => searchable(name).includes(wanted)),
  );
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-col gap-3 sm:flex-row">
        <input
          type="search"
          aria-label="Model ara"
          placeholder="Ad ya da kod ara"
          value={text}
          onChange={(event) => setText(event.target.value)}
          className="h-9 rounded-md border border-input bg-card px-3 text-sm outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 sm:w-72"
        />
        <StatusFilter selected={status} onSelect={setStatus} />
      </div>
      <p role="status" className={found.length > 0 ? "sr-only" : "py-8 text-muted-foreground"}>
        {found.length > 0 ? `${found.length} model gösteriliyor.` : "Bu aramaya uyan model yok."}
      </p>
      {found.length > 0 && <ModelTable models={found} />}
    </div>
  );
}

// Büyük I Türkçede ı, İngilizcede i olur. Model adlarında iki dil de var, arama ikisini bir sayar.
function searchable(text: string) {
  return text.toLocaleLowerCase("tr").replaceAll("ı", "i");
}

type FilterProps = { selected: Status | null; onSelect: (status: Status | null) => void };

function StatusFilter({ selected, onSelect }: FilterProps) {
  return (
    <div role="group" aria-label="Durum" className="flex rounded-md bg-muted p-1">
      {FILTERS.map(({ status, name }) => (
        <button
          key={name}
          type="button"
          aria-pressed={status === selected}
          onClick={() => onSelect(status)}
          className="h-7 flex-1 rounded-sm px-3 text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-pressed:bg-card aria-pressed:font-medium aria-pressed:text-foreground aria-pressed:shadow-xs"
        >
          {name}
        </button>
      ))}
    </div>
  );
}

function ModelTable({ models }: { models: AdminModel[] }) {
  return (
    <div className="overflow-hidden rounded-xl border bg-card text-card-foreground">
      <table className="w-full text-left text-sm">
        <thead className="border-b text-muted-foreground">
          <tr className="[&>th]:px-4 [&>th]:py-2.5 [&>th]:font-medium">
            <th scope="col">Model</th>
            <th scope="col" className="hidden lg:table-cell">
              Sağlayıcı
            </th>
            <th scope="col" className="hidden text-right sm:table-cell">
              Fiyat{" "}
              <span className="font-normal max-lg:block">(giriş / çıkış, 1 milyon token)</span>
            </th>
            <th scope="col" className="hidden lg:table-cell">
              Kurallar
            </th>
            <th scope="col">Durum</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {models.map((model) => (
            <ModelRow key={model.id} model={model} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ModelRow({ model }: { model: AdminModel }) {
  const price = shortPriceText(model.current_price);
  return (
    <tr className="relative hover:bg-muted/60 [&>td]:px-4 [&>td]:py-3">
      <td>
        {/* Bağlantının alanı bütün satırı kaplar, satırın her yerine tıklanabilir. */}
        <Link
          href={`/modeller/${model.id}`}
          className="font-medium wrap-anywhere outline-none after:absolute after:inset-0 focus-visible:after:ring-[3px] focus-visible:after:ring-ring/50 focus-visible:after:ring-inset"
        >
          {model.display_name}
        </Link>
        <p className="wrap-anywhere text-muted-foreground">{model.code}</p>
        <p className="tabular-nums sm:hidden">{price}</p>
      </td>
      <td className="hidden lg:table-cell">{PROVIDER_TEXT[model.provider]}</td>
      <td className="hidden text-right tabular-nums sm:table-cell">{price}</td>
      <td className="hidden lg:table-cell">
        <Rules names={model.used_in_rules} />
      </td>
      <td>
        <StatusBadge status={model.status} />
      </td>
    </tr>
  );
}

function Rules({ names }: { names: string[] }) {
  if (names.length === 0) return <span className="text-muted-foreground">Yok</span>;
  return (
    // role: Safari, işareti kaldırılmış listeyi ekran okuyucuya liste olarak söylemiyor.
    <ul role="list" className="flex flex-wrap gap-1">
      {names.map((name) => (
        <li key={name} className="rounded-sm bg-muted px-2 py-0.5 text-xs">
          {name}
        </li>
      ))}
    </ul>
  );
}
