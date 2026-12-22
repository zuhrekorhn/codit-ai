"use client";

// Sağlayıcıdaki model adının alanı. Bilinen modeller altında açılır, yazınca süzülür. Listede
// olmayan bir ad da yazılabilir. Alan doluyken açılınca bütün modeller görünür.
import { Check, ChevronDown } from "lucide-react";
import { type KeyboardEvent, useEffect, useRef, useState } from "react";

import type { KnownModel } from "@codit/api-client";

import { dayText } from "@/lib/date-range";
import { closesSoon, matching } from "@/lib/known-model-form";
import { shortPriceText } from "@/lib/price-text";

import { CONTROL, controlProps, Frame } from "./text-field";

const NAME = "gateway_model_name";
const LIST = "model-listesi";
const GROUPS = [
  { title: "Kullanabileceklerin", isAvailable: true },
  { title: "Hesabımıza açık olmayanlar", isAvailable: false },
];

type Props = {
  models: KnownModel[];
  value: string;
  onChange: (name: string) => void;
  onLeave: () => void;
  label: string;
  hint: string;
  error?: string;
};

export function ModelCombobox(props: Props) {
  const { models, value, onChange, onLeave, label, hint, error } = props;
  const inputRef = useRef<HTMLInputElement>(null);
  const [isOpen, setIsOpen] = useState(false);
  // Yazmaya başlamadan liste süzülmez, yoksa dolu alanda yalnızca seçili model görünürdü.
  const [isTyping, setIsTyping] = useState(false);
  const [active, setActive] = useState(-1);
  const shown = isTyping ? matching(value, models) : models;
  const isVisible = isOpen && shown.length > 0;

  useEffect(() => {
    if (isVisible)
      document.getElementById(`${LIST}-${active}`)?.scrollIntoView?.({ block: "nearest" });
  }, [isVisible, active]);

  function open() {
    setIsTyping(false);
    setActive(models.findIndex((model) => model.gateway_model_name === value));
    setIsOpen(true);
  }

  function choose(model: KnownModel) {
    onChange(model.gateway_model_name);
    setIsOpen(false);
  }

  function press(event: KeyboardEvent) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!isVisible) return open();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive((active + step + shown.length) % shown.length);
    } else if (event.key === "Enter" && isVisible) {
      // Liste açıkken Enter formu göndermez.
      event.preventDefault();
      const model = shown[active];
      if (model) choose(model);
      else setIsOpen(false);
    } else if (event.key === "Escape") setIsOpen(false);
  }

  return (
    <Frame name={NAME} label={label} hint={hint} error={error}>
      <div className="relative flex flex-col">
        <input
          ref={inputRef}
          role="combobox"
          autoComplete="off"
          spellCheck={false}
          aria-autocomplete="list"
          aria-expanded={isVisible}
          aria-controls={LIST}
          aria-activedescendant={isVisible && active >= 0 ? `${LIST}-${active}` : undefined}
          className={`${CONTROL} pr-10`}
          {...controlProps({ name: NAME, hint, error })}
          value={value}
          onChange={(event) => {
            onChange(event.currentTarget.value);
            setIsTyping(true);
            setActive(-1);
            setIsOpen(true);
          }}
          onClick={() => !isOpen && open()}
          onKeyDown={press}
          onBlur={() => {
            setIsOpen(false);
            onLeave();
          }}
        />
        {models.length > 0 && (
          <button
            type="button"
            tabIndex={-1}
            aria-label="Model listesini aç"
            // Klavye alanda kalır, yoksa liste açılmadan kapanırdı.
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => {
              inputRef.current?.focus();
              if (isOpen) setIsOpen(false);
              else open();
            }}
            className="absolute inset-y-0 right-0 flex w-10 items-center justify-center text-muted-foreground"
          >
            <ChevronDown aria-hidden className="size-4" />
          </button>
        )}
        <div
          id={LIST}
          role="listbox"
          aria-label="Bilinen modeller"
          hidden={!isVisible}
          onMouseDown={(event) => event.preventDefault()}
          className="absolute inset-x-0 top-full z-20 mt-1 max-h-80 overflow-y-auto rounded-md border bg-card px-1 pb-1 text-card-foreground shadow-lg"
        >
          {isVisible &&
            GROUPS.map(({ title, isAvailable }) => {
              // Sıra numarası bütün listenindir, ok tuşları gruptan gruba geçer.
              const rows = shown
                .map((model, index) => ({ model, index }))
                .filter(({ model }) => model.is_available === isAvailable);
              if (rows.length === 0) return null;
              return (
                <div key={title} role="group" aria-label={title}>
                  <p
                    aria-hidden
                    className="sticky top-0 bg-card px-2 pt-2.5 pb-1.5 text-xs font-medium text-muted-foreground"
                  >
                    {title}
                  </p>
                  {rows.map(({ model, index }) => (
                    <Row
                      key={model.gateway_model_name}
                      id={`${LIST}-${index}`}
                      model={model}
                      isChosen={model.gateway_model_name === value}
                      isActive={index === active}
                      onChoose={() => choose(model)}
                    />
                  ))}
                </div>
              );
            })}
        </div>
      </div>
    </Frame>
  );
}

type RowProps = {
  id: string;
  model: KnownModel;
  isChosen: boolean;
  isActive: boolean;
  onChoose: () => void;
};

function Row({ id, model, isChosen, isActive, onChoose }: RowProps) {
  return (
    <div
      id={id}
      role="option"
      aria-selected={isChosen}
      data-active={isActive || undefined}
      onClick={onChoose}
      className="flex cursor-pointer scroll-mt-8 items-start gap-2 rounded-sm px-2 py-1.5 hover:bg-accent data-active:bg-accent"
    >
      <Check aria-hidden className={`mt-0.5 size-4 shrink-0 ${isChosen ? "" : "invisible"}`} />
      <span className="min-w-0 flex-1">
        <span className="block wrap-anywhere">{model.gateway_model_name}</span>
        <span className="block text-xs text-muted-foreground">
          {model.price ? shortPriceText(model.price) : "Fiyatı bilinmiyor"}
          {model.closes_at && closesSoon(model) && (
            <span className="text-warning"> · {dayText(model.closes_at)} tarihinde kapanıyor</span>
          )}
        </span>
      </span>
    </div>
  );
}
