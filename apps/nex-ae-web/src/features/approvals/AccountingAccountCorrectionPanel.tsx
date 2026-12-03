import { useMutation } from "@tanstack/react-query";
import { PencilLine } from "lucide-react";
import { useMemo, useState } from "react";

import type {
  AccountingDocumentProjection,
  ApprovalClientPort,
} from "../../app/api/approvalClientPort";
import {
  Button,
  ConfirmDialog,
  Input,
  Textarea,
} from "../../design-system/components";
import styles from "./ApprovalPage.module.css";

const ACCOUNT_CODE = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/;

export function AccountingAccountCorrectionPanel({
  client,
  gateId,
  document,
  actionable,
  onCorrected,
  onNext,
}: {
  readonly client: ApprovalClientPort;
  readonly gateId: string;
  readonly document: AccountingDocumentProjection;
  readonly actionable: boolean;
  readonly onCorrected: () => void;
  readonly onNext: () => void | Promise<void>;
}) {
  const [reason, setReason] = useState("");
  const [accountCodes, setAccountCodes] = useState<Record<number, string>>(() =>
    Object.fromEntries(document.lines.map(line => [line.line_no, line.account_code])),
  );
  const replacements = useMemo(
    () => document.lines
      .filter(line => accountCodes[line.line_no]?.trim() !== line.account_code)
      .map(line => ({
        line_no: line.line_no,
        account_code: accountCodes[line.line_no]?.trim() ?? "",
      })),
    [accountCodes, document.lines],
  );
  const invalidAccount = replacements.some(item => !ACCOUNT_CODE.test(item.account_code));
  const mutation = useMutation({
    mutationFn: () => client.correctAccountingAccounts(gateId, {
      schema_version: "ae_accounting_account_correction.v1",
      decision_comment: reason.trim(),
      account_replacements: replacements,
      correlation_id: null,
      causation_id: null,
    }),
    onSuccess: onCorrected,
  });

  if (!actionable || document.status !== "AVAILABLE") return null;
  if (mutation.isSuccess) {
    return (
      <section className={styles.correctionResult} role="status">
        <div>
          <h3>계정과목 교정이 기록되었습니다</h3>
          <p>기존 결재는 반려되었으며 작성자가 새 revision을 검토해 다시 상신해야 합니다.</p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => void onNext()}>
          다음 요청 검토
        </Button>
      </section>
    );
  }

  const disabled =
    mutation.isPending ||
    replacements.length === 0 ||
    invalidAccount ||
    reason.trim().length === 0;
  return (
    <section className={styles.accountCorrection} aria-labelledby="account-correction-title">
      <div>
        <h3 id="account-correction-title">계정과목 교정</h3>
        <p>금액과 Project는 변경하지 않고 계정과목만 교정한 뒤 현재 결재를 반려합니다.</p>
      </div>
      <div className={styles.accountCorrectionGrid}>
        {document.lines.map(line => (
          <div key={line.line_no} className={styles.accountCorrectionLine}>
            <Input
              label={`${line.line_no}번 계정과목 코드`}
              value={accountCodes[line.line_no] ?? ""}
              disabled={mutation.isPending}
              error={
                accountCodes[line.line_no] !== line.account_code &&
                !ACCOUNT_CODE.test(accountCodes[line.line_no] ?? "")
                  ? "유효한 계정과목 코드를 입력해 주세요."
                  : undefined
              }
              onChange={event => setAccountCodes(current => ({
                ...current,
                [line.line_no]: event.target.value,
              }))}
            />
            <span>{line.account_name} · 현재 {line.account_code}</span>
          </div>
        ))}
      </div>
      <Textarea
        label="교정 및 반려 사유"
        value={reason}
        required
        disabled={mutation.isPending}
        hint="작성자가 새 revision을 재검토할 수 있도록 변경 근거를 입력합니다."
        onChange={event => setReason(event.target.value)}
      />
      {mutation.isError ? (
        <div role="alert" className={styles.decisionError}>
          계정과목 교정을 기록하지 못했습니다. 최신 결재 상태와 권한을 확인해 주세요.
        </div>
      ) : null}
      <div className={styles.decisionActions}>
        <ConfirmDialog
          title="계정과목을 교정하고 반려하시겠습니까?"
          description="기존 결재는 종료되고 작성자의 명시적 재상신이 필요합니다."
          confirmLabel="교정 후 반려"
          destructive
          trigger={
            <Button
              variant="secondary"
              leadingIcon={<PencilLine aria-hidden="true" size={17} />}
              loading={mutation.isPending}
              disabled={disabled}
            >
              계정과목 교정
            </Button>
          }
          onConfirm={() => mutation.mutate()}
        />
      </div>
    </section>
  );
}
