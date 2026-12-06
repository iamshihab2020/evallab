"use client";

import { useQueryClient } from "@tanstack/react-query";
import { KeyRound, Lock } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError } from "@/lib/api";
import { setOwnerKey } from "@/lib/owner-key";
import { useAccess } from "@/lib/use-access";

const pill =
  "inline-flex h-8 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border border-border px-3 text-xs text-muted-foreground transition-colors duration-200 hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

/**
 * Nav control for the hosted demo. Visitors see "Read-only demo"; the owner
 * signs in with the key and can then change things. Renders nothing when the
 * API has no key configured (local dev).
 */
export function OwnerAccess() {
  const { authRequired, signedIn } = useAccess();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [candidate, setCandidate] = useState("");
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!authRequired) return null;

  function close() {
    setOpen(false);
    setCandidate("");
    setError(null);
  }

  async function signIn(event: React.FormEvent) {
    event.preventDefault();
    const key = candidate.trim();
    if (!key) return;
    setChecking(true);
    setError(null);
    try {
      // Test the key before keeping it, so a typo is caught here and not on
      // the first save.
      await api("/api/v1/auth/check", {
        method: "POST",
        headers: { "X-API-Key": key },
      });
      setOwnerKey(key);
      await queryClient.invalidateQueries();
      toast.success("Signed in as owner for this tab.");
      close();
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 401
          ? "That key was not accepted."
          : "Could not reach the API. Try again in a moment.",
      );
    } finally {
      setChecking(false);
    }
  }

  function signOut() {
    setOwnerKey("");
    void queryClient.invalidateQueries();
    toast.success("Signed out. The app is read-only again.");
  }

  if (signedIn) {
    return (
      <button type="button" onClick={signOut} className={pill}>
        <KeyRound aria-hidden className="h-3.5 w-3.5" />
        <span className="hidden xl:inline">Owner ·</span> Sign out
      </button>
    );
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className={pill}
        title="Read-only demo. Changes need the owner key"
        aria-label="Read-only demo. Owner sign-in"
      >
        <Lock aria-hidden className="h-3.5 w-3.5" />
        <span className="hidden xl:inline">Read-only demo ·</span>
        <span className="hidden lg:inline">Owner sign-in</span>
      </button>

      <Dialog
        open={open}
        onOpenChange={(next) => (next ? setOpen(true) : close())}
      >
        <DialogContent>
          <form onSubmit={signIn} className="grid gap-4">
            <DialogHeader>
              <DialogTitle>Owner sign-in</DialogTitle>
              <DialogDescription>
                Anyone can browse this demo. Starting runs, editing and deleting
                need the owner key. It is kept for this tab only and is cleared
                when the tab closes.
              </DialogDescription>
            </DialogHeader>
            <div className="grid gap-2">
              <Label htmlFor="owner-key">Owner key</Label>
              <Input
                id="owner-key"
                type="password"
                autoComplete="off"
                value={candidate}
                onChange={(e) => setCandidate(e.target.value)}
                aria-invalid={error ? true : undefined}
                aria-describedby={error ? "owner-key-error" : undefined}
              />
              {error && (
                <p
                  id="owner-key-error"
                  role="alert"
                  className="text-xs text-destructive"
                >
                  {error}
                </p>
              )}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={close}>
                Cancel
              </Button>
              <Button type="submit" disabled={checking || !candidate.trim()}>
                {checking ? "Checking…" : "Sign in"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
