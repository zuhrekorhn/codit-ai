import "@codit/ui/globals.css";

import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Codit AI",
  description: "Bütün yapay zekâ modelleri tek bir yerde.",
};

// Bütün sayfaların dış çerçevesi.
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="tr">
      <body className="antialiased">{children}</body>
    </html>
  );
}
