export function localeForLanguage(language?: string | null) {
  return language === "pt" ? "pt-PT" : "en";
}

export function money(value: string | number, language?: string | null) {
  const number = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(number)) {
    return String(value);
  }
  return new Intl.NumberFormat(localeForLanguage(language), { style: "currency", currency: "EUR" }).format(number);
}

export function shortDate(value: string | null | undefined, language?: string | null) {
  if (!value) {
    return "";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value.slice(0, 10);
  }
  return new Intl.DateTimeFormat(localeForLanguage(language), { month: "short", day: "numeric", year: "numeric" }).format(date);
}
