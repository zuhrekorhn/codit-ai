// Sohbette yapılan ve sunucuya kaydedilen bir seçim: model ya da web araması.
import { useRef, useState } from "react";

// save hata kodunu döner, başarılıysa null. save null ise sohbet henüz açılmamıştır, seçim ilk
// soruyla birlikte gider.
export function useSavedChoice<Value>(
  first: Value,
  save: ((next: Value) => Promise<string | null>) | null,
) {
  const [value, setValue] = useState(first);
  const [failedCode, setFailedCode] = useState<string | null>(null);
  // Sunucudaki seçim. Kaydedilemeyen seçim buna geri döner.
  const saved = useRef(first);
  const lastSave = useRef<Promise<unknown>>(Promise.resolve());

  async function choose(next: Value) {
    setValue(() => next);
    setFailedCode(null);
    if (!save) {
      saved.current = next;
      return;
    }
    // Kayıtlar sırayla gider, yoksa arka arkaya yapılan iki seçimden ilki sonuncu olabilirdi.
    const saving = lastSave.current.then(() => save(next));
    lastSave.current = saving;
    const code = await saving;
    if (!code) saved.current = next;
    else if (lastSave.current === saving) {
      setValue(() => saved.current);
      setFailedCode(code);
    }
  }

  // Soru, yeni seçim kaydedilmeden gitseydi eski seçimle cevaplanırdı.
  function whenSaved() {
    return lastSave.current;
  }

  return { value, failedCode, choose, whenSaved };
}
