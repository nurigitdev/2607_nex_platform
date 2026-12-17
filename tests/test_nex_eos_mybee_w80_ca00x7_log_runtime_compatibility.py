from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from nex_eos import dependencies
from nex_eos.app import create_eos_app


def test_eos_log_routes_accept_partial_database_runtime(monkeypatch) -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")

    class Runtime:
        session_factory = sessionmaker(bind=engine)

    monkeypatch.setattr(
        dependencies,
        "build_eos_database_runtime",
        lambda **_kwargs: Runtime(),
    )

    try:
        app = create_eos_app(
            environ={
                "NEX_EOS_SERVICE_ID": "nex-eos",
                "NEX_PROFILE": "test",
                "NEX_VERSION": "w80-ca00x7",
                "NEX_BUILD_SHA": "w80ca00x7",
                "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "TEST_MOCK",
                "NEX_EOS_DATABASE_URL": "sqlite+pysqlite:///:memory:",
            }
        )
    finally:
        engine.dispose()

    paths = {route.path for route in app.routes}
    assert "/internal/v1/operations/logs" in paths
    assert "/internal/v1/operations/logs/{log_id}" in paths
    assert "/internal/v1/service-logs/retention/purge" in paths
