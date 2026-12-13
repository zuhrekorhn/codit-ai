// Cevaptaki kod bloğu: dilin adı, kopyalama düğmesi ve renkli kod.
import { Check, Copy } from "lucide-react";
import { isValidElement, type ReactNode, useEffect, useRef, useState } from "react";

import { Button } from "@codit/ui/components/button";

const LABELS = { idle: "Kopyala", copied: "Kopyalandı", failed: "Kopyalanamadı" };
const LABEL_MS = 2000;

export function CodeBlock({ children }: { children: ReactNode }) {
  const preRef = useRef<HTMLPreElement>(null);
  const [state, setState] = useState<keyof typeof LABELS>("idle");

  useEffect(() => {
    if (state === "idle") return;
    const timer = setTimeout(() => setState("idle"), LABEL_MS);
    return () => clearTimeout(timer);
  }, [state]);

  async function copy() {
    try {
      // Markdown kodun sonuna bir satır sonu ekler, o kopyalanmaz.
      await navigator.clipboard.writeText(preRef.current!.textContent.replace(/\n$/, ""));
      setState("copied");
    } catch {
      setState("failed");
    }
  }

  return (
    <div className="overflow-hidden rounded-lg border">
      <div className="flex items-center justify-between bg-muted py-1 pr-1 pl-4 text-xs text-muted-foreground">
        <span>{languageOf(children) ?? "kod"}</span>
        <Button
          variant="ghost"
          size="sm"
          className="text-xs font-normal"
          onClick={() => void copy()}
        >
          {state === "copied" ? <Check /> : <Copy />}
          {LABELS[state]}
        </Button>
      </div>
      {/* Uzun satır sayfayı değil, bu kutuyu kaydırır. */}
      <pre ref={preRef} tabIndex={0} className="overflow-x-auto p-4 font-mono text-sm leading-6">
        {children}
      </pre>
    </div>
  );
}

// Dil, kodun sınıfında durur: "hljs language-js".
function languageOf(children: ReactNode) {
  if (!isValidElement<{ className?: string }>(children)) return undefined;
  return /language-(\S+)/.exec(children.props.className ?? "")?.[1];
}
