"use client";

import { useSyncExternalStore } from "react";

const noopSubscribe = () => () => {};

/**
 * `false` on the server and during the hydration render, `true` afterwards.
 *
 * Lets a component read browser-only state (localStorage, matchMedia) from a
 * lazy `useState` initializer without a hydration mismatch — and without the
 * `setState`-inside-`useEffect` pattern React 19 flags as a cascading render.
 */
export function useHydrated(): boolean {
  return useSyncExternalStore(
    noopSubscribe,
    () => true,
    () => false,
  );
}
