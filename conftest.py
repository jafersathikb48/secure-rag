"""Test setup: in-memory Qdrant, hashed embeddings, no LLM keys and a temporary data folder."""
import os
import shutil
import tempfile

import pytest

ROOT = os.path.dirname(os.path.abspath(__file__))
WORK = tempfile.mkdtemp(prefix="secure_rag_tests_")

# Tests read files such as static/app.js by relative path, so expose them in the work folder.
shutil.copytree(os.path.join(ROOT, "static"), os.path.join(WORK, "static"))
shutil.copytree(os.path.join(ROOT, "core"), os.path.join(WORK, "core"))
os.chdir(WORK)

collect_ignore = ["smoke_test.py"]  # needs a running server

HAS_LLM = bool(os.environ.get("GROQ_API_KEY", "").strip())

TEST_ENV = {
    "QDRANT_MODE": "memory",
    "USE_MOCK_EMBEDDINGS": "true",
    "JWT_SECRET": "only-for-tests-0123456789abcdef0123456789abcdef",
    "ALLOW_UNAUTHENTICATED_DEV": "true",  # test_access.py and test_live_checks.py turn this off
    "ADMIN_PASSWORD": "AdminPass2026!",
    "DEMO_PASSWORD": "DemoPass2026!",
    "GROQ_API_KEY": os.environ.get("GROQ_API_KEY", ""),
    "GEMINI_API_KEY": "",
    "GOOGLE_API_KEY": "",
    "OPENAI_API_KEY": "",
    "SMTP_EMAIL": "",
    "SMTP_PASSWORD": "",
}
os.environ.update(TEST_ENV)

from core import auth_service, conversation_service  # noqa: E402

for module in (auth_service, conversation_service):
    module.DB_DIR = os.path.join(WORK, "storage_data")
    module.DB_PATH = os.path.join(module.DB_DIR, "auth.db")

# These check the wording and layout of written answers, which the offline answerer does not produce.
LLM_TESTS = {
    "test_04_history_aware_query_and_compact_retrieval",
    "test_05_security_verification_modal_payload_integrity",
    "test_02_single_document_summary_hierarchical",
    "test_04_format_instructions_markdown_table",
    "test_05_combined_multiple_instructions",
}


def pytest_collection_modifyitems(items):
    if HAS_LLM:
        return
    for item in items:
        if item.name in LLM_TESTS:
            item.add_marker(pytest.mark.skip(reason="needs GROQ_API_KEY"))


SAMPLE = (
    "SYSTEM OVERVIEW. "
    "The platform stores document chunks encrypted with AES-256-GCM and commits each chunk hash to a Merkle Mountain Range. "
    "Each query passes five verification gates before an answer is generated.\n\n"
    "EVALUATION RESULTS. "
    "Tampering tests rejected every modified ciphertext. Verification adds less than one millisecond per query. "
    "Decryption returned the original text for all samples.\n\n"
    "ACCESS CONTROL. "
    "Users belong to one organization and an administrator approves each account. "
    "All VPN credentials must be rotated every 30 days."
)
FINANCE = "ACQUISITIONS. The acquisition price of QuantumTech AI was 45 million dollars, paid in cash."


def restore_architect():
    """Create the approved user again, since some tests delete and re-register it."""
    from core.auth_service import AuthService

    with AuthService._get_connection() as conn:
        conn.execute("DELETE FROM users WHERE email = 'architect_psg@example.com' OR username = 'architect_psg'")
        conn.commit()
    AuthService.create_user_direct(
        user_id="usr_architect_psg_655732",
        username="architect_psg",
        password="ArchitectPass2026!",
        full_name="Lead Architect",
        org_id="psg",
        role="member",
        status="approved",
        email="architect_psg@example.com",
    )


@pytest.fixture(scope="module", autouse=True)
def approved_architect(seeded_app):
    restore_architect()


@pytest.fixture(scope="session", autouse=True)
def seeded_app():
    """Start the app once, with an approved user and one document in the organizations the tests use."""
    from fastapi.testclient import TestClient

    import main
    os.environ.update(TEST_ENV)  # a local .env must not change test results
    with TestClient(main.app):
        restore_architect()
        client = TestClient(main.app)
        for org, user, text in (
            ("psg", "usr_architect_psg_655732", SAMPLE),
            ("org_finance_corp", "usr_finance_director", SAMPLE + "\n\n" + FINANCE),
        ):
            res = client.post("/api/v1/ingest-text", json={
                "text": text, "doc_id": f"doc_{org}", "user_id": user, "org_id": org, "filename": "overview.txt",
            })
            assert res.status_code == 200, res.text
        yield
    os.chdir(ROOT)
    shutil.rmtree(WORK, ignore_errors=True)
