import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Add backend directory to sys.path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

# Point the app at a throwaway database BEFORE anything from `app` is imported:
# the engine is created at import time, and startup runs migrations against it.
_test_db_dir = tempfile.mkdtemp(prefix="expense-tracker-tests-")
atexit.register(shutil.rmtree, _test_db_dir, ignore_errors=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_test_db_dir}/test.db"
os.environ["OWN_ACCOUNTS_FILE"] = f"{_test_db_dir}/no-own-accounts.json"
os.environ["ALLOWED_HOSTS"] = "testserver"  # the name the test client calls the server by

from app.core.database import Base, get_db
from app.main import app
from app.models.device import Device
from app.core.config import settings
from app.core.database import engine as app_engine

if not str(app_engine.url.database).startswith(_test_db_dir):
    raise RuntimeError(f"Refusing to run tests against {app_engine.url}")

@pytest.fixture(scope="session")
def engine():
    return create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

@pytest.fixture(scope="session")
def TestingSessionLocal(engine):
    return sessionmaker(autocommit=False, autoflush=False, bind=engine)

@pytest.fixture(scope="function")
def db(engine, TestingSessionLocal):
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    
    # Pre-seed the bootstrap device for testing
    device = Device(
        id=settings.BOOTSTRAP_DEVICE_ID,
        name="Test Phone Companion",
        secret=settings.BOOTSTRAP_DEVICE_SECRET,
        is_active=True
    )
    session.add(device)
    session.commit()
    
    yield session
    
    session.close()
    Base.metadata.drop_all(bind=engine)

@pytest.fixture(scope="function")
def client(db):
    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
