"""DBAPI lifecycle unit tests; actual concurrent PostgreSQL is a separate gate."""

from types import SimpleNamespace

import pytest
from nex_runtime import database
from sqlalchemy.engine import make_url


@pytest.mark.parametrize("original", [False, True])
@pytest.mark.parametrize("failure", [None, "cursor", "execute"])
def test_connect_hook_is_transaction_neutral_and_restores_mode(
    monkeypatch, original, failure
):
    listeners, executed = [], []

    def listens_for(engine, name):
        assert name == "connect"
        return lambda callback: listeners.append(callback) or callback

    monkeypatch.setattr(database.event, "listens_for", listens_for)
    engine = SimpleNamespace(url=make_url("postgresql+psycopg://test@localhost/test"))
    database._install_statement_timeout(engine, 12000)

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, statement, parameters):
            assert connection.autocommit is True
            executed.append((statement, parameters))
            if failure == "execute":
                raise RuntimeError("configuration denied")

    class Connection:
        autocommit = original

        def cursor(self):
            assert self.autocommit is True
            if failure == "cursor":
                raise RuntimeError("cursor unavailable")
            return Cursor()

        def commit(self):
            pytest.fail("The hook must not commit a caller transaction")

        def rollback(self):
            pytest.fail("The hook must not roll back a caller transaction")

    connection = Connection()
    if failure:
        with pytest.raises(RuntimeError):
            listeners[0](connection, None)
    else:
        listeners[0](connection, None)
    assert connection.autocommit is original
    if failure != "cursor":
        assert executed == [
            ("SELECT set_config('statement_timeout', %s, false)", ("12000",))
        ]
