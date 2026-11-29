import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { MoneyInput } from "./MoneyInput";

describe("MoneyInput", () => {
  it("emits canonical decimal strings for locale paste", () => {
    const onValueChange = vi.fn();
    render(<MoneyInput label="금액" value="" currencyCode="USD" onValueChange={onValueChange} />);
    fireEvent.change(screen.getByLabelText("금액"), { target: { value: "1,234.50" } });
    expect(onValueChange).toHaveBeenLastCalledWith("1234.50");
  });

  it("keeps invalid input visible without mutating authoritative value", () => {
    const onValueChange = vi.fn();
    render(<MoneyInput label="금액" value="1" currencyCode="KRW" onValueChange={onValueChange} />);
    fireEvent.focus(screen.getByLabelText("금액"));
    fireEvent.change(screen.getByLabelText("금액"), { target: { value: "1.2" } });
    expect(screen.getByLabelText("금액")).toHaveValue("1.2");
    expect(screen.getByText("KRW는 소수점 0자리까지 입력할 수 있습니다.")).toBeInTheDocument();
    expect(onValueChange).not.toHaveBeenCalled();
  });

  it("supports keyboard currency selection and fixed currency labels", () => {
    const onCurrencyChange = vi.fn();
    const { rerender } = render(<MoneyInput label="금액" value="10" currencyCode="KRW" onValueChange={() => undefined} onCurrencyChange={onCurrencyChange} />);
    fireEvent.change(screen.getByLabelText("통화"), { target: { value: "CNY" } });
    expect(onCurrencyChange).toHaveBeenCalledWith("CNY");
    rerender(<MoneyInput label="차변" value="10" currencyCode="JPY" onValueChange={() => undefined} />);
    expect(screen.getByText("차변 (JPY)")).toBeInTheDocument();
  });
});
