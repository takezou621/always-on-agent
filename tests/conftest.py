import os
import tempfile

os.environ["AOA_DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["AOA_LLM_PROVIDER"] = "mock"

import pytest  # noqa: E402

from always_on_agent.config import Settings, reset_settings  # noqa: E402
from always_on_agent.db import init_db, reset_engine, session_factory  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _db():
    reset_settings(Settings(database_url=os.environ["AOA_DATABASE_URL"], llm_provider="mock"))
    reset_engine()
    init_db()
    yield


@pytest.fixture()
def db():
    s = session_factory()()
    try:
        yield s
    finally:
        # clean tables between tests
        from always_on_agent.models import Base
        for table in reversed(Base.metadata.sorted_tables):
            s.execute(table.delete())
        s.commit()
        s.close()
