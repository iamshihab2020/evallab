"use client";

import {
  blur,
  ReducedMotionConfig,
  scale,
  spring,
  transition,
  useTempoTransition,
} from "@animate-ui/react/utils/motion";
import { Moon, Sun } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";

import { useHydrated } from "@/lib/use-hydrated";

const KEY = "evallab.theme";
type Theme = "dark" | "light";

function readStoredTheme(): Theme {
  try {
    return (localStorage.getItem(KEY) as Theme | null) ?? "dark";
  } catch {
    // No `window` during SSR, or storage blocked.
    return "dark";
  }
}

function applyTheme(theme: Theme) {
  const html = document.documentElement;
  html.classList.toggle("light", theme === "light");
  html.classList.toggle("dark", theme === "dark");
}

export function ThemeToggle() {
  const mounted = useHydrated();
  const [theme, setTheme] = useState<Theme>(readStoredTheme);

  // `mounted` is false for the hydration render, so the knob and icon render
  // as the server did ("dark") and the stored theme only applies afterwards.
  const shown: Theme = mounted ? theme : "dark";

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  function toggle() {
    const next: Theme = theme === "dark" ? "light" : "dark";
    setTheme(next);
    applyTheme(next);
    localStorage.setItem(KEY, next);
  }

  const glide = useTempoTransition(spring.thumb);
  const swap = useTempoTransition(transition.swap);

  return (
    <ReducedMotionConfig>
      <button
        type="button"
        role="switch"
        aria-checked={shown === "light"}
        onClick={toggle}
        aria-label="Light theme"
        className="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full border border-border bg-card transition-colors duration-200 hover:border-foreground/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {/* The knob glides to its side on a spring; the icon inside swaps in
            place through a light blur, so the two read as one change. */}
        <motion.span
          initial={false}
          animate={{ x: shown === "light" ? 20 : 0 }}
          transition={glide}
          className="absolute left-0.5 inline-flex h-5.5 w-5.5 items-center justify-center rounded-full bg-foreground text-background"
        >
          <AnimatePresence mode="popLayout" initial={false}>
            <motion.span
              key={shown}
              initial={{ opacity: 0, scale: scale.icon, filter: blur.icon }}
              animate={{
                opacity: 1,
                scale: 1,
                filter: "blur(0px)",
                transition: swap,
              }}
              exit={{
                opacity: 0,
                scale: scale.icon,
                filter: blur.icon,
                transition: swap,
              }}
              className="inline-flex"
            >
              {shown === "dark" ? (
                <Moon aria-hidden className="h-3 w-3" />
              ) : (
                <Sun aria-hidden className="h-3 w-3" />
              )}
            </motion.span>
          </AnimatePresence>
        </motion.span>
      </button>
    </ReducedMotionConfig>
  );
}

/** Inline script — sets the right class before React hydrates to avoid flash. */
export function ThemeNoFlashScript() {
  const code = `(function(){try{var t=localStorage.getItem('${KEY}');if(!t){t='dark';}document.documentElement.classList.toggle('light',t==='light');document.documentElement.classList.toggle('dark',t==='dark');}catch(e){document.documentElement.classList.add('dark');}})();`;
  return <script dangerouslySetInnerHTML={{ __html: code }} />;
}
