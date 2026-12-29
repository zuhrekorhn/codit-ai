// Ekrandaki sohbetin durumu: sorular, akan cevap ve hatalar. Ağ işleri lib/answer.ts'tedir.
import type { ImageOptions } from "@codit/api-client";
import { useEffect, useEffectEvent, useReducer, useRef, useState } from "react";

import { type AnswerEvent, ask, cancel, follow, regenerate, type StartTrial } from "./answer";
import { isSpendingCode } from "./credits";
import { clearDraft, keepDraft, takeDraft } from "./draft";
import { type Answer, isSuccessful, type OpenAnswer, type Turn } from "./turns";
import { useAttachments } from "./use-attachments";
import { useModelChoice } from "./use-model-choice";
import { useSearchChoice } from "./use-search-choice";

// Kayıtlı mesajların bir bölümü.
export type SavedMessages = {
  turns: Turn[];
  open: OpenAnswer | null;
  // Daha eski soruların imleci. null ise sohbetin başı ekrandadır.
  olderCursor: string | null;
};

// Daha önce kaydedilmiş sohbet. modelId null ise model otomatik seçilir.
// isSearchOn verilmezse web araması açıktır.
export type SavedChat = {
  id: string;
  modelId: string | null;
  isSearchOn?: boolean;
} & SavedMessages;

export type ChatEvents = {
  onAsked: () => void;
  // Soru kaydedildi. Yeni sohbetin kimliği bu anda belli olur.
  onStarted: (conversationId: string) => void;
  // Kullanıcı zorunlu bir metni henüz onaylamamış.
  onConsentRequired: () => void;
  // Yalnızca misafirde vardır.
  startTrial?: StartTrial;
};

type Returned = {
  key: string;
  text: string;
  code: string;
  limit?: number;
  image?: ImageOptions;
  attached?: string[];
};

type State = {
  conversationId: string | null;
  turns: Turn[];
  olderCursor: string | null;
  // Kaydedilmeden geri dönen soru.
  rejected: Returned | null;
  // Hazırlanan cevabın kimliği. Sunucudan gelen ilk bilgiyle belli olur.
  openId: string | null;
  stop: "idle" | "asked" | "failed";
};

const THINKING: Answer = { status: "thinking", text: "", variant: 1 };
const NOT_ANSWERING = { openId: null, stop: "idle" } as const;

type Action =
  | { type: "older"; older: SavedMessages }
  | { type: "asked"; key: string; text: string; image: ImageOptions | null; attached: string[] }
  // key: hangi soru. requestKey: isteğin Idempotency-Key'i.
  | { type: "regenerating"; key: string; requestKey: string }
  | { type: "stop"; stop: "asked" | "failed"; openId?: string }
  | { type: "answer"; key: string; event: AnswerEvent };

