// Yazı kutusu. Enter gönderir, Shift+Enter alt satıra geçer.
import { ArrowUp } from "lucide-react";
import { type KeyboardEvent, type RefObject, useEffect } from "react";

import { Button } from "@codit/ui/components/button";

type Props = {
  inputRef: RefObject<HTMLTextAreaElement | null>;
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  isBusy: boolean;
};

export function Composer({ inputRef, value, onChange, onSend, isBusy }: Props) {
  const canSend = !isBusy && value.trim() !== "";

  // Telefonda kutu kendiliğinden seçilseydi her sohbet açılışında klavye ekranı kaplardı.
  useEffect(() => {
    if (!isTouchScreen()) inputRef.current?.focus();
  }, [inputRef]);

  function send() {
    if (!canSend) return;
    onSend();
    // Telefonda klavye kapanır ki cevap görünsün. Bilgisayarda kullanıcı yazmaya devam edebilir.
    if (isTouchScreen()) inputRef.current?.blur();
    else inputRef.current?.focus();
  }

  function onKeyDown(event: KeyboardEvent) {
    // isComposing: Japonca gibi dillerde Enter önce yazılan harfi onaylar.
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    // Telefon klavyesinde Shift+Enter yok, orada Enter alt satıra geçer.
    if (isTouchScreen()) return;
    event.preventDefault();
    send();
  }

  return (
    <form
      className="flex items-end gap-2 rounded-2xl border border-input bg-card p-2 text-card-foreground shadow-sm transition-shadow focus-within:border-ring focus-within:shadow-md"
      onSubmit={(event) => {
        event.preventDefault();
        send();
      }}
    >
      <textarea
        ref={inputRef}
        rows={1}
        aria-label="Mesajın"
        placeholder="Bir şey sor"
        className="field-sizing-content max-h-52 min-h-9 flex-1 resize-none bg-transparent px-2 py-1.5 outline-none placeholder:text-muted-foreground"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <Button
        type="submit"
        size="icon"
        className="rounded-xl"
        aria-label="Gönder"
        disabled={!canSend}
      >
        <ArrowUp />
      </Button>
    </form>
  );
}

function isTouchScreen() {
  return window.matchMedia("(pointer: coarse)").matches;
}
