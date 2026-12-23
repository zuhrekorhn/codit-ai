// Testlerde next/navigation'ın yerine geçer. Next gibi pushState ve replaceState'i de izler.
import { useSyncExternalStore } from "react";
import { vi } from "vitest";

const listeners = new Set<() => void>();
const notify = () => listeners.forEach((listener) => listener());

for (const name of ["pushState", "replaceState"] as const) {
  const original = window.history[name].bind(window.history);
  window.history[name] = (...args) => {
    original(...args);
    notify();
  };
}
window.addEventListener("popstate", notify);

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

export function usePathname() {
  return useSyncExternalStore(subscribe, () => location.pathname);
}

export function useSearchParams() {
  return new URLSearchParams(useSyncExternalStore(subscribe, () => location.search));
}

// Sayfayı sunucudan yeniden okutan çağrı.
export const refresh = vi.fn();
const router = { refresh };

export function useRouter() {
  return router;
}
