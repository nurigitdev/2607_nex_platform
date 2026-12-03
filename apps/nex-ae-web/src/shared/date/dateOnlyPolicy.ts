const ISO_DATE_ONLY = /^(\d{4})-(\d{2})-(\d{2})$/;
const KOREAN_DATE_ONLY = /^(\d{4})\/(\d{2})\/(\d{2})$/;

export function formatKoreanDateOnly(value: string | null | undefined): string {
  const normalized = normalizeIsoDateOnly(value);
  return normalized ? normalized.replaceAll("-", "/") : "";
}

export function parseKoreanDateOnly(value: string): string | null {
  const normalized = value.trim();
  if (!normalized) return "";
  const match = KOREAN_DATE_ONLY.exec(normalized) ?? ISO_DATE_ONLY.exec(normalized);
  if (!match) return null;
  const iso = `${match[1]}-${match[2]}-${match[3]}`;
  return isRealDate(iso) ? iso : null;
}

function normalizeIsoDateOnly(value: string | null | undefined): string | null {
  const normalized = String(value ?? "").slice(0, 10);
  return ISO_DATE_ONLY.test(normalized) && isRealDate(normalized) ? normalized : null;
}

function isRealDate(value: string): boolean {
  const match = ISO_DATE_ONLY.exec(value);
  if (!match) return false;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.getUTCFullYear() === year
    && date.getUTCMonth() === month - 1
    && date.getUTCDate() === day;
}
