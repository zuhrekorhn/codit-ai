// Cloudflare Turnstile: ziyaretçinin bot olmadığını gösteren kısa ömürlü bir cevap alır. Çoğu
// ziyaretçi bir şey görmez, şüphelenirse kutuda bir onay düğmesi çıkar. Cevabı account doğrular.
const SCRIPT = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
// Düğme çıkarsa ziyaretçiye basması için zaman kalmalı.
const TIMEOUT_MS = 2 * 60_000;

type Turnstile = {
  render: (box: HTMLElement, options: Record<string, unknown>) => string | undefined;
  remove: (id: string) => void;
};

let loading: Promise<Turnstile> | undefined;

// Sayfanın kendi betiği eklediği için güvenlik kuralı (strict-dynamic) bu betiğe izin verir.
function loadTurnstile() {
  loading ??= new Promise<Turnstile>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT;
    script.onload = () => {
      const { turnstile } = window as unknown as { turnstile?: Turnstile };
      if (turnstile) resolve(turnstile);
      else reject(new Error("turnstile_missing"));
    };
    script.onerror = () => reject(new Error("turnstile_unreachable"));
    document.head.append(script);
  }).catch((error) => {
    // Bir sonraki mesajda yeniden denenir.
    loading = undefined;
    throw error;
  });
  return loading;
}

export async function proveHuman(box: HTMLElement, siteKey: string): Promise<string> {
  const turnstile = await loadTurnstile();
  let id: string | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await new Promise<string>((resolve, reject) => {
      const fail = () => reject(new Error("turnstile_failed"));
      timer = setTimeout(fail, TIMEOUT_MS);
      id = turnstile.render(box, {
        sitekey: siteKey,
        appearance: "interaction-only",
        language: "tr",
        retry: "never",
        callback: resolve,
        "error-callback": () => {
          fail();
          return true; // Hatayı biz gösteriyoruz.
        },
        "timeout-callback": fail,
        "unsupported-callback": fail,
      });
    });
  } finally {
    clearTimeout(timer);
    if (id) turnstile.remove(id);
  }
}
