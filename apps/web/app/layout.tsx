import "@codit/ui/globals.css";

import type { Metadata } from "next";
import { connection } from "next/server";

export const metadata: Metadata = {
  title: "Codit AI",
  description: "Bütün yapay zekâ modelleri tek bir yerde.",
};

// Bütün sayfaların dış çerçevesi.
export default async function RootLayout({ children }: LayoutProps<"/">) {
  // Bütün sayfalar istek gelince üretilir. Derlenirken üretilen sayfada o isteğin nonce'u
  // olmaz ve tarayıcı sayfanın betiklerini engeller (lib/content-security-policy.ts).
  await connection();
  return (
    <html lang="tr">
      <body className="antialiased">{children}</body>
    </html>
  );
}
