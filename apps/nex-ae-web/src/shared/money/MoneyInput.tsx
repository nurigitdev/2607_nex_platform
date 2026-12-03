import { useEffect, useMemo, useState } from "react";

import { Input, Select } from "../../design-system/components";
import {
  SUPPORTED_MONEY_CURRENCIES,
  canonicalizeStoredMoney,
  formatMoneyNumber,
  moneyFractionDigits,
  validateMoneyInput,
  type MoneyCurrency,
} from "./moneyPolicy";
import styles from "./MoneyInput.module.css";

export interface MoneyInputProps {
  readonly label: string;
  readonly value: string;
  readonly currencyCode: string;
  readonly onValueChange: (value: string) => void;
  readonly onCurrencyChange?: (currency: MoneyCurrency) => void;
  readonly allowNegative?: boolean;
  readonly required?: boolean;
  readonly disabled?: boolean;
  readonly showHint?: boolean;
  readonly showCurrencyInLabel?: boolean;
}

export function MoneyInput({
  label,
  value,
  currencyCode,
  onValueChange,
  onCurrencyChange,
  allowNegative = false,
  required = false,
  disabled = false,
  showHint = true,
  showCurrencyInLabel = true,
}: MoneyInputProps) {
  const currency = currencyCode.toUpperCase();
  const externalValue = canonicalizeStoredMoney(value, currency) ?? value;
  const [draft, setDraft] = useState(externalValue);
  const [focused, setFocused] = useState(false);
  const validation = useMemo(
    () => validateMoneyInput(draft, currency, { allowNegative }),
    [allowNegative, currency, draft],
  );

  useEffect(() => setDraft(externalValue), [externalValue]);

  const visibleValue = focused || validation.status === "INVALID"
    ? draft
    : formatMoneyNumber(draft, currency);
  const digits = moneyFractionDigits(currency);
  const hint = digits === null
    ? "지원 통화를 선택해 주세요."
    : `${currency} · 소수점 ${digits}자리 · 전송값은 구분자 없는 decimal string입니다.`;

  return <div className={`${styles.field} ${onCurrencyChange ? "" : styles.fixed}`}>
    <Input
      label={onCurrencyChange || !showCurrencyInLabel ? label : `${label} (${currency})`}
      aria-label={label}
      value={visibleValue}
      inputMode="decimal"
      autoComplete="off"
      className={styles.amount}
      required={required}
      disabled={disabled}
      hint={showHint ? hint : undefined}
      error={validation.error ?? undefined}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
      onChange={event => {
        const nextDraft = event.target.value;
        setDraft(nextDraft);
        const next = validateMoneyInput(nextDraft, currency, { allowNegative });
        if (next.status !== "INVALID") onValueChange(next.amount);
      }}
    />
    {onCurrencyChange ? <Select
      label="통화"
      value={currency}
      required={required}
      disabled={disabled}
      onChange={event => onCurrencyChange(event.target.value as MoneyCurrency)}
    >
      {SUPPORTED_MONEY_CURRENCIES.map(code => <option key={code} value={code}>{code}</option>)}
    </Select> : null}
  </div>;
}
