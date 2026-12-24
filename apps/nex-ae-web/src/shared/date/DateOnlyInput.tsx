import { useEffect, useState } from "react";

import { Input } from "../../design-system/components";
import { formatKoreanDateOnly, parseKoreanDateOnly } from "./dateOnlyPolicy";

export function DateOnlyInput({
  label,
  value,
  onValueChange,
  required = false,
  disabled = false,
  onValidityChange,
}: {
  readonly label: string;
  readonly value: string;
  readonly onValueChange: (isoDate: string) => void;
  readonly required?: boolean;
  readonly disabled?: boolean;
  readonly onValidityChange?: (valid: boolean) => void;
}) {
  const [draft, setDraft] = useState(() => formatKoreanDateOnly(value));
  const parsed = parseKoreanDateOnly(draft);

  useEffect(() => setDraft(formatKoreanDateOnly(value)), [value]);

  return <Input
    label={label}
    value={draft}
    placeholder="YYYY/MM/DD"
    inputMode="numeric"
    autoComplete="off"
    required={required}
    disabled={disabled}
    error={parsed === null ? "YYYY/MM/DD 형식의 유효한 날짜를 입력해 주세요." : undefined}
    onBlur={() => {
      if (parsed !== null) setDraft(formatKoreanDateOnly(parsed));
    }}
    onChange={event => {
      const next = event.target.value;
      setDraft(next);
      const nextParsed = parseKoreanDateOnly(next);
      onValidityChange?.(nextParsed !== null && (!required || nextParsed !== ""));
      if (nextParsed !== null) onValueChange(nextParsed);
    }}
  />;
}
