import "@codit/ui/globals.css";

import type { Metadata } from "next";
import { connection } from "next/server";

export const metadata: Metadata = {
  title: "Codit AI yönetim paneli",
  // Arama motorları paneli listelemesin.
  robots: { index: false, follow: false },
};

// Bütün sayfaların dış çerçevesi.
export default async function RootLayout({ children }: LayoutProps<"/">) {
  // Bütün sayfalar istek gelince üretilir. Derlenirken üretilen sayfada o isteğin nonce'u
  // olmaz ve tarayıcı sayfanın betiklerini engeller (packages/bff).
  await connection();
  return (
    <html lang="tr">
      <body className="antialiased">{children}</body>
    </html>
  );
}
