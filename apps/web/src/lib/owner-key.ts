import { useSyncExternalStore } from "react";

/**
 * The owner key, held for this browser tab only.
 *
 * It is typed into the "Owner sign-in" dialog and kept in sessionStorage, so it
 * is gone when the tab closes. It is never read from a NEXT_PUBLIC_* variable:
 * Next.js inlines those into the bundle, which would hand the key to every
 * visitor.
 */
const STORAGE_KEY = "evallab:owner-key";
const listeners = new Set<() => void>();

export function getOwnerKey(): string {
  if (typeof window === "undefined") return "";
  try {
    return window.sessionStorage.getItem(STORAGE_KEY) ?? "";
  } catch {
    // Storage can be blocked (private mode, strict settings): act as signed out.
    return "";
  }
}

export function setOwnerKey(key: string): void {
  try {
    if (key) window.sessionStorage.setItem(STORAGE_KEY, key);
    else window.sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Nothing to store into; the key simply will not persist.
  }
  listeners.forEach((notify) => notify());
}

function subscribe(notify: () => void): () => void {
  listeners.add(notify);
  return () => {
    listeners.delete(notify);
  };
}

/** The stored owner key, or "" when signed out (and always "" on the server). */
export function useOwnerKey(): string {
  return useSyncExternalStore(subscribe, getOwnerKey, () => "");
}
