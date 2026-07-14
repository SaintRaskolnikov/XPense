export type TranslationMap = Record<string, string | undefined>;

export function translate(translations: TranslationMap | undefined, key: string, fallback: string) {
  const value = translations?.[key];
  return value && value.trim() ? value : fallback;
}

export function formatTranslation(
  translations: TranslationMap | undefined,
  key: string,
  fallback: string,
  values: Record<string, string | number> = {},
) {
  return translate(translations, key, fallback).replace(/\{(\w+)\}/g, (_match, name: string) =>
    String(values[name] ?? `{${name}}`),
  );
}
