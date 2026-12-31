import {
  buildClientRegistrySummary,
  createAeWebClients,
} from "../../clientRegistry.js";

import type {
  ClientGatewaySummary,
  LegacyClientMode,
} from "../domain/runtime";
import type { ApprovalClientPort } from "./approvalClientPort";
import {
  createBusinessAccountCatalogClient,
  type BusinessAccountCatalogClientPort,
} from "./businessAccountCatalogClientPort";
import {
  createBusinessProposalClient,
  type BusinessProposalClientPort,
} from "./businessProposalClientPort";
import {
  createBusinessVoucherClient,
  type BusinessVoucherClientPort,
} from "./businessVoucherClientPort";
import {
  createDocumentLibraryClient,
  type DocumentLibraryClientPort,
} from "./documentLibraryClientPort";
import {
  createElectronicApprovalClient,
  type ElectronicApprovalClientPort,
} from "./electronicApprovalClientPort";
import { createWorkspaceClient, type WorkspaceClientPort } from "./workspaceClientPort";
import { createOperationsClient, type OperationsClientPort } from "./operationsClientPort";
import { createProjectClient, type ProjectClientPort } from "./projectClientPort";
import {
  createProjectApplicationClient,
  type ProjectApplicationClientPort,
} from "./projectApplicationClientPort";
import { createProjectBudgetClient, type ProjectBudgetClientPort } from "./projectBudgetClientPort";
import { createAdministrationClient, type AdministrationClientPort } from "./administrationClientPort";
import { createSpendExecutionClient, type SpendExecutionClientPort } from "./spendExecutionClientPort";
import type { ProposalAttachmentClientPort } from "./proposalAttachmentClientPort";
import { createAttendanceClient, type AttendanceClientPort } from "./attendanceClientPort";
import { getPayrollAttendance, type PayrollAttendanceQuery, type PayrollAttendanceSummary } from "./payrollAttendanceClient";

interface ClientGatewayOptions {
  readonly mode: LegacyClientMode;
  readonly baseUrl: string;
  readonly fetchImpl?: typeof globalThis.fetch;
}

export interface LegacyClientGateway {
  readonly workspace: WorkspaceClientPort;
  readonly documentLibrary: DocumentLibraryClientPort;
  readonly electronicApproval: ElectronicApprovalClientPort;
  readonly approval: ApprovalClientPort;
  readonly businessAccountCatalog: BusinessAccountCatalogClientPort;
  readonly businessProposal: BusinessProposalClientPort;
  readonly businessVoucher: BusinessVoucherClientPort;
  readonly operations: OperationsClientPort;
  readonly project: ProjectClientPort;
  readonly projectApplication: ProjectApplicationClientPort;
  readonly projectBudget: ProjectBudgetClientPort;
  readonly administration: AdministrationClientPort;
  readonly spendExecution: SpendExecutionClientPort;
  readonly attendance: AttendanceClientPort;
  readonly payrollAttendance: (query: PayrollAttendanceQuery) => Promise<PayrollAttendanceSummary>;
  readonly artifact: unknown;
  readonly documentDetail: unknown;
  readonly upload: unknown;
  readonly uploadProgress: unknown;
  readonly voucherAttachment: ProposalAttachmentClientPort;
  readonly retrieval: unknown;
  readonly generationFeedback: unknown;
  readonly groundedGeneration: unknown;
  readonly interactionAgentResult: unknown;
  readonly interactionExecutionProgress: unknown;
  readonly repairedResponseReview: unknown;
  readonly repairedResponseDecision: unknown;
  readonly summary: ClientGatewaySummary;
}

export function createLegacyClientGateway({
  mode,
  baseUrl,
  fetchImpl,
}: ClientGatewayOptions): LegacyClientGateway {
  const createClients = createAeWebClients as unknown as (options: {
    mode: LegacyClientMode;
    baseUrl: string;
    fetchImpl?: typeof globalThis.fetch;
  }) => ReturnType<typeof createAeWebClients>;
  const registry = createClients({ mode, baseUrl, fetchImpl });
  const summary = buildClientRegistrySummary(registry);

  return Object.freeze({
    workspace: createWorkspaceClient({ mode, baseUrl, fetchImpl }),
    documentLibrary: createDocumentLibraryClient({ mode, baseUrl, fetchImpl }),
    electronicApproval: createElectronicApprovalClient({ mode, baseUrl, fetchImpl }),
    approval: registry.approvalClient as unknown as ApprovalClientPort,
    businessAccountCatalog: createBusinessAccountCatalogClient({ mode, baseUrl, fetchImpl }),
    businessProposal: createBusinessProposalClient({ mode, baseUrl, fetchImpl }),
    businessVoucher: createBusinessVoucherClient({ mode, baseUrl, fetchImpl }),
    operations: createOperationsClient({ mode, baseUrl, fetchImpl }),
    project: createProjectClient({ mode, baseUrl, fetchImpl }),
    projectApplication: createProjectApplicationClient({ mode, baseUrl, fetchImpl }),
    projectBudget: createProjectBudgetClient({ mode, baseUrl, fetchImpl }),
    administration: createAdministrationClient({ mode, baseUrl, fetchImpl }),
    spendExecution: createSpendExecutionClient({ mode, baseUrl, fetchImpl }),
    attendance: createAttendanceClient({ mode, baseUrl, fetchImpl }),
    payrollAttendance: (query: PayrollAttendanceQuery) => {
      if (mode !== "fetch" || !fetchImpl) return Promise.reject(new Error("Payroll read requires an installed facade."));
      return getPayrollAttendance(baseUrl, query, fetchImpl);
    },
    artifact: registry.artifactClient,
    documentDetail: registry.documentDetailClient,
    upload: registry.uploadClient,
    uploadProgress: registry.uploadProgressClient,
    voucherAttachment: registry.voucherAttachmentClient as ProposalAttachmentClientPort,
    retrieval: registry.retrievalClient,
    generationFeedback: registry.generationFeedbackClient,
    groundedGeneration: registry.groundedGenerationClient,
    interactionAgentResult: registry.interactionAgentResultClient,
    interactionExecutionProgress: registry.interactionExecutionProgressClient,
    repairedResponseReview: registry.repairedResponseReviewClient,
    repairedResponseDecision: registry.repairedResponseDecisionClient,
    summary: Object.freeze({
      schemaVersion: summary.client_registry_schema_version,
      clientMode: summary.client_mode,
      baseUrl: summary.base_url,
      clients: Object.freeze({ workspace: mode, document_library: mode, project: mode, project_application: mode, project_budget: mode, administration: mode, spend_execution: mode, ...summary.clients }),
      metadata: Object.freeze({ ...summary.metadata }),
    }),
  });
}
