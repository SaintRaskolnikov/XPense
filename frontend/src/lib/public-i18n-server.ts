import { headers } from "next/headers";
import { publicTranslationsForLanguage } from "@/lib/public-i18n";

export async function getPublicI18n() {
  const requestHeaders = await headers();
  return publicTranslationsForLanguage(requestHeaders.get("accept-language"));
}
