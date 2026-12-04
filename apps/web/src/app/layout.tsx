import type { Metadata } from "next";
import { IBM_Plex_Mono, IBM_Plex_Sans, IBM_Plex_Serif } from "next/font/google";

import { MotionProvider } from "@/components/motion-provider";
import { Nav } from "@/components/nav";
import { QueryProvider } from "@/components/query-provider";
import { ThemeNoFlashScript } from "@/components/theme-toggle";
import { Tour } from "@/components/tour";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { WakeUpBanner } from "@/components/wake-up-banner";

import "./globals.css";

// One superfamily in three cuts: the sans for the interface, the mono for
// measured values, the serif for titles and stated findings.
const plexSans = IBM_Plex_Sans({
  variable: "--font-plex-sans",
  subsets: ["latin"],
  weight: ["400", "500", "600"],
});
const plexMono = IBM_Plex_Mono({
  variable: "--font-plex-mono",
  subsets: ["latin"],
  weight: ["400", "500"],
});
const plexSerif = IBM_Plex_Serif({
  variable: "--font-plex-serif",
  subsets: ["latin"],
  weight: ["400", "500"],
});

export const metadata: Metadata = {
  title: "EvalLab — measure what your prompts actually do",
  description:
    "LLM evaluation that tests prompt differences for noise and measures the LLM judge against human scores.",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html
      lang="en"
      className={`${plexSans.variable} ${plexMono.variable} ${plexSerif.variable} dark h-full antialiased`}
      suppressHydrationWarning
    >
      <head>
        <ThemeNoFlashScript />
      </head>
      <body className="min-h-full flex flex-col bg-background text-foreground font-sans">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-primary focus:px-3 focus:py-2 focus:text-sm focus:text-primary-foreground"
        >
          Skip to content
        </a>
        <MotionProvider>
          <QueryProvider>
            <TooltipProvider delayDuration={150}>
              <WakeUpBanner />
              <Nav />
              <main
                id="main"
                className="container mx-auto flex-1 px-6 sm:px-10 lg:px-16 py-10"
              >
                {children}
              </main>
              <footer className="mt-16 border-t border-border py-5 text-xs text-muted-foreground">
                <div className="container mx-auto flex flex-wrap items-center justify-between gap-2 px-6 sm:px-10 lg:px-16">
                  <span>EvalLab, a research prototype for LLM evaluation</span>
                  <span>Sheikh Shihab Hossain</span>
                </div>
              </footer>
              <Tour />
              <Toaster />
            </TooltipProvider>
          </QueryProvider>
        </MotionProvider>
      </body>
    </html>
  );
}
