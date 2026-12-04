"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { useOwnerKey } from "@/lib/owner-key";

type Health = {
  status: string;
  auth_required?: boolean;
  public_read?: boolean;
  custom_endpoints?: boolean;
  private_endpoints?: boolean;
};

export type Access = {
  /** The API has an owner key configured. False in local dev. */
  authRequired: boolean;
  /** Visitors may read without a key. */
  publicRead: boolean;
  /** An owner key is stored for this tab. */
  signedIn: boolean;
  /** Writes will be refused: a key is required and none is stored. */
  readOnly: boolean;
  /** A run may call its agent at an OpenAI-compatible address outside Groq. */
  customEndpoints: boolean;
  /** That address may be http or private, such as a local Ollama server. */
  privateEndpoints: boolean;
};

/** What this visitor may do, from the API's health answer and the stored key. */
export function useAccess(): Access {
  const key = useOwnerKey();
  const { data } = useQuery({
    queryKey: ["health", "access"],
    queryFn: () => api<Health>("/api/v1/health"),
    staleTime: 5 * 60_000,
    retry: 0,
  });

  const authRequired = data?.auth_required ?? false;
  const signedIn = key !== "";
  return {
    authRequired,
    publicRead: data?.public_read ?? false,
    signedIn,
    readOnly: authRequired && !signedIn,
    customEndpoints: data?.custom_endpoints ?? false,
    privateEndpoints: data?.private_endpoints ?? false,
  };
}
