import { describe, expect, it, vi } from "vitest";
import { createElectronicApprovalClient } from "./electronicApprovalClientPort";

const HASH = `sha256:${"a".repeat(64)}`;
const ID = "original";
const ORIGINAL = { document_id: ID, document_revision: 1, document_content_hash: HASH, title: "휴가 신청",
  days: [{ effect_id: "day", leave_date: "2026-12-30", leave_class: "ANNUAL_LEAVE", original_minutes: 480, committed_cancelled_minutes: 120, remaining_minutes: 360, application_state: "APPLIED" }] };
const STATUS = { document_id: ID, approval_state: "APPROVED", effect_state: "APPLIED" as const, delivery_state: "BLOCKED" as const,
  event_id: "event", event_payload_hash: HASH, attempt_count: 5, error_code: "EOS_OUTBOX_ACK_UNCONFIRMED", can_retry: true, reopen_required: false };
function client(body: unknown, status = 200) {
  const fetchImpl = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
  return { fetchImpl, port: createElectronicApprovalClient({ mode: "fetch", baseUrl: "/ae-api", fetchImpl: fetchImpl as typeof fetch }).leaveCancellation! };
}

describe("typed cancellation AE consumer, not installed acceptance", () => {
  it("uses same-origin originals and preserves approval/effect/delivery distinction", async () => {
    const value = client(ORIGINAL);
    expect(await value.port.getOriginal(ID)).toEqual(ORIGINAL);
    expect(value.fetchImpl.mock.calls[0][0]).toBe("/ae-api/api/v1/hr/leave-cancellations/originals/original");
    expect(await client(STATUS).port.status(ID, true)).toEqual(STATUS);
  });
  it.each([
    { ...ORIGINAL, document_id: "foreign" }, { ...ORIGINAL, days: [] },
    { ...ORIGINAL, days: [{ ...ORIGINAL.days[0], remaining_minutes: 480 }] },
    { ...ORIGINAL, days: [{ ...ORIGINAL.days[0], original_minutes: "480" }] },
    { ...ORIGINAL, days: [{ ...ORIGINAL.days[0], application_state: "APPROVED" }] },
  ])("rejects malformed and nonconserving original projections %#", async body => {
    await expect(client(body).port.getOriginal(ID)).rejects.toThrow();
  });
  it("encodes cursor selectors without owner authority", async () => {
    const value = client({ items: [{ document_id: ID, title: "휴가" }], next_cursor: null });
    await value.port.listOriginals("a/b");
    expect(value.fetchImpl.mock.calls[0][0]).toBe("/ae-api/api/v1/hr/leave-cancellations/originals?cursor=a%2Fb");
  });
  it.each([{ items: "invalid", next_cursor: null }, { items: [], next_cursor: {} }, { items: [{ title: "missing id" }], next_cursor: null }])("rejects malformed list %#", async body => {
    await expect(client(body).port.listOriginals()).rejects.toThrow();
  });
  it("admits only exact same-event recovery receipts", async () => {
    const request = "same-request";
    const body = { ...STATUS, request_id: request, accepted_state: "PENDING" };
    const value = client(body);
    await value.port.retry(ID, STATUS, " 명시적 복구 ", request);
    const init = value.fetchImpl.mock.calls[0][1] as RequestInit;
    expect(JSON.parse(String(init.body))).toEqual({ request_id: request, event_id: "event", event_payload_hash: HASH, expected_attempt_count: 5, reason: "명시적 복구" });
    await expect(client({ ...body, event_id: "other" }).port.retry(ID, STATUS, "복구", request)).rejects.toThrow();
    await expect(client({ ...body, attempt_count: 0 }).port.retry(ID, STATUS, "복구", request)).rejects.toThrow();
  });
  it("does not send unready or reasonless recovery commands", async () => {
    const value = client({});
    await expect(value.port.retry(ID, { ...STATUS, can_retry: false }, "복구", "req")).rejects.toThrow();
    await expect(value.port.retry(ID, STATUS, " ", "req")).rejects.toThrow();
    expect(value.fetchImpl).not.toHaveBeenCalled();
  });
});
