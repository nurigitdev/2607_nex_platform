from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

DOCUMENT_AGGREGATE_CLASSES = frozenset(
    {
        "AMOUNT_PROPOSAL",
        "PROJECT_APPLICATION",
        "NON_FINANCIAL_APPROVAL",
        "DOMAIN_REPORT",
    }
)
DOCUMENT_AMOUNT_POLICIES = frozenset({"REQUIRED", "OPTIONAL_METADATA", "FORBIDDEN"})
DOCUMENT_PROJECT_POLICIES = frozenset({"REQUIRED", "OPTIONAL", "FORBIDDEN"})
DOCUMENT_ACTIVATION_STATES = frozenset(
    {"DESIGN_CANDIDATE", "REVIEWED", "ADMITTED_INACTIVE", "ACTIVE", "RETIRED"}
)
DOCUMENT_PRIVACY_CLASSES = frozenset(
    {
        "STANDARD",
        "RESTRICTED",
        "PAYROLL_PRIVATE",
        "LEGAL_RESTRICTED",
        "SECURITY_RESTRICTED",
    }
)

_OPERATION_IDENTITY = re.compile(r"^[A-Z][A-Z0-9_]*\.[A-Z][A-Z0-9_]*\.[A-Z][A-Z0-9_]*$")
_DOMAIN_OWNER = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
_CURRENT_CONTRACTS = {
    "AMOUNT_PROPOSAL": "BUSINESS_PROPOSAL",
    "PROJECT_APPLICATION": "PROJECT_APPLICATION",
    "NON_FINANCIAL_APPROVAL": "NEW_ELECTRONIC_APPROVAL",
    "DOMAIN_REPORT": "DOMAIN_REPORT",
}


class EosElectronicApprovalInventoryError(ValueError):
    pass


@dataclass(frozen=True)
class ElectronicApprovalInventoryItem:
    ordinal: int
    document_type_code: str
    display_name_ko: str
    aggregate_class: str
    domain_owner: str
    amount_policy: str
    project_policy: str
    privacy_classification: str
    current_contract: str
    activation_state: str = "DESIGN_CANDIDATE"
    activation_blockers: tuple[str, ...] = ("IMPLEMENTATION_NOT_ADMITTED",)

    def projection(self) -> dict[str, object]:
        projected = asdict(self)
        projected["activation_blockers"] = list(self.activation_blockers)
        return projected


