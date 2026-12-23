// Yazı kutusu. Enter gönderir, Shift+Enter alt satıra geçer. Cevap sürerken durdurma düğmesi çıkar.
import { ArrowUp, Square } from "lucide-react";
import {
  type ClipboardEvent,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
  type RefObject,
  useEffect,
} from "react";

import { Button } from "@codit/ui/components/button";

type Props = {
  inputRef: RefObject<HTMLTextAreaElement | null>;
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onStop: () => void;
  // Cevap hazırlanıyor.
  isBusy: boolean;
  // Hazırlanan cevap durdurulabilir. Görsel durdurulamaz, o zaman kapalı Gönder düğmesi görünür.
  canStop: boolean;
  isStopping: boolean;
  placeholder: string;
  // Metnin üstünde: gönderilmeyi bekleyen görseller.
  attachments?: ReactNode;
  // Yalnızca görsel de gönderilebilir.
  hasImages: boolean;
  // Görsel yükleniyor ya da yüklenemedi. Nedeni görsellerin altında yazar.
  isBlocked: boolean;
  onPasteFiles: (files: File[]) => void;
  // Solda: "+" menüsü ve görsel modunun çipleri.
  tools: ReactNode;
  // Gönder düğmesinin solunda: model seçici ya da görselin yaklaşık kredisi.
  beside: ReactNode;
};

export function Composer(props: Props) {
  const { inputRef, value, onChange, onSend, onStop, isBusy, canStop, isStopping } = props;
  const canSend = !isBusy && !props.isBlocked && (value.trim() !== "" || props.hasImages);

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

  function stop(event: MouseEvent) {
    // Gönder'e çift tıklanınca ikinci tıklama aynı yerde çıkan bu düğmeye denk gelir.
    if (event.detail > 1) return;
    onStop();
    // Düğme birazdan kalkacak, klavyeyle gezen kullanıcı yerini kaybetmesin.
    if (!isTouchScreen()) inputRef.current?.focus();
  }

  function onKeyDown(event: KeyboardEvent) {
    // isComposing: Japonca gibi dillerde Enter önce yazılan harfi onaylar.
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    // Telefon klavyesinde Shift+Enter yok, orada Enter alt satıra geçer.
    if (isTouchScreen()) return;
    event.preventDefault();
    send();
  }

  // Word gibi programlar metnin yanında resmini de kopyalar. Metin varsa o yapıştırılır.
  function onPaste(event: ClipboardEvent) {
    const files = [...event.clipboardData.files];
    if (files.length === 0 || event.clipboardData.getData("text/plain")) return;
    event.preventDefault();
    props.onPasteFiles(files);
  }

  return (
    <form
      className="flex flex-col gap-1 rounded-2xl border border-input bg-card p-2 text-card-foreground shadow-sm transition-shadow focus-within:border-ring focus-within:shadow-md"
      onSubmit={(event) => {
        event.preventDefault();
        send();
      }}
    >
      {props.attachments}
      <textarea
        ref={inputRef}
        rows={1}
        aria-label="Mesajın"
        placeholder={props.placeholder}
        className="field-sizing-content max-h-52 min-h-9 resize-none bg-transparent px-2 py-1.5 outline-none placeholder:text-muted-foreground"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={onKeyDown}
        onPaste={onPaste}
      />
      <div className="flex items-center gap-1">
        <div className="flex min-w-0 flex-wrap items-center gap-1">{props.tools}</div>
        <span className="flex-1" />
        {props.beside}
        {canStop ? (
          <Button
            key="stop"
            type="button"
            size="icon"
            className="rounded-xl"
            aria-label="Durdur"
            title="Durdur"
            disabled={isStopping}
            onClick={stop}
          >
            <Square className="fill-current" />
          </Button>
        ) : (
          <Button
            key="send"
            type="submit"
            size="icon"
            className="rounded-xl"
            aria-label="Gönder"
            disabled={!canSend}
          >
            <ArrowUp />
          </Button>
        )}
      </div>
    </form>
  );
}

export function isTouchScreen() {
  return window.matchMedia("(pointer: coarse)").matches;
}