export function useChat(
  // null: yazan bir misafir.
  workspaceId: string | null,
  saved: SavedChat | undefined,
  { onAsked, onStarted, onConsentRequired, startTrial }: ChatEvents,
) {
  const [state, dispatch] = useReducer(reduce, {
    conversationId: saved?.id ?? null,
    turns: saved?.turns ?? [],
    olderCursor: saved?.olderCursor ?? null,
    rejected: null,
    openId: saved?.open?.messageId ?? null,
    stop: "idle",
  });
  const [draft, setDraft] = useState("");
  // Görsel modu açıkken ayarları. Mod kapatılana kadar açık kalır.
  const [image, setImage] = useState<ImageOptions | null>(null);
  const attachments = useAttachments(workspaceId);
  const model = useModelChoice(workspaceId, state.conversationId, saved?.modelId ?? null);
  const search = useSearchChoice(workspaceId, state.conversationId, saved?.isSearchOn ?? true);
  const isBusy = state.turns.some(({ answer }) => !isSettled(answer));

  // Sayfa cevap hazırlanırken yenilendiyse o cevap beklenir.
  const { key: openKey, messageId: openId } = saved?.open ?? {};
  useEffect(() => {
    if (!openKey || !openId) return;
    let isLeft = false;
    void (async () => {
      for await (const event of follow(workspaceId, openId)) {
        if (isLeft) return;
        dispatch({ type: "answer", key: openKey, event });
      }
    })();
    return () => void (isLeft = true);
  }, [workspaceId, openKey, openId]);

  // Durdurma, cevabın kimliği belli olmadan da istenebilir. O zaman istek kimlikle birlikte gider.
  const stoppingId = state.stop === "asked" ? state.openId : null;
  useEffect(() => {
    if (!stoppingId) return;
    void cancel(workspaceId, stoppingId).then((isAccepted) => {
      if (!isAccepted) dispatch({ type: "stop", stop: "failed", openId: stoppingId });
    });
  }, [workspaceId, stoppingId]);

  // Görsel durdurulamaz. Başlayan görsel biter ve ücretlendirilir.
  const canStop = isBusy && !state.turns.at(-1)?.image;

  function requestStop() {
    if (canStop) dispatch({ type: "stop", stop: "asked" });
  }

  async function send() {
    const text = draft.trim();
    const { fileIds } = attachments;
    if ((!text && fileIds.length === 0) || isBusy) return;
    // Geri dönen soru değiştirilmeden gönderilirse anahtarı aynı kalır. İlk istek aslında
    // ulaşmışsa sunucu bunu anlar ve ikinci bir cevap üretmez.
    const { rejected } = state;
    const isSame =
      rejected?.text === text &&
      sameImage(rejected.image ?? null, image) &&
      (rejected.attached ?? []).join() === fileIds.join();
    const key = isSame ? rejected.key : crypto.randomUUID();
    setDraft("");
    attachments.clear();
    await submit(text, key, image, fileIds);
  }

  async function submit(
    text: string,
    key: string,
    image: ImageOptions | null,
    attached: string[] = [],
  ) {
    dispatch({ type: "asked", key, text, image, attached });
    onAsked();
    await Promise.all([model.whenSaved(), search.whenSaved()]);
    const { conversationId } = state;
    const question = {
      workspaceId,
      conversationId,
      modelId: model.modelId,
      isSearchOn: search.isOn,
      text,
      fileIds: attached,
      key,
      ...(image ? { image } : {}),
    };
    for await (const event of ask(question, startTrial)) {
      dispatch({ type: "answer", key, event });
      if (event.type === "started") {
        clearDraft();
        onStarted(event.conversationId);
      }
      // Onay ekranından dönünce yarım kalan mesaj yeniden gönderilir, bu yüzden silinmez.
      if (isConsentRequired(event)) onConsentRequired();
      else if (event.type === "rejected") {
        if (workspaceId && isSpendingCode(event.code)) {
          keepDraft(key, text, conversationId, { image: image ?? undefined, fileIds: attached });
        } else clearDraft();
      }
      // Kullanıcı bu arada yeni bir şey yazdıysa o da kaybolmaz.
      if (event.type === "rejected") {
        setDraft((later) => (later && text ? `${text}\n\n${later}` : text || later));
        attachments.restore(attached);
        if (image) setImage(image);
      }
    }
  }

  // Girişten önce yarım kalan mesaj. Sürmekte olan bir cevap varsa onun bitmesi beklenir.
  const isDraftTaken = useRef(false);
  const resume = useEffectEvent(() => {
    if (isDraftTaken.current) return;
    isDraftTaken.current = true;
    const kept = takeDraft(state.conversationId);
    if (kept?.shouldSend) void submit(kept.text, kept.id, kept.image ?? null);
    else if (kept) {
      setDraft((now) => now || kept.text);
      if (kept.image) setImage(kept.image);
      if (kept.fileIds) attachments.restore(kept.fileIds);
    }
  });
  useEffect(() => {
    // Saklanan mesaj sunucuda okunamaz, bu yüzden ilk çizimde kutuda olamaz.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (!isBusy) resume();
  }, [isBusy]);

  // Kullanıcının boşalttığı kutuya eski mesaj geri gelmez.
  function changeDraft(text: string) {
    setDraft(text);
    if (!text) clearDraft();
  }

  // Son sorunun cevabını yeniden ister.
  async function regenerateLast() {
    const turn = state.turns.at(-1);
    if (!turn?.answer.id || isBusy) return;
    const { key } = turn;
    const requestKey = turn.regenerateFailed?.key ?? crypto.randomUUID();
    dispatch({ type: "regenerating", key, requestKey });
    await Promise.all([model.whenSaved(), search.whenSaved()]);
    for await (const event of regenerate(workspaceId, turn.answer.id, requestKey)) {
      dispatch({ type: "answer", key, event });
      if (event.type === "started") onStarted(event.conversationId);
      if (isConsentRequired(event)) onConsentRequired();
    }
  }

  function addOlder(older: SavedMessages) {
    dispatch({ type: "older", older });
  }

  return {
    ...state,
    model,
    search,
    draft,
    setDraft: changeDraft,
    image,
    setImage,
    attachments,
    isBusy,
    canStop,
    send,
    requestStop,
    regenerateLast,
    addOlder,
  };
}

function isConsentRequired(event: AnswerEvent) {
  return event.type === "rejected" && event.code === "consent_required";
}

function sameImage(a: ImageOptions | null, b: ImageOptions | null) {
  return a?.aspect === b?.aspect && a?.quality === b?.quality;
}

// Görselin bekleme kartı. Sunucunun zamanı gelince createdAt onunla değişir.
function generating(options: ImageOptions): Answer {
  const image = { options, createdAt: new Date().toISOString(), fileIds: [] };
  return { status: "generating", text: "", variant: 1, image };
}

function isSettled({ status }: Answer) {
  return status === "finished" || status === "failed";
}

