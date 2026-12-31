"""Optional payroll admission never becomes implicit HR authority."""

from datetime import timedelta

from nex_hr.readiness import HrRuntimeReadiness
from test_nex_hr_mybee_w80_ca00za9f_readiness import runtime
from test_nex_hr_mybee_w80_ca00za9p1_payroll_attendance import NOW
from test_nex_hr_mybee_w80_ca00za9p2_signed_payroll import keys as key_materials
from test_nex_hr_mybee_w80_ca00za9p2_signed_payroll import signed_unit


def test_payroll_readiness_is_optional_and_requires_active_purpose_key(request):
    keys = request.getfixturevalue("key_materials")
    service, *_ = signed_unit(keys)
    app, env, calls, requester = runtime()
    assert HrRuntimeReadiness(app, env, requester)()["ok"]
    env["NEX_HR_PAYROLL_REQUIRED"] = "1"
    calls.clear()
    assert not HrRuntimeReadiness(app, env, requester)()["ok"]
    assert not calls
    app.state.hr_signed_payroll_service = service
    result = HrRuntimeReadiness(app, env, requester)()
    assert result["ok"] and result["checks"]["payroll_purpose_admission"]
    service.signer = None
    assert not service.ready()
    service.clock = lambda: NOW + timedelta(days=2)
    assert not service.ready()
    assert not HrRuntimeReadiness(app, env, requester)()["ok"]


assert key_materials
