import type { AccountingDocumentProjection } from "../../app/api/approvalClientPort";
import { formatKoreanDateOnly } from "../date/dateOnlyPolicy";
import { formatMoneyNumber } from "../money/moneyPolicy";
import styles from "./CanonicalVoucherDocument.module.css";

export function CanonicalVoucherDocument({
  document,
  title = "전표 검토",
}: {
  readonly document: AccountingDocumentProjection;
  readonly title?: string;
}) {
  if (
    document.status !== "AVAILABLE"
    || document.header === null
    || document.totals === null
    || document.lineage === null
  ) {
    return <section className={styles.section} aria-labelledby="canonical-voucher-title">
      <h3 id="canonical-voucher-title">{title}</h3>
      <p className={styles.unavailable} role="status">
        권위 있는 전표 원문을 확인할 수 없습니다. 새로고침 후 다시 시도해 주세요.
      </p>
    </section>;
  }

  return <section className={styles.section} aria-labelledby="canonical-voucher-title">
    <div className={styles.heading}>
      <h3 id="canonical-voucher-title">{title}</h3>
      <span>Candidate rev. {document.lineage.candidate_revision} · {document.totals.balanced ? "차대변 일치" : "차대변 불일치"}</span>
    </div>
    <dl className={styles.header}>
      <div><dt>Project</dt><dd>{document.header.project_code}</dd></div>
      <div><dt>인식일</dt><dd>{formatKoreanDateOnly(document.header.recognition_date) || "-"}</dd></div>
      <div><dt>통화</dt><dd>{document.header.currency}</dd></div>
      <div><dt>작성자</dt><dd>{document.header.requester_subject_id}</dd></div>
    </dl>
    <div className={styles.tableWrap}>
      <table className={styles.table}>
        <thead><tr><th scope="col">번호</th><th scope="col">구분</th><th scope="col">계정과목</th><th scope="col">적요</th><th scope="col">차변</th><th scope="col">대변</th></tr></thead>
        <tbody>{document.lines.map(line => <tr key={line.line_no}>
          <td>{line.line_no}</td>
          <td>{Number(line.debit) > 0 ? "차변" : "대변"}</td>
          <td><strong>{line.account_name}</strong><small>{line.account_code}</small></td>
          <td>{line.description ?? "-"}</td>
          <td>{formatMoneyNumber(line.debit, document.header!.currency)}</td>
          <td>{formatMoneyNumber(line.credit, document.header!.currency)}</td>
        </tr>)}</tbody>
        <tfoot><tr>
          <th colSpan={4} scope="row">합계</th>
          <td><span className={styles.totalLabel}>차변 합계</span>{formatMoneyNumber(document.totals.debit, document.header.currency)}</td>
          <td><span className={styles.totalLabel}>대변 합계</span>{formatMoneyNumber(document.totals.credit, document.header.currency)}</td>
        </tr></tfoot>
      </table>
    </div>
    <details className={styles.lineage}>
      <summary>전표 계보</summary>
      <dl>
        <div><dt>승인 근거</dt><dd>{document.header.approved_document_ref}</dd></div>
        <div><dt>Candidate</dt><dd>{document.lineage.candidate_id}</dd></div>
      </dl>
    </details>
  </section>;
}
