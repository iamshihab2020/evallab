import { getOwnerKey } from "@/lib/owner-key";

const BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "";

/** Shown when the API refuses a request for want of the owner key. */
export const OWNER_KEY_NEEDED =
  "This is a read-only demo. Use Owner sign-in to make changes.";

export class ApiError extends Error {
  constructor(
    public status: number,
    public body: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function api<T = unknown>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const url = `${BASE_URL}${path}`;
  const headers = new Headers(init.headers);
  // Don't force JSON Content-Type for FormData uploads — fetch sets the
  // correct multipart boundary itself.
  const isFormData = init.body instanceof FormData;
  if (!headers.has("Content-Type") && init.body && !isFormData) {
    headers.set("Content-Type", "application/json");
  }
  // A key passed by the caller wins: the sign-in dialog tests a candidate key
  // before storing it.
  const ownerKey = getOwnerKey();
  if (ownerKey && !headers.has("X-API-Key")) {
    headers.set("X-API-Key", ownerKey);
  }

  const res = await fetch(url, { ...init, headers });
  if (!res.ok) {
    const body = await res.text();
    throw new ApiError(res.status, body, errorMessage(res, body));
  }

  const contentType = res.headers.get("Content-Type") ?? "";
  if (contentType.includes("application/json")) {
    return (await res.json()) as T;
  }
  return (await res.text()) as unknown as T;
}

/** FastAPI errors are {"detail": "..."}: show that sentence, not raw JSON. */
function errorMessage(res: Response, body: string): string {
  if (res.status === 401) return OWNER_KEY_NEEDED;
  try {
    const parsed = JSON.parse(body) as { detail?: unknown };
    if (typeof parsed.detail === "string") return parsed.detail;
    // A 422 lists each rejected field: "endpoint › base_url: Field required".
    if (Array.isArray(parsed.detail) && parsed.detail.length > 0) {
      return (parsed.detail as { loc?: unknown[]; msg?: string }[])
        .map((e) => {
          const where = (e.loc ?? []).filter((l) => l !== "body").join(" › ");
          return where
            ? `${where}: ${e.msg ?? "invalid"}`
            : (e.msg ?? "invalid");
        })
        .join("; ");
    }
  } catch {
    // Not JSON; fall through to the raw text.
  }
  return `${res.status} ${res.statusText}${body ? `: ${body}` : ""}`;
}

/**
 * True only for a real 404. A timeout, a 500 or a sleeping API is not "not
 * found", and saying so would send people away from a page that exists.
 */
export function isNotFound(err: unknown): boolean {
  return err instanceof ApiError && err.status === 404;
}

export function apiUrl(path: string): string {
  return `${BASE_URL}${path}`;
}
