import { ApiError, OWNER_KEY_NEEDED } from "./api";
import { getOwnerKey } from "./owner-key";

const BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "";

export async function downloadFile(
  path: string,
  filename: string,
): Promise<void> {
  const headers = new Headers();
  const ownerKey = getOwnerKey();
  if (ownerKey) headers.set("X-API-Key", ownerKey);

  const res = await fetch(`${BASE_URL}${path}`, { headers });
  if (!res.ok) {
    const body = await res.text();
    throw new ApiError(
      res.status,
      body,
      res.status === 401
        ? OWNER_KEY_NEEDED
        : `${res.status} ${res.statusText}: ${body}`,
    );
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