def _item(
    ordinal: int,
    document_type_code: str,
    display_name_ko: str,
    aggregate_class: str,
    domain_owner: str,
    *,
    amount_policy: str | None = None,
    project_policy: str = "OPTIONAL",
    privacy_classification: str = "STANDARD",
    activation_blockers: tuple[str, ...] = ("IMPLEMENTATION_NOT_ADMITTED",),
) -> ElectronicApprovalInventoryItem:
    if amount_policy is None:
        amount_policy = (
            "REQUIRED"
            if aggregate_class == "AMOUNT_PROPOSAL"
            else (
                "OPTIONAL_METADATA"
                if aggregate_class == "PROJECT_APPLICATION"
                else "FORBIDDEN"
            )
        )
    return ElectronicApprovalInventoryItem(
        ordinal=ordinal,
        document_type_code=document_type_code,
        display_name_ko=display_name_ko,
        aggregate_class=aggregate_class,
        domain_owner=domain_owner,
        amount_policy=amount_policy,
        project_policy=project_policy,
        privacy_classification=privacy_classification,
        current_contract=_CURRENT_CONTRACTS[aggregate_class],
        activation_blockers=activation_blockers,
    )


ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY = (
    _item(
        1,
        "HR.LEAVE.REQUEST",
        "휴가신청서",
        "NON_FINANCIAL_APPROVAL",
        "HR",
        project_policy="FORBIDDEN",
        privacy_classification="RESTRICTED",
    ),
    _item(
        2,
        "PROJECT.EXPENSE.PROPOSE",
        "경비 프로젝트 품의서",
        "PROJECT_APPLICATION",
        "PROJECT",
        project_policy="REQUIRED",
    ),
    _item(3, "GENERAL.MEMO.PROPOSE", "기안서", "NON_FINANCIAL_APPROVAL", "GENERAL"),
    _item(
        4,
        "PROJECT.SALES.PROPOSE",
        "영업 프로젝트 품의서",
        "PROJECT_APPLICATION",
        "PROJECT",
        project_policy="REQUIRED",
    ),
    _item(
        5,
        "HR.ATTENDANCE.ADJUST",
        "근태신청서",
        "NON_FINANCIAL_APPROVAL",
        "HR",
        project_policy="FORBIDDEN",
        privacy_classification="RESTRICTED",
    ),
    _item(
        6,
        "FINANCE.PERSONAL_EXPENSE.CLAIM",
        "지출결의서(개인경비)",
        "AMOUNT_PROPOSAL",
        "FINANCE",
        project_policy="REQUIRED",
        privacy_classification="RESTRICTED",
    ),
    _item(
        7,
        "HR.DIRECT_ATTENDANCE.REQUEST",
        "직근신청서",
        "NON_FINANCIAL_APPROVAL",
        "HR",
        project_policy="FORBIDDEN",
        privacy_classification="RESTRICTED",
        activation_blockers=(
            "DOMAIN_MEANING_REVIEW_REQUIRED",
            "IMPLEMENTATION_NOT_ADMITTED",
        ),
    ),
    _item(
        8,
        "LEGAL.SEAL.IMPRINT_REQUEST",
        "인장 날인 신청",
        "NON_FINANCIAL_APPROVAL",
        "LEGAL",
        privacy_classification="LEGAL_RESTRICTED",
    ),
    _item(
        9,
        "LEGAL.SEALED_DOCUMENT.REGISTER",
        "날인문서 등록",
        "DOMAIN_REPORT",
        "LEGAL",
        privacy_classification="LEGAL_RESTRICTED",
    ),
    _item(
        10,
        "PROCUREMENT.MATERIAL_PURCHASE.PROPOSE",
        "원자재/상품 구매품의서",
        "AMOUNT_PROPOSAL",
        "PROCUREMENT",
        project_policy="REQUIRED",
    ),
    _item(
        11,
        "SALES.COUNTERPARTY.REGISTER",
        "거래처등록 신청서",
        "DOMAIN_REPORT",
        "SALES",
        activation_blockers=(
            "DOWNSTREAM_OWNER_REQUIRED",
            "IMPLEMENTATION_NOT_ADMITTED",
        ),
    ),
    _item(
        12,
        "TRAVEL.DOMESTIC.REQUEST",
        "국내 출장신청서",
        "NON_FINANCIAL_APPROVAL",
        "TRAVEL",
        amount_policy="OPTIONAL_METADATA",
        activation_blockers=(
            "AMOUNT_POLICY_REVIEW_REQUIRED",
            "IMPLEMENTATION_NOT_ADMITTED",
        ),
    ),
    _item(
        13,
        "TRAVEL.DOMESTIC.SETTLE",
        "국내 출장보고서 및 정산서",
        "AMOUNT_PROPOSAL",
        "TRAVEL",
        project_policy="REQUIRED",
    ),
    _item(
        14,
        "PROJECT.GOVERNMENT.PROPOSE",
        "정부과제 프로젝트 품의서",
        "PROJECT_APPLICATION",
        "PROJECT",
        project_policy="REQUIRED",
    ),
    _item(
        15,
        "FINANCE.CORPORATE_CARD.LIMIT_REQUEST",
        "카드증액(사용)신청서",
        "AMOUNT_PROPOSAL",
        "FINANCE",
        project_policy="OPTIONAL",
        privacy_classification="RESTRICTED",
    ),
    _item(
        16,
        "FINANCE.FUND_EXECUTION.PROPOSE",
        "자금 집행품의서",
        "AMOUNT_PROPOSAL",
        "FINANCE",
        privacy_classification="RESTRICTED",
    ),
    _item(
        17,
        "HR.CERTIFICATE.REQUEST",
        "신청서-증명서",
        "NON_FINANCIAL_APPROVAL",
        "HR",
        project_policy="FORBIDDEN",
        privacy_classification="RESTRICTED",
    ),
    _item(
        18,
        "HR.CONGRATULATORY_LEAVE.REQUEST",
        "경조휴가신청서",
        "NON_FINANCIAL_APPROVAL",
        "HR",
        project_policy="FORBIDDEN",
        privacy_classification="RESTRICTED",
    ),
    _item(
        19,
        "FINANCE.CARD_EXPENSE.CLAIM",
        "지출결의서(카드)",
        "AMOUNT_PROPOSAL",
        "FINANCE",
        project_policy="REQUIRED",
        privacy_classification="RESTRICTED",
    ),
    _item(
        20,
        "PROJECT.DEVELOPMENT.PROPOSE",
        "개발 프로젝트 품의서",
        "PROJECT_APPLICATION",
        "PROJECT",
        project_policy="REQUIRED",
    ),
    _item(
        21,
        "LEGAL.GUARANTEE_INSURANCE.REQUEST",
        "보증보험 신청서",
        "NON_FINANCIAL_APPROVAL",
        "LEGAL",
        amount_policy="OPTIONAL_METADATA",
        privacy_classification="LEGAL_RESTRICTED",
        activation_blockers=(
            "AMOUNT_POLICY_REVIEW_REQUIRED",
            "IMPLEMENTATION_NOT_ADMITTED",
        ),
    ),
    _item(
        22,
        "GENERAL.COUNTERPARTY_COURTESY.REQUEST",
        "거래처 경조금&경조화환 신청서",
        "AMOUNT_PROPOSAL",
        "GENERAL",
    ),
    _item(
        23,
        "FINANCE.OVERTIME_MEAL.CLAIM",
        "지출결의서(야근휴일식대)",
        "AMOUNT_PROPOSAL",
        "FINANCE",
        project_policy="REQUIRED",
        privacy_classification="RESTRICTED",
    ),
    _item(
        24,
        "TRAVEL.OVERSEAS.REQUEST",
        "해외 출장신청서",
        "NON_FINANCIAL_APPROVAL",
        "TRAVEL",
        amount_policy="OPTIONAL_METADATA",
        activation_blockers=(
            "AMOUNT_POLICY_REVIEW_REQUIRED",
            "IMPLEMENTATION_NOT_ADMITTED",
        ),
    ),
    _item(25, "TRAVEL.OVERSEAS.REPORT", "해외 출장보고서", "DOMAIN_REPORT", "TRAVEL"),
    _item(
        26,
        "GENERAL.BUSINESS_CARD.REQUEST",
        "신청서-명함",
        "NON_FINANCIAL_APPROVAL",
        "GENERAL",
        project_policy="FORBIDDEN",
    ),
    _item(
        27,
        "HR.FLEXIBLE_SCHEDULE.REQUEST",
        "시차출퇴근제",
        "NON_FINANCIAL_APPROVAL",
        "HR",
        project_policy="FORBIDDEN",
        privacy_classification="RESTRICTED",
    ),
    _item(
        28,
        "HR.RESIGNATION.SUBMIT",
        "퇴직원",
        "NON_FINANCIAL_APPROVAL",
        "HR",
        project_policy="FORBIDDEN",
        privacy_classification="RESTRICTED",
    ),
    _item(
        29,
        "GENERAL.COOPERATION.REQUEST",
        "업무협조요청서",
        "NON_FINANCIAL_APPROVAL",
        "GENERAL",
    ),
    _item(
        30,
        "HR.WORKFORCE_HIRING.REQUEST",
        "인력계획서/충원요청서",
        "NON_FINANCIAL_APPROVAL",
        "HR",
        amount_policy="OPTIONAL_METADATA",
        privacy_classification="RESTRICTED",
        activation_blockers=(
            "AMOUNT_POLICY_REVIEW_REQUIRED",
            "IMPLEMENTATION_NOT_ADMITTED",
        ),
    ),
    _item(
        31,
        "WELFARE.CONDO.REQUEST",
        "콘도이용신청서",
        "NON_FINANCIAL_APPROVAL",
        "WELFARE",
        project_policy="FORBIDDEN",
        privacy_classification="RESTRICTED",
    ),
    _item(
        32,
        "PROJECT.PROPOSAL.PROPOSE",
        "제안 프로젝트 품의서",
        "PROJECT_APPLICATION",
        "PROJECT",
        project_policy="REQUIRED",
    ),
    _item(
        33,
        "LEGAL.CORPORATE_DOCUMENT.REQUEST",
        "법인서류 발급신청서",
        "NON_FINANCIAL_APPROVAL",
        "LEGAL",
        privacy_classification="LEGAL_RESTRICTED",
    ),
    _item(
        34,
        "PROCUREMENT.PURCHASE_PRICE.PROPOSE",
        "구매단가 품의서",
        "AMOUNT_PROPOSAL",
        "PROCUREMENT",
    ),
    _item(
        35,
        "LEGAL.SEAL.CHECKOUT_REQUEST",
        "인장 반출 신청",
        "NON_FINANCIAL_APPROVAL",
        "LEGAL",
        privacy_classification="LEGAL_RESTRICTED",
    ),
    _item(
        36,
        "CONTROL.INTERNAL_MEMO.PROPOSE",
        "기안서(내부통제)",
        "NON_FINANCIAL_APPROVAL",
        "CONTROL",
        privacy_classification="RESTRICTED",
        activation_blockers=("PRIVACY_REVIEW_REQUIRED", "IMPLEMENTATION_NOT_ADMITTED"),
    ),
    _item(
        37,
        "SALES.COUNTERPARTY_EVALUATION.MANAGE",
        "거래처 평가등록 및 관리",
        "DOMAIN_REPORT",
        "SALES",
        activation_blockers=(
            "DOWNSTREAM_OWNER_REQUIRED",
            "IMPLEMENTATION_NOT_ADMITTED",
        ),
    ),
    _item(
        38,
        "HR.NVT_INCENTIVE.REQUEST",
        "NVT인센티브 지급신청서",
        "AMOUNT_PROPOSAL",
        "HR",
        privacy_classification="PAYROLL_PRIVATE",
    ),
    _item(
        39,
        "SECURITY.ACCESS_CARD.REQUEST",
        "출입카드 발급신청서",
        "NON_FINANCIAL_APPROVAL",
        "SECURITY",
        project_policy="FORBIDDEN",
        privacy_classification="SECURITY_RESTRICTED",
    ),
    _item(
        40,
        "IT.ERP_GROUPWARE.CHANGE_REQUEST",
        "ERP&그룹웨어 수정요청서",
        "NON_FINANCIAL_APPROVAL",
        "IT",
        privacy_classification="RESTRICTED",
    ),
    _item(
        41,
        "PROCUREMENT.PURCHASE_PLAN.PROPOSE",
        "기간별 구매계획 품의서",
        "AMOUNT_PROPOSAL",
        "PROCUREMENT",
    ),
    _item(
        42,
        "MANUFACTURING.PRODUCTION_PLAN.PROPOSE",
        "월 생산계획 품의서",
        "DOMAIN_REPORT",
        "MANUFACTURING",
        amount_policy="OPTIONAL_METADATA",
        activation_blockers=(
            "DOWNSTREAM_OWNER_REQUIRED",
            "IMPLEMENTATION_NOT_ADMITTED",
        ),
    ),
    _item(
        43,
        "HR.HOUSING_LOAN.REQUEST",
        "주택 대여금 신청서",
        "AMOUNT_PROPOSAL",
        "HR",
        project_policy="FORBIDDEN",
        privacy_classification="PAYROLL_PRIVATE",
    ),
    _item(
        44,
        "FINANCE.COUNTERPARTY_EXPENSE.CLAIM",
        "지출결의서(거래처)",
        "AMOUNT_PROPOSAL",
        "FINANCE",
        project_policy="REQUIRED",
        privacy_classification="RESTRICTED",
    ),
    _item(
        45,
        "HR.MONTHLY_HIRING_PLAN.PROPOSE",
        "인력충원계획서(월별)",
        "DOMAIN_REPORT",
        "HR",
        amount_policy="OPTIONAL_METADATA",
        privacy_classification="RESTRICTED",
        activation_blockers=(
            "DOWNSTREAM_OWNER_REQUIRED",
            "IMPLEMENTATION_NOT_ADMITTED",
        ),
    ),
    _item(
        46,
        "HR.SELF_DEVELOPMENT.REQUEST",
        "자기계발비 신청서",
        "AMOUNT_PROPOSAL",
        "HR",
        project_policy="REQUIRED",
        privacy_classification="RESTRICTED",
    ),
)

