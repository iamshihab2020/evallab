"use client";

import { Menu, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { QuotaMeter } from "@/components/quota-meter";
import { ThemeToggle } from "@/components/theme-toggle";
import { cn } from "@/lib/utils";

const links = [
  { href: "/test-sets", label: "Test Sets" },
  { href: "/agents", label: "Agents" },
  { href: "/runs", label: "Runs" },
  { href: "/compare", label: "Compare" },
  { href: "/studies", label: "Studies" },
];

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

  // Lock body scroll when drawer is open
  useEffect(() => {
    if (open) {
      const prev = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      return () => {
        document.body.style.overflow = prev;
      };
    }
  }, [open]);

  return (
    <nav className="sticky top-0 z-30 border-b border-border/60 bg-background/80 backdrop-blur-md">
      <div className="container mx-auto flex h-14 items-center justify-between px-6 sm:px-10 lg:px-16">
        <Link href="/" className="flex items-center gap-2 group shrink-0">
          <span className="inline-block h-2 w-2 rounded-full bg-foreground" />
          <span className="text-sm font-medium tracking-tight">EvalLab</span>
        </Link>

        {/* Desktop links */}
        <div className="hidden md:flex items-center gap-1">
          {links.map((l) => {
            const isActive =
              pathname === l.href || pathname.startsWith(`${l.href}/`);
            return (
              <Link
                key={l.href}
                href={l.href}
                className={cn(
                  "px-3 py-1.5 rounded-md text-sm transition-colors",
                  isActive
                    ? "text-foreground bg-secondary"
                    : "text-muted-foreground hover:text-foreground hover:bg-secondary/60",
                )}
              >
                {l.label}
              </Link>
            );
          })}
        </div>

        {/* Right side */}
        <div className="flex items-center gap-2">
          <QuotaMeter />
          <button
            type="button"
            onClick={() =>
              window.dispatchEvent(new CustomEvent("evallab:tour-open"))
            }
            className="hidden md:inline-flex h-8 items-center gap-1.5 rounded-md border border-border px-3 text-xs text-muted-foreground hover:text-foreground hover:bg-secondary transition-colors"
          >
            <span className="h-1.5 w-1.5 rounded-full bg-foreground/60" />
            Take the tour
          </button>
          <ThemeToggle />
          <button
            type="button"
            onClick={() => setOpen(true)}
            aria-label="Open menu"
            className="md:hidden inline-flex h-9 w-9 items-center justify-center rounded-md text-foreground hover:bg-secondary transition-colors"
          >
            <Menu className="h-5 w-5" />
          </button>
        </div>
      </div>

      {/* Mobile drawer */}
      {open && (
        <>
          <div
            className="fixed inset-0 top-14 z-40 bg-background/70 backdrop-blur-sm md:hidden"
            onClick={() => setOpen(false)}
          />
          <div className="fixed inset-x-0 top-14 z-50 border-b border-border bg-background md:hidden animate-in slide-in-from-top-2 duration-200">
            <div className="container mx-auto px-6 sm:px-10 py-3 space-y-1">
              {links.map((l) => {
                const isActive =
                  pathname === l.href || pathname.startsWith(`${l.href}/`);
                return (
                  <Link
                    key={l.href}
                    href={l.href}
                    className={cn(
                      "flex items-center justify-between px-3 py-3 rounded-md text-sm transition-colors",
                      isActive
                        ? "bg-secondary text-foreground"
                        : "text-muted-foreground hover:bg-secondary/60 hover:text-foreground",
                    )}
                  >
                    <span>{l.label}</span>
                    <span className="text-xs font-mono opacity-60">↗</span>
                  </Link>
                );
              })}
              <div className="pt-2 mt-2 border-t border-border/60">
                <button
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    window.dispatchEvent(new CustomEvent("evallab:tour-open"));
                  }}
                  className="w-full flex items-center gap-2 px-3 py-3 rounded-md text-sm text-muted-foreground hover:bg-secondary/60 hover:text-foreground transition-colors"
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-foreground/60" />
                  Take the tour
                </button>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Close menu"
              className="absolute top-2 right-3 inline-flex h-9 w-9 items-center justify-center rounded-md text-muted-foreground hover:text-foreground"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </>
      )}
    </nav>
  );
}
