import { cookies } from "next/headers";
import { cache } from "react";

type CookieOptions = {
  path?: string;
  httpOnly?: boolean;
  secure?: boolean;
  sameSite?: "strict" | "lax" | "none";
  maxAge?: number;
};

export async function freshIncomingCookieHeader() {
  const cookieStore = await cookies();
  return cookieStore
    .getAll()
    .map((cookie) => `${cookie.name}=${cookie.value}`)
    .join("; ");
}

export const incomingCookieHeader = cache(freshIncomingCookieHeader);

export function getSetCookieHeaders(response: Response) {
  const headers = response.headers as Headers & { getSetCookie?: () => string[] };
  const setCookies = headers.getSetCookie?.();
  if (setCookies?.length) {
    return setCookies;
  }
  const combined = response.headers.get("set-cookie");
  if (!combined) {
    return [];
  }
  return combined.split(/,(?=\s*[^;,]+=)/g).map((value) => value.trim());
}

export async function storeBackendCookies(response: Response) {
  const setCookieHeaders = getSetCookieHeaders(response);
  if (!setCookieHeaders.length) {
    return;
  }

  const cookieStore = await cookies();
  for (const header of setCookieHeaders) {
    const [nameValue, ...attributes] = header.split(";").map((part) => part.trim());
    const separator = nameValue.indexOf("=");
    if (separator <= 0) {
      continue;
    }

    const name = nameValue.slice(0, separator);
    const value = nameValue.slice(separator + 1);
    const options: CookieOptions = { path: "/" };

    for (const attribute of attributes) {
      const [rawKey, rawValue] = attribute.split("=");
      const key = rawKey.toLowerCase();
      if (key === "path" && rawValue) {
        options.path = rawValue;
      } else if (key === "httponly") {
        options.httpOnly = true;
      } else if (key === "secure") {
        options.secure = true;
      } else if (key === "samesite" && rawValue) {
        const sameSite = rawValue.toLowerCase();
        if (sameSite === "strict" || sameSite === "lax" || sameSite === "none") {
          options.sameSite = sameSite;
        }
      } else if (key === "max-age" && rawValue) {
        const maxAge = Number.parseInt(rawValue, 10);
        if (Number.isFinite(maxAge)) {
          options.maxAge = maxAge;
        }
      }
    }

    cookieStore.set(name, value, options);
  }
}
