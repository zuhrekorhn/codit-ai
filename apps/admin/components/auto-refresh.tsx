"use client";

// Süren iş varken sayfayı aralıklarla yeniler. Sekme arka plandayken istek gitmez.
import { useRouter } from "next/navigation";
import { useEffect } from "react";

const EVERY_MS = 5_000;

export function AutoRefresh() {
  const router = useRouter();
  useEffect(() => {
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") router.refresh();
    }, EVERY_MS);
    return () => clearInterval(timer);
  }, [router]);
  return null;
}
