"""One existing-database transaction/lock for a company's attendance month."""

from contextlib import contextmanager

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import text


class BoundSessions:
    def __init__(self, session):
        self.session = session

    @contextmanager
    def __call__(self):
        yield self.session

    @contextmanager
    def begin(self):
        yield self.session


@contextmanager
def store_transaction(store, scope):
    with store._sessions.begin() as session:
        if session.get_bind().dialect.name == "postgresql":
            session.connection(execution_options={"isolation_level": "READ COMMITTED"})
            key = semantic_sha256_hash_ref(
                [
                    "hr-attendance-month",
                    scope["tenant_id"],
                    scope["company_id"],
                    str(scope["period_start"]),
                ]
            )
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
                {"key": key},
            )
        bound = type(store)(BoundSessions(session))
        bound._bound_session = session
        yield bound


def bind_source(source, store):
    return (
        source.in_session(store._bound_session)
        if hasattr(store, "_bound_session")
        else source
    )