# Extensions are published explicitly; the frozen 46-item seed/digest stays intact.
GOVERNED_ELECTRONIC_APPROVAL_EXTENSIONS = (
    _item(
        47,
        "ORGANIZATION.HISTORY_ADMISSION.PROPOSE",
        "조직·소속 과거 이력 심의",
        "NON_FINANCIAL_APPROVAL",
        "ORGANIZATION",
        project_policy="FORBIDDEN",
        privacy_classification="RESTRICTED",
    ),
    _item(
        48,
        "HR.LEAVE.CANCEL",
        "휴가 취소 신청서",
        "NON_FINANCIAL_APPROVAL",
        "HR",
        project_policy="FORBIDDEN",
        privacy_classification="RESTRICTED",
    ),
)


def validate_electronic_approval_inventory(
    inventory: Sequence[ElectronicApprovalInventoryItem],
) -> tuple[ElectronicApprovalInventoryItem, ...]:
    items = tuple(inventory)
    if not items:
        raise EosElectronicApprovalInventoryError("inventory must not be empty")
    ordinals: set[int] = set()
    codes: set[str] = set()
    labels: set[str] = set()
    for item in items:
        _validate_item(item)
        if item.ordinal in ordinals:
            raise EosElectronicApprovalInventoryError("duplicate inventory ordinal")
        if item.document_type_code in codes:
            raise EosElectronicApprovalInventoryError("duplicate document type code")
        if item.display_name_ko in labels:
            raise EosElectronicApprovalInventoryError("duplicate display name")
        ordinals.add(item.ordinal)
        codes.add(item.document_type_code)
        labels.add(item.display_name_ko)
    if sorted(ordinals) != list(range(1, len(items) + 1)):
        raise EosElectronicApprovalInventoryError(
            "inventory ordinals must be contiguous from one"
        )
    return items


