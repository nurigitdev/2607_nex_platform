"""Reuse the actual three-owner admission gate; never write public business data."""

import os

import pytest
import test_platform_mybee_w80_ca00za9h2_postgres as admission_gate
from nex_hr.owner_authority_client import HrOwnerAuthorityError
from nex_runtime.hr_historical_authority_contracts import HrHistoricalRosterAuthority
from test_nex_eos_mybee_w80_ca00za9h3_history_resolution import (
    approve_source,
    historical_input,
    history_runtime,
    resolve,
)
from test_nex_hr_mybee_w80_ca00za9h3_historical_receipts import client, collect


@pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9H3_POSTGRES") != "1",
    reason="Explicit three-owner historical workforce PostgreSQL gate is disabled",
)
@pytest.mark.parametrize("version", (1, 2))
def test_actual_owner_resolution_and_hr_consumption(
    record_property, monkeypatch, version
):
    def exercise(runtime):
        source, query = historical_input(runtime, version=version)
        approve_source(runtime, source)
        result = resolve(runtime, query)
        assert result["history_complete"] is (version == 2)
        owner = client(runtime)
        if version == 1:
            with pytest.raises(HrOwnerAuthorityError) as error:
                collect(runtime, query, owner)
            assert error.value.code == "HR_AUTHORITY_INCOMPLETE"
        pages = collect(
            runtime, query.model_copy(update={"employee_ref": "worker"}), owner
        )
        assert isinstance(pages[0], HrHistoricalRosterAuthority)
        assert pages[0].history_complete and pages[0].period_complete
        before = pages[0].source_hash
        runtime.engine.dispose()
        assert (
            collect(
                runtime, query.model_copy(update={"employee_ref": "worker"}), owner
            )[0].source_hash
            == before
        )
        record_property("historical_source_version", str(version))
        record_property("hr_consumer", "STRICT_V2_REAL_EOS_COMPONENT_RESPONSE")
        record_property(
            "source_authority", "PUBLIC_AE_DRAFT_SUBMIT_REAL_WC_EOS_APPROVAL"
        )
        record_property("current_history_mutation", "NONE")
        record_property("installed_signed_acceptance", "NOT_GRANTED")

    monkeypatch.setattr(admission_gate, "build_runtime", history_runtime)
    monkeypatch.setattr(admission_gate, "exercise_public_approval", exercise)
    admission_gate.test_actual_postgres_public_history_review_reconnect_and_zero_residue(
        record_property, "approve"
    )
