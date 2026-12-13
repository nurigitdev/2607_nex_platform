export type ApprovalDomain = "NSL_WRITE" | "AGENT_FORMAL" | "BUSINESS_FORMAL";
export type ApprovalSourceState =
  | "PENDING"
  | "APPROVED"
  | "REJECTED"
  | "EXPIRED"
  | "CANCELLED";
export type ProjectionSourceStatus = "AVAILABLE" | "OPEN";

export interface ApprovalAttachmentItem {
  readonly attachment_id: string;
  readonly display_name: string;
  readonly media_type: string;
  readonly size_bytes: number;
  readonly content_route: string;
  readonly download_route: string;
}

export interface ApprovalAttachmentManifest {
  readonly state: "LOCKED";
  readonly attachment_count: number;
  readonly total_size_bytes: number;
  readonly items: readonly ApprovalAttachmentItem[];
}

export interface FormalApprovalProgress {
  readonly current_stage: number;
  readonly stage_count: number;
  readonly requested_role: string;
  readonly org_unit_id: string;
  readonly project_id: string;
  readonly terminal_state: ApprovalSourceState | null;
}

export interface ApprovalGate {
  readonly gate_id: string;
  readonly approval_domain: ApprovalDomain;
  readonly state: ApprovalSourceState;
  readonly title: string;
  readonly summary: string;
  readonly expires_at: string | null;
  readonly approval_provider_type: string | null;
  readonly approval_target_ref: string | null;
  readonly business_operation_id: string | null;
  readonly created_at: string | null;
  readonly assignment: {
    readonly routing_mode: "LEGACY_TARGETS" | "DIRECT_PRINCIPAL" | "AUTHORITY_ROLE_POOL" | "REFERENCE";
    readonly required_role: string | null;
    readonly claim_state: "UNCLAIMED" | "CLAIMED";
    readonly claimed_by: string | null;
    readonly claimed_at: string | null;
  };
  readonly participation_type: "DECISION" | "REFERENCE";
  readonly attachment_manifest?: ApprovalAttachmentManifest;
  readonly formal_approval?: FormalApprovalProgress;
}

export interface ApprovalInbox {
  readonly gates: readonly ApprovalGate[];
  readonly returned_count: number;
  readonly scan_truncated: boolean;
}

export interface ApprovalGateDetail {
  readonly gate: ApprovalGate;
  readonly created_at: string;
  readonly version: number;
  readonly decision_options: readonly ["APPROVE", "REJECT"] | readonly [];
}

interface TextProjection {
  readonly status: ProjectionSourceStatus;
  readonly value?: string | null;
  readonly display_name?: string | null;
}

export interface UserApprovalProjection {
  readonly gate_id: string;
  readonly approval_domain: ApprovalDomain;
  readonly state: ApprovalSourceState;
  readonly title: string;
  readonly summary: string;
  readonly expires_at: string | null;
  readonly approval_provider_type: string | null;
  readonly approval_target_ref: string | null;
  readonly business_operation_id: string | null;
  readonly requester: TextProjection;
  readonly requested_at: TextProjection & { readonly value: string };
  readonly project: {
    readonly id_status: ProjectionSourceStatus;
    readonly project_id: string | null;
    readonly display_status: ProjectionSourceStatus;
    readonly display_name: string | null;
  };
  readonly amount: {
    readonly status: ProjectionSourceStatus;
    readonly value: string | null;
    readonly currency: string | null;
  };
  readonly business_date: TextProjection;
  readonly accounts: {
    readonly status: ProjectionSourceStatus;
    readonly items: readonly { readonly code: string; readonly display_name: string | null }[];
  };
  readonly risk: {
    readonly status: ProjectionSourceStatus;
    readonly level: "LOW" | "MEDIUM" | "HIGH" | null;
    readonly explanation: string | null;
  };
  readonly line_items: {
    readonly status: ProjectionSourceStatus;
    readonly items: readonly {
      readonly line_no: number;
      readonly description: string | null;
      readonly account_code: string | null;
      readonly amount: string;
      readonly currency: string;
    }[];
  };
  readonly accounting_document?: AccountingDocumentProjection;
  readonly project_application?: ProjectApplicationReviewProjection;
}

export interface ProjectApplicationReviewProjection {
  readonly schema_version: "ae_project_application_review_projection.v1";
  readonly project_request_code: string;
  readonly application_revision: number;
  readonly application_state: string;
  readonly approval_state: string;
  readonly name: string;
  readonly overview: string;
  readonly purpose_type: string;
  readonly requester_subject_id: string;
  readonly project_owner_subject_id: string;
  readonly project_manager_subject_id: string;
  readonly company_id: string;
  readonly nvt_project_id: string | null;
  readonly start_date: string | null;
  readonly end_date: string | null;
  readonly currency: string;
  readonly initial_members: readonly {
    readonly subject_id: string;
    readonly member_role: string;
  }[];
  readonly attachment_count: number;
  readonly budget_intent?: ProjectApprovalBudgetIntent;
}