def electronic_approval_inventory_digest(
    inventory: Sequence[
        ElectronicApprovalInventoryItem
    ] = ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY,
) -> str:
    items = validate_electronic_approval_inventory(inventory)
    return semantic_sha256_hash_ref(
        {
            "domain": "EOS-ELECTRONIC-APPROVAL-INVENTORY-V1",
            "items": [item.projection() for item in items],
        }
    )


def _validate_item(item: ElectronicApprovalInventoryItem) -> None:
    if (
        not isinstance(item.ordinal, int)
        or isinstance(item.ordinal, bool)
        or item.ordinal <= 0
    ):
        raise EosElectronicApprovalInventoryError("ordinal must be a positive integer")
    if _OPERATION_IDENTITY.fullmatch(item.document_type_code) is None:
        raise EosElectronicApprovalInventoryError("invalid document type code")
    if not item.display_name_ko.strip() or len(item.display_name_ko) > 120:
        raise EosElectronicApprovalInventoryError("invalid display name")
    if item.aggregate_class not in DOCUMENT_AGGREGATE_CLASSES:
        raise EosElectronicApprovalInventoryError("invalid aggregate class")
    if _DOMAIN_OWNER.fullmatch(item.domain_owner) is None:
        raise EosElectronicApprovalInventoryError("invalid domain owner")
    if item.amount_policy not in DOCUMENT_AMOUNT_POLICIES:
        raise EosElectronicApprovalInventoryError("invalid amount policy")
    if item.project_policy not in DOCUMENT_PROJECT_POLICIES:
        raise EosElectronicApprovalInventoryError("invalid project policy")
    if item.privacy_classification not in DOCUMENT_PRIVACY_CLASSES:
        raise EosElectronicApprovalInventoryError("invalid privacy classification")
    if item.activation_state not in DOCUMENT_ACTIVATION_STATES:
        raise EosElectronicApprovalInventoryError("invalid activation state")
    expected_contract = _CURRENT_CONTRACTS[item.aggregate_class]
    if item.current_contract != expected_contract:
        raise EosElectronicApprovalInventoryError("aggregate contract mismatch")
    if item.aggregate_class == "AMOUNT_PROPOSAL" and item.amount_policy != "REQUIRED":
        raise EosElectronicApprovalInventoryError("amount proposal must require amount")
    if (
        item.aggregate_class == "PROJECT_APPLICATION"
        and item.project_policy != "REQUIRED"
    ):
        raise EosElectronicApprovalInventoryError(
            "project application must require Project"
        )
    if (
        item.aggregate_class in {"NON_FINANCIAL_APPROVAL", "DOMAIN_REPORT"}
        and item.amount_policy == "REQUIRED"
    ):
        raise EosElectronicApprovalInventoryError(
            "non-financial aggregate cannot require amount"
        )
    if item.activation_state == "DESIGN_CANDIDATE" and not item.activation_blockers:
        raise EosElectronicApprovalInventoryError(
            "design candidate must retain blocker"
        )
    if any(
        not blocker or blocker != blocker.upper()
        for blocker in item.activation_blockers
    ):
        raise EosElectronicApprovalInventoryError("invalid activation blocker")


validate_electronic_approval_inventory(ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY)


__all__ = (
    "DOCUMENT_ACTIVATION_STATES",
    "DOCUMENT_AGGREGATE_CLASSES",
    "DOCUMENT_AMOUNT_POLICIES",
    "DOCUMENT_PRIVACY_CLASSES",
    "DOCUMENT_PROJECT_POLICIES",
    "ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY",
    "ElectronicApprovalInventoryItem",
    "EosElectronicApprovalInventoryError",
    "electronic_approval_inventory_digest",
    "validate_electronic_approval_inventory",
)
