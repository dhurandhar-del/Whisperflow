import type { Metadata, Viewport } from "next";
import "./globals.css";
import { AppNav } from "@/components/app-nav";
import { TopBar } from "@/components/top-bar";
import { LanguageProvider } from "@/components/i18n-provider";
import { getDisplay, getMe } from "@/lib/api-server";
import { getDictionary } from "@/lib/i18n";

export const metadata: Metadata = {
  title: "MediMantra",
  description: "A voice-first, multilingual medicine companion for older adults and their families.",
  applicationName: "MediMantra",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  // Pinch-zoom stays available; older users rely on it.
  maximumScale: 5,
  themeColor: "#0f766e",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const [me, display] = await Promise.all([getMe(), getDisplay()]);
  const t = getDictionary(display.lang);
  const role = me?.role ?? "new";

  return (
    <html
      lang={display.lang}
      data-text-size={display.textSize}
      data-reduced-motion={display.reducedMotion ? "true" : undefined}
      data-simplified={display.simplified ? "true" : undefined}
    >
      <body className="min-h-dvh bg-surface text-ink">
        <LanguageProvider language={display.lang}>
          <a
            href="#main"
            className="sr-only focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-50 focus:rounded-xl focus:bg-accent focus:px-5 focus:py-3 focus:text-accent-ink"
          >
            {t.nav.skip}
          </a>
          {/* Phone: content above a bottom tab bar (pb-nav). Desktop: the bar
              becomes a left sidebar, and globals.css shifts main across. */}
          <main id="main" className="w-full px-4 pt-4 pb-nav sm:px-5 md:px-8 lg:pt-10">
            <div className="mx-auto w-full max-w-screen-sm md:max-w-2xl lg:max-w-5xl">
              {me ? <TopBar role={role} t={t} /> : null}
              {children}
            </div>
          </main>
          {me ? <AppNav role={role} /> : null}
        </LanguageProvider>
      </body>
    </html>
  );
}
