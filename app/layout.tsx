import type { Metadata, Viewport } from "next";
import { Atkinson_Hyperlegible, Sora } from "next/font/google";
import "./globals.css";
import { AppNav } from "@/components/app-nav";
import { TopBar } from "@/components/top-bar";
import { AmbientOrbs } from "@/components/brand";
import { LanguageProvider } from "@/components/i18n-provider";
import { VoiceProvider } from "@/components/voice/voice-sheet";
import { getDisplay, getMe } from "@/lib/api-server";
import { getDictionary } from "@/lib/i18n";

// Atkinson Hyperlegible for reading (designed for low vision); Sora for titles.
// Self-hosted at build time, so pages make no request to Google.
const atkinson = Atkinson_Hyperlegible({ subsets: ["latin"], weight: ["400", "700"], variable: "--font-atkinson", display: "swap" });
const sora = Sora({ subsets: ["latin"], weight: ["500", "600", "700"], variable: "--font-sora", display: "swap" });

export const metadata: Metadata = {
  title: "MediMantra",
  description: "Your medicines, notes and family — just ask. A voice-first medicine companion in English, Hindi and Telugu.",
  applicationName: "MediMantra",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  // Pinch-zoom stays available; older users rely on it.
  maximumScale: 5,
  themeColor: "#FFF8FA",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const [me, display] = await Promise.all([getMe(), getDisplay()]);
  const t = getDictionary(display.lang);
  const role = me?.role ?? "new";
  const name = me?.provider?.display_name ?? me?.profile?.display_name ?? me?.account.display_name ?? "";

  return (
    <html
      lang={display.lang}
      data-theme="light"
      className={`${atkinson.variable} ${sora.variable}`}
      data-text-size={display.textSize}
      data-reduced-motion={display.reducedMotion ? "true" : undefined}
      data-simplified={display.simplified ? "true" : undefined}
    >
      <body className="relative min-h-dvh bg-page text-ink">
        <LanguageProvider language={display.lang}>
          <a
            href="#main"
            className="sr-only focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-50 focus:rounded-full focus:bg-accent focus:px-5 focus:py-3 focus:text-accent-ink"
          >
            {t.nav.skip}
          </a>
          <AmbientOrbs />
          <VoiceProvider enabled={role === "patient"}>
            {me ? <TopBar role={role} name={name} t={t} /> : null}
            <main id="main" className="relative z-[1] mx-auto w-full max-w-[1200px] px-4 pt-6 pb-nav md:px-10 md:pt-9">
              {children}
            </main>
            {me ? <AppNav role={role} /> : null}
          </VoiceProvider>
        </LanguageProvider>
      </body>
    </html>
  );
}
