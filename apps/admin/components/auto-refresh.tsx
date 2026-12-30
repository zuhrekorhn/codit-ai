"use client";
// Sayfayı aralıklarla yeniler. Sekme arka plandayken istek gitmez.
import { useRouter } from "next/navigation";
import { useEffect } from "react";

const EVERY_MS = 5_000;

export function AutoRefresh({ everyMs = EVERY_MS }: { everyMs?: number }) {
  const router = useRouter();
  useEffect(() => {
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") router.refresh();
    }, everyMs);
    return () => clearInterval(timer);
  }, [router, everyMs]);
  return null;
}
