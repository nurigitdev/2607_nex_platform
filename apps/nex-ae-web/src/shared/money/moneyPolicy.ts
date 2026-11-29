export const SUPPORTED_MONEY_CURRENCIES = ["KRW", "USD", "JPY", "CNY", "VND"] as const;

export type MoneyCurrency = (typeof SUPPORTED_MONEY_CURRENCIES)[number];
export type MoneyInputStatus = "EMPTY" | "VALID" | "INVALID";

export interface MoneyValidationResult {
  readonly status: MoneyInputStatus;
  readonly amount: string;
  readonly error: string | null;
}

const FRACTION_DIGITS: Readonly<Record<MoneyCurrency, number>> = {
  KRW: 0,
  USD: 2,
  JPY: 0,
  CNY: 2,
  VND: 0,
};

export function isMoneyCurrency(value: string): value is MoneyCurrency {
  return SUPPORTED_MONEY_CURRENCIES.includes(value.toUpperCase() as MoneyCurrency);
}

export function moneyFractionDigits(currency: string): number | null {
  const normalized = currency.toUpperCase();
  return isMoneyCurrency(normalized) ? FRACTION_DIGITS[normalized] : null;
}

export function validateMoneyInput(
  rawValue: string,
  currency: string,
  options: { readonly allowNegative?: boolean } = {},
): MoneyValidationResult {
  const digits = moneyFractionDigits(currency);
  if (digits === null) return invalid(rawValue, "지원하지 않는 통화입니다.");

  const compact = rawValue.trim().replaceAll(",", "").replaceAll(/\s/g, "");
  if (compact === "") return { status: "EMPTY", amount: "", error: null };
  if (!/^-?\d+(?:\.\d*)?$/.test(compact)) {
    return invalid(rawValue, "숫자와 소수점만 입력할 수 있습니다.");
  }
  if (compact.startsWith("-") && !options.allowNegative) {
    return invalid(rawValue, "이 금액은 음수로 입력할 수 없습니다.");
  }

  const unsigned = compact.startsWith("-") ? compact.slice(1) : compact;
  const [integerPart, fractionPart = ""] = unsigned.split(".");
  if (fractionPart.length > digits) {
    return invalid(rawValue, `${currency.toUpperCase()}는 소수점 ${digits}자리까지 입력할 수 있습니다.`);
  }
  const integer = integerPart.replace(/^0+(?=\d)/, "") || "0";
  const sign = compact.startsWith("-") && !isZero(integer, fractionPart) ? "-" : "";
  const amount = fractionPart ? `${sign}${integer}.${fractionPart}` : `${sign}${integer}`;
  return { status: "VALID", amount, error: null };
}

export function canonicalizeStoredMoney(value: string, currency: string): string | null {
  const digits = moneyFractionDigits(currency);
  if (digits === null) return null;
  const compact = value.trim().replaceAll(",", "");
  if (!/^-?\d+(?:\.\d+)?$/.test(compact)) return null;
  const [integer, fraction = ""] = compact.split(".");
  const acceptedFraction = fraction.length > digits
    ? fraction.slice(digits).split("").every(character => character === "0")
      ? fraction.slice(0, digits)
      : null
    : fraction;
  if (acceptedFraction === null) return null;
  return validateMoneyInput(
    acceptedFraction ? `${integer}.${acceptedFraction}` : integer,
    currency,
    { allowNegative: true },
  ).amount;
}

export function formatMoney(value: string, currency: string): string {
  const code = currency.toUpperCase();
  const digits = moneyFractionDigits(code);
  const canonical = canonicalizeStoredMoney(value, code);
  if (digits === null || canonical === null) return `${code} ${value}`.trim();
  return `${code} ${formatCanonicalAmount(canonical, digits)}`;
}

export function formatMoneyNumber(value: string, currency: string): string {
  const digits = moneyFractionDigits(currency);
  const canonical = canonicalizeStoredMoney(value, currency);
  return digits === null || canonical === null ? value : formatCanonicalAmount(canonical, digits);
}

export function sumMoneyValues(values: readonly string[], currency: string): string | null {
  const digits = moneyFractionDigits(currency);
  if (digits === null) return null;
  let total = 0n;
  for (const value of values) {
    const canonical = canonicalizeStoredMoney(value || "0", currency);
    if (canonical === null) return null;
    total += toMinorUnits(canonical, digits);
  }
  return fromMinorUnits(total, digits);
}

function formatCanonicalAmount(value: string, digits: number): string {
  const negative = value.startsWith("-");
  const unsigned = negative ? value.slice(1) : value;
  const [integer, fraction = ""] = unsigned.split(".");
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const fixed = digits ? `${grouped}.${fraction.padEnd(digits, "0")}` : grouped;
  return negative ? `-${fixed}` : fixed;
}

function toMinorUnits(value: string, digits: number): bigint {
  const negative = value.startsWith("-");
  const unsigned = negative ? value.slice(1) : value;
  const [integer, fraction = ""] = unsigned.split(".");
  const units = BigInt(`${integer}${fraction.padEnd(digits, "0")}` || "0");
  return negative ? -units : units;
}

function fromMinorUnits(value: bigint, digits: number): string {
  const negative = value < 0n;
  const raw = (negative ? -value : value).toString().padStart(digits + 1, "0");
  const integer = digits ? raw.slice(0, -digits) : raw;
  const fraction = digits ? raw.slice(-digits) : "";
  return `${negative ? "-" : ""}${integer}${fraction ? `.${fraction}` : ""}`;
}

function isZero(integer: string, fraction: string): boolean {
  return [...integer, ...fraction].every(character => character === "0");
}

function invalid(amount: string, error: string): MoneyValidationResult {
  return { status: "INVALID", amount, error };
}
