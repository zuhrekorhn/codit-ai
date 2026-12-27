// Kalan kredi. Kenar çubuğu da uyarı da buradan okur.
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { type Credits, loadCredits } from "./credits";

type Value = {
  // Henüz okunmadıysa, okunamadıysa ya da ziyaretçi misafirse null.
  credits: Credits | null;
  refresh: () => Promise<void>;
  // Cevap bitince kredi hemen değil, olay billing'e ulaşınca düşer.
  refreshSoon: () => void;
};

const SETTLE_MS = 1500;

const CreditsContext = createContext<Value>({
  credits: null,
  refresh: async () => {},
  refreshSoon: () => {},
});

export function CreditsProvider({
  workspaceId,
  children,
}: {
  workspaceId: string;
  children: ReactNode;
}) {
  const [credits, setCredits] = useState<Credits | null>(null);
  const lastRead = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  const refresh = useCallback(async () => {
    const read = ++lastRead.current;
    const next = await loadCredits(workspaceId);
    // Geç gelen eski cevap yenisinin yerine geçmez.
    if (read === lastRead.current) setCredits(next);
  }, [workspaceId]);

  const refreshSoon = useCallback(() => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => void refresh(), SETTLE_MS);
  }, [refresh]);

  useEffect(() => {
    // Sayfa krediyi beklemeden açılır, sayı sonradan gelir.
    void refresh();
    // Boşta kalan sekmede oran ya da bakiye eskimiş olabilir, kişi dönünce yeniden okunur.
    const onReturn = () => document.visibilityState === "visible" && void refresh();
    document.addEventListener("visibilitychange", onReturn);
    return () => {
      clearTimeout(timer.current);
      document.removeEventListener("visibilitychange", onReturn);
    };
  }, [refresh]);

  const value = useMemo(() => ({ credits, refresh, refreshSoon }), [credits, refresh, refreshSoon]);
  return <CreditsContext value={value}>{children}</CreditsContext>;
}

export function useCredits() {
  return useContext(CreditsContext);
}
