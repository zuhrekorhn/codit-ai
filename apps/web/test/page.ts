// jsdom sayfayı çizmediği için ekran boyutu ve kaydırmayla ilgili parçalar onda yok.
import { vi } from "vitest";

export function stubPage() {
  const seen = new Set<() => void>();
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      private readonly report: () => void;
      constructor(callback: (entries: { isIntersecting: boolean }[]) => void) {
        this.report = () => callback([{ isIntersecting: true }]);
      }
      observe() {
        seen.add(this.report);
      }
      disconnect() {
        seen.delete(this.report);
      }
    },
  );
  Element.prototype.scrollTo = () => {};
  Element.prototype.scrollIntoView = () => {};
  // İzlenen her şey ekrana girmiş gibi yapar.
  return { reachEnd: () => [...seen].forEach((report) => report()) };
}