function reduce(state: State, action: Action): State {
  if (action.type === "older") {
    const { turns, olderCursor } = action.older;
    return { ...state, turns: [...turns, ...state.turns], olderCursor };
  }
  if (action.type === "asked") {
    const { key, text, image, attached } = action;
    const turn: Turn = image
      ? { key, question: text, image, answer: generating(image), variants: 1 }
      : {
          key,
          question: text,
          ...(attached.length > 0 ? { attached } : {}),
          answer: THINKING,
          variants: 1,
        };
    return { ...state, ...NOT_ANSWERING, turns: [...state.turns, turn], rejected: null };
  }
  if (action.type === "regenerating") {
    const { key, requestKey } = action;
    const turns = updated(state.turns, key, (turn) => ({
      ...turn,
      answer: turn.image ? generating(turn.image) : THINKING,
      regenerating: { key: requestKey, previous: turn.answer },
      regenerateFailed: undefined,
    }));
    return { ...state, ...NOT_ANSWERING, turns, rejected: null };
  }
  if (action.type === "stop") {
    // İstek sonuçlanana kadar cevap bitmiş olabilir.
    if (action.openId && action.openId !== state.openId) return state;
    return { ...state, stop: action.stop };
  }
  const { key, event } = action;
  switch (event.type) {
    case "started":
      return {
        ...state,
        conversationId: event.conversationId,
        openId: event.messageId,
        turns: updated(state.turns, key, (turn) => ({
          ...turn,
          seq: event.seq,
          image: event.image?.options ?? turn.image,
          answer: {
            ...turn.answer,
            id: event.messageId,
            variant: event.variant,
            modelId: event.modelId,
            image: event.image ?? turn.answer.image,
            // Bağlantı kopunca cevap yeniden okunur, o zaman bu bilgi gelmez.
            isShortened: event.isShortened ?? turn.answer.isShortened,
            isSearchUnpaid: event.isSearchUnpaid ?? turn.answer.isSearchUnpaid,
          },
          variants: Math.max(turn.variants, event.variant),
        })),
      };
    case "rejected": {
      const rejected = state.turns.find((turn) => turn.key === key);
      if (rejected?.regenerating) {
        const turns = updated(state.turns, key, (turn) => restored(turn, event.code, true));
        return { ...state, ...NOT_ANSWERING, turns };
      }
      const { question: text = "", image, attached } = rejected ?? {};
      return {
        ...state,
        ...NOT_ANSWERING,
        turns: state.turns.filter((turn) => turn.key !== key),
        rejected: { key, text, code: event.code, limit: event.limit, image, attached },
      };
    }
    default:
      return {
        ...state,
        ...(event.type === "waiting" ? { openId: event.messageId } : {}),
        ...(event.type === "finished" || event.type === "failed" ? NOT_ANSWERING : {}),
        turns: updated(state.turns, key, (turn) =>
          settled({ ...turn, answer: next(turn.answer, event) }),
        ),
      };
  }
}

function updated(turns: Turn[], key: string, change: (turn: Turn) => Turn) {
  return turns.map((turn) => (turn.key === key ? change(turn) : turn));
}

// Yeniden üretme bittiyse hangi cevabın ekranda kalacağına karar verir.
function settled(turn: Turn): Turn {
  const { answer, regenerating } = turn;
  if (!regenerating || !isSettled(answer)) return turn;
  if (isSuccessful(answer) || !isSuccessful(regenerating.previous)) {
    return { ...turn, regenerating: undefined };
  }
  // Kullanıcının kendisi durdurduysa ona hata gösterilmez.
  const code = answer.finishReason === "cancelled" ? null : (answer.errorCode ?? "empty");
  return restored(turn, code, false);
}

function restored(turn: Turn, code: string | null, isRejected: boolean): Turn {
  const { regenerating, ...rest } = turn;
  if (!regenerating) return turn;
  const key = isRejected ? regenerating.key : undefined;
  return {
    ...rest,
    answer: regenerating.previous,
    regenerateFailed: code === null ? undefined : { code, key },
  };
}

function next(
  answer: Answer,
  event: Exclude<AnswerEvent, { type: "started" | "rejected" }>,
): Answer {
  switch (event.type) {
    case "text":
      return {
        ...answer,
        status: "streaming",
        text: answer.text + event.text,
        isSearching: false,
      };
    case "searching":
      return { ...answer, isSearching: event.isSearching };
    case "waiting":
      // Görselin bekleme kartı bağlantı koptu diye değişmez.
      return answer.image ? answer : { ...answer, status: "waiting" };
    case "generating":
      return { ...answer, status: "generating" };
    case "finished":
      return {
        ...answer,
        status: "finished",
        text: event.text ?? answer.text,
        finishReason: event.finishReason,
        modelId: event.modelId,
        isSearching: false,
        sources: event.sources,
      };
    case "failed":
      return { ...answer, status: "failed", errorCode: event.code, isSearching: false };
  }
}
