"use client";

import {
  ReducedMotionConfig,
  spring,
  transition,
  useTempoTransition,
} from "@animate-ui/react/utils/motion";
import { Menu, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { OwnerAccess } from "@/components/owner-access";
import { QuotaMeter } from "@/components/quota-meter";
import { ThemeToggle } from "@/components/theme-toggle";
import { cn } from "@/lib/utils";

const links = [
  { href: "/test-sets", label: "Test sets" },
  { href: "/agents", label: "Agents" },
  { href: "/runs", label: "Runs" },
  { href: "/swaps", label: "Swaps" },
  { href: "/compare", label: "Compare" },
  { href: "/studies", label: "Studies" },
];

function openTour() {
  window.dispatchEvent(new CustomEvent("evallab:tour-open"));
}

export function Nav() {
  const pathname = usePathname();

  // Remember which route the drawer was opened on. Navigating away changes
  // `pathname`, so the drawer closes by derivation — no route-change effect.
  const [openedOn, setOpenedOn] = useState<string | null>(null);

  // Clear the stale route during render, or coming back to it later would
  // spring the drawer open again.
  if (openedOn !== null && openedOn !== pathname) {
    setOpenedOn(null);
  }

  const open = openedOn === pathname;

  function setOpen(next: boolean) {
    setOpenedOn(next ? pathname : null);
  }

  // Lock body scroll when drawer is open, and let Escape close it.
  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpenedOn(null);
    }
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const glide = useTempoTransition(spring.selection);
  const unfold = useTempoTransition(transition.disclosure);
  const dim = useTempoTransition(transition.fade);

  const isActive = (href: string) =>
    pathname === href || pathname.startsWith(`${href}/`);

  return (
    <ReducedMotionConfig>
      <header className="sticky top-0 z-30 border-b border-border bg-background/85 backdrop-blur-md print:hidden">
        <div className="container mx-auto flex h-14 items-center justify-between gap-4 px-6 sm:px-10 lg:px-16">
          <Link
            href="/"
            className="flex shrink-0 items-center gap-2 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <LogoMark />
            <span className="font-display text-base">EvalLab</span>
          </Link>

          {/* Desktop links. One surface marks the current section and glides
              to the next one, so the eye follows where it went. */}
          <nav aria-label="Main" className="hidden items-center gap-1 md:flex">
            {links.map((l) => {
              const active = isActive(l.href);
              return (
                <Link
                  key={l.href}
                  href={l.href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "relative whitespace-nowrap rounded-md px-2 lg:px-3 py-1.5 text-sm transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    active
                      ? "text-foreground"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {active && (
                    <motion.span
                      layoutId="nav-current"
                      aria-hidden
                      transition={glide}
                      className="absolute inset-0 rounded-md bg-secondary"
                    />
                  )}
                  <span className="relative z-10">{l.label}</span>
                </Link>
              );
            })}
          </nav>

          <div className="flex items-center gap-2">
            <QuotaMeter />
            <OwnerAccess />
            <button
              type="button"
              onClick={openTour}
              className="hidden h-8 items-center whitespace-nowrap rounded-md border border-border px-3 text-xs text-muted-foreground transition-colors duration-200 hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:inline-flex"
            >
              Take the tour
            </button>
            <ThemeToggle />
            <button
              type="button"
              onClick={() => setOpen(!open)}
              aria-label={open ? "Close menu" : "Open menu"}
              aria-expanded={open}
              aria-controls="mobile-menu"
              className="inline-flex h-9 w-9 items-center justify-center rounded-md text-foreground transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:hidden"
            >
              {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {/* Mobile menu: unfolds under the bar and pushes nothing, the page
            behind it dims. It leaves the way it came. */}
        <AnimatePresence>
          {open && (
            <>
              <motion.div
                key="scrim"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1, transition: dim }}
                exit={{ opacity: 0, transition: dim }}
                // Absolute, not fixed: the bar's backdrop blur makes it the
                // containing block, so a fixed scrim would be clipped to it.
                className="absolute inset-x-0 top-14 z-40 h-dvh bg-background/70 backdrop-blur-sm md:hidden"
                onClick={() => setOpen(false)}
              />
              <motion.div
                key="menu"
                id="mobile-menu"
                initial={{ height: 0, opacity: 0 }}
                animate={{ height: "auto", opacity: 1, transition: unfold }}
                exit={{ height: 0, opacity: 0, transition: unfold }}
                className="absolute inset-x-0 top-14 z-50 overflow-hidden border-b border-border bg-background md:hidden"
              >
                <nav
                  aria-label="Main"
                  className="container mx-auto space-y-1 px-6 py-3 sm:px-10"
                >
                  {links.map((l) => (
                    <Link
                      key={l.href}
                      href={l.href}
                      aria-current={isActive(l.href) ? "page" : undefined}
                      className={cn(
                        "flex items-center rounded-md px-3 py-3 text-sm transition-colors",
                        isActive(l.href)
                          ? "bg-secondary text-foreground"
                          : "text-muted-foreground hover:bg-secondary/60 hover:text-foreground",
                      )}
                    >
                      {l.label}
                    </Link>
                  ))}
                  <div className="mt-2 border-t border-border pt-2">
                    <button
                      type="button"
                      onClick={() => {
                        setOpen(false);
                        openTour();
                      }}
                      className="flex w-full items-center rounded-md px-3 py-3 text-sm text-muted-foreground transition-colors hover:bg-secondary/60 hover:text-foreground"
                    >
                      Take the tour
                    </button>
                  </div>
                </nav>
              </motion.div>
            </>
          )}
        </AnimatePresence>
      </header>
    </ReducedMotionConfig>
  );
}

/**
 * The mark: a point estimate with its interval, the thing the app exists to
 * report.
 */
function LogoMark() {
  return (
    <svg
      aria-hidden
      viewBox="0 0 20 20"
      className="h-5 w-5 text-foreground"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
    >
      <path d="M2.5 10h15M2.5 7v6M17.5 7v6" />
      <circle cx="11.5" cy="10" r="2.6" className="fill-accent stroke-none" />
    </svg>
  );
}