export interface ProjectApprovalBudgetIntent {
  readonly schema_version: "ae_project_budget_intent.v1";
  readonly mode: "ROUGH" | "ACCOUNT_DETAILED";
  readonly context_kind: "ANNUAL_MOTHER" | "CHILD_PROJECT";
  readonly requested_posting_policy: "CHILD_ONLY" | "MOTHER_AND_CHILD" | null;
  readonly fiscal_year: number;
  readonly effective_from: string;
  readonly effective_until: string | null;
  readonly rationale: string;
  readonly rough: { readonly currency: string; readonly total_amount: string } | null;
  readonly account_lines: readonly {
    readonly line_no: number;
    readonly account_code: string;
    readonly currency: string;
    readonly amount: string;
    readonly effective_from: string;
    readonly effective_until: string | null;
    readonly rationale: string;
    readonly partition_intent: "MOTHER_DIRECT" | "UNALLOCATED_POOL" | null;
  }[];
}

export interface AccountingDocumentProjection {
  readonly schema_version: "ae_accounting_document_projection.v1";
  readonly status: "AVAILABLE" | "UNAVAILABLE";
  readonly diagnostic_code: string | null;
  readonly header: {
    readonly project_code: string;
    readonly company_id: string;
    readonly approved_document_ref: string;
    readonly recognition_date: string;
    readonly currency: string;
    readonly requester_subject_id: string;
  } | null;
  readonly lines: readonly {
    readonly line_no: number;
    readonly account_code: string;
    readonly account_name: string;
    readonly description: string | null;
    readonly debit: string;
    readonly credit: string;
    readonly currency: string;
  }[];
  readonly totals: {
    readonly debit: string;
    readonly credit: string;
    readonly difference: string;
    readonly balanced: boolean;
  } | null;
  readonly lineage: {
    readonly candidate_id: string;
    readonly candidate_revision: number;
    readonly candidate_hash: string;
    readonly approval_case_id: string | null;
  } | null;
}

export interface ApprovalDecisionRequest {
  readonly schema_version: "wc_approval_decision_request.v1";
  readonly decision: "APPROVE" | "REJECT";
  readonly decision_comment: string | null;
  readonly correlation_id: string | null;
  readonly causation_id: string | null;
}

export interface ApprovalDecisionResult {
  readonly approval_work_item_id: string;
  readonly decision: "APPROVE" | "REJECT";
  readonly decision_comment: string | null;
  readonly decided_at: string;
}

export interface AccountingAccountCorrectionRequest {
  readonly schema_version: "ae_accounting_account_correction.v1";
  readonly decision_comment: string;
  readonly account_replacements: readonly {
    readonly line_no: number;
    readonly account_code: string;
  }[];
  readonly correlation_id: string | null;
  readonly causation_id: string | null;
}

export interface AccountingAccountCorrectionResult {
  readonly schema_version: "ae_accounting_account_correction_result.v1";
  readonly approval_decision: {
    readonly approval_work_item_id: string;
    readonly decision: "REJECT";
    readonly decision_comment: string;
  };
  readonly candidate_ref: {
    readonly type: "eos.voucher_candidate";
    readonly id: string;
    readonly state: "DRAFT";
    readonly version: number;
  };
  readonly revision_ref: {
    readonly type: "eos.voucher_candidate_revision";
    readonly id: string;
    readonly revision_no: number;
    readonly hash: string;
  };
  readonly next_action: "REQUESTER_RESUBMISSION_REQUIRED";
}

export interface ApprovalClientPort {
  readonly clientMode: "mock" | "fetch";
  readonly resolveResourceRoute: (route: string) => string;
  readonly listApprovalGates: (input?: { readonly limit?: number }) => Promise<ApprovalInbox>;
  readonly getApprovalGate: (gateId: string) => Promise<ApprovalGateDetail>;
  readonly getApprovalProjection: (gateId: string) => Promise<UserApprovalProjection>;
  readonly submitApprovalDecision: (
    gateId: string,
    request: ApprovalDecisionRequest,
  ) => Promise<ApprovalDecisionResult>;
  readonly claimApprovalGate: (
    gateId: string,
    clientCommandId: string,
  ) => Promise<{
    readonly approval_work_item_id: string;
    readonly claimed_by: string;
    readonly claimed_at: string;
  }>;
  readonly correctAccountingAccounts: (
    gateId: string,
    request: AccountingAccountCorrectionRequest,
  ) => Promise<AccountingAccountCorrectionResult>;
}
