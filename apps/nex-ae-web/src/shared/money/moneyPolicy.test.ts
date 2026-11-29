import { describe, expect, it } from "vitest";

import {
  canonicalizeStoredMoney,
  formatMoney,
  sumMoneyValues,
  validateMoneyInput,
} from "./moneyPolicy";

describe("five-currency money policy", () => {
  it.each([
    ["KRW", "1234567", "KRW 1,234,567"],
    ["USD", "1234.5", "USD 1,234.50"],
    ["JPY", "001234", "JPY 1,234"],
    ["CNY", "1234", "CNY 1,234.00"],
    ["VND", "1234567", "VND 1,234,567"],
  ])("formats %s without floating-point conversion", (currency, value, expected) => {
    expect(formatMoney(value, currency)).toBe(expected);
  });

  it("normalizes grouped paste and preserves large decimal strings", () => {
    expect(validateMoneyInput(" 9,007,199,254,740,993.50 ", "USD")).toEqual({
      status: "VALID",
      amount: "9007199254740993.50",
      error: null,
    });
    expect(formatMoney("9007199254740993.5", "USD")).toBe("USD 9,007,199,254,740,993.50");
  });

  it("distinguishes empty, zero, negative, malformed, and excessive fractions", () => {
    expect(validateMoneyInput("", "KRW").status).toBe("EMPTY");
    expect(validateMoneyInput("-0.00", "USD", { allowNegative: true }).amount).toBe("0.00");
    expect(validateMoneyInput("-1.00", "USD").status).toBe("INVALID");
    expect(validateMoneyInput("1e3", "USD").status).toBe("INVALID");
    expect(validateMoneyInput("1.1", "KRW").status).toBe("INVALID");
    expect(validateMoneyInput("1.234", "CNY").status).toBe("INVALID");
  });

  it("adapts persisted trailing zero precision without rounding non-zero values", () => {
    expect(canonicalizeStoredMoney("100.0000", "KRW")).toBe("100");
    expect(canonicalizeStoredMoney("100.2500", "USD")).toBe("100.25");
    expect(canonicalizeStoredMoney("100.2501", "USD")).toBeNull();
  });

  it("sums voucher lines with exact minor units", () => {
    expect(sumMoneyValues(["9007199254740993.25", "0.75"], "USD")).toBe("9007199254740994.00");
    expect(sumMoneyValues(["1.001"], "USD")).toBeNull();
  });
});
