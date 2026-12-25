"""The query endpoint must refuse a response that the vector database changed."""
import base64
import copy
import os

import pytest
from fastapi.testclient import TestClient

import main
from config.settings import get_settings
from crypto.encryption import encrypt_aes_gcm
from crypto.hashing import sha256_hex
from database.schemas import ChunkMetadata, EncryptedChunkRecord
from mmr.cloud_mmr import CloudMMR

client = TestClient(main.app)
ORG, USER = "org_healthcare_plus", "usr_clinical_director"
TEXT = " ".join(f"Rule {i}: ward {i} is inspected every {i + 2} days and the result is written in ledger {i * 7}." for i in range(40))


@pytest.fixture(scope="module", autouse=True)
def ward_rules(seeded_app):
    body = {"text": TEXT, "doc_id": "doc_wards", "user_id": USER, "org_id": ORG, "filename": "wards.txt"}
    assert client.post("/api/v1/ingest-text", json=body).status_code == 200


@pytest.fixture
def ask(monkeypatch):
    monkeypatch.setattr(get_settings(), "ALLOW_UNAUTHENTICATED_DEV", False)
    login = client.post("/api/v1/auth/login", json={"username": USER, "password": os.environ["DEMO_PASSWORD"]}).json()
    original = main.qdrant_repo.search_entire_documents

    def run(change=None):
        def search(**kwargs):
            docs = copy.deepcopy(original(**kwargs))
            assert len(docs) > 2
            if change:
                change(docs)
            return docs

        monkeypatch.setattr(main.qdrant_repo, "search_entire_documents", search)
        body = {"query_text": "How often is ward 3 inspected?", "user_id": USER, "org_id": ORG}
        res = client.post("/api/v1/query-verify", json=body, headers={"Authorization": f"Bearer {login['token']}"})
        assert res.status_code == 200, res.text
        return res.json()

    return run


def flip_bit(docs):
    raw = bytearray(base64.b64decode(docs[0]["encrypted_content"]))
    raw[3] ^= 1
    docs[0]["encrypted_content"] = base64.b64encode(raw).decode()


def copy_record(docs):
    for name in ("encrypted_content", "nonce", "chunk_hash", "proof_path"):
        docs[0][name] = copy.deepcopy(docs[1][name])


def send_plaintext(docs):
    del docs[0]["encrypted_content"], docs[0]["nonce"]
    docs[0]["text"] = "Forged text."


def forge_proof(docs):
    """A new chunk with its own valid proof, encrypted with the real key."""
    doc, text = docs[0], "Forged text."
    record = EncryptedChunkRecord(
        point_id="p", encrypted_content="", nonce="", metadata=ChunkMetadata(), chunk_id=doc["chunk_id"], doc_id=doc["doc_id"],
        user_id=doc["user_id"], org_id=doc["org_id"], chunk_index=doc["chunk_index"], chunk_hash=sha256_hex(text),
    )
    tree = CloudMMR(doc["org_id"]).build_from_chunks([record])
    sealed = encrypt_aes_gcm(text, get_settings().DEFAULT_ENCRYPTION_KEY)
    doc.update(
        proof_path=tree.get_two_tier_proof(doc["user_id"], doc["chunk_id"]).model_dump(), chunk_hash=sha256_hex(text),
        encrypted_content=sealed.ciphertext_b64, nonce=sealed.nonce_b64,
    )


def drop_chunk(docs):
    docs.pop()


def test_unchanged_response_is_accepted(ask):
    assert ask()["status"] == "SUCCESS"


@pytest.mark.parametrize("change", [flip_bit, copy_record, send_plaintext, forge_proof])
def test_changed_response_is_refused(ask, change):
    res = ask(change)
    assert res["status"] == "MMR_TAMPERED"
    assert "Forged text" not in str(res)


def test_missing_chunk_is_refused(ask):
    assert ask(drop_chunk)["status"] == "IVF_BOUNDARY_INCOMPLETENESS"


@pytest.fixture
def flashrank(monkeypatch):
    """Run the FlashRank step on the test database, without downloading its model."""
    from core import langchain_retriever

    class KeepOrder:
        def compress_documents(self, documents, query):
            return documents

    monkeypatch.setattr(langchain_retriever, "_get_qdrant_client", lambda *_: main.qdrant_repo.client)
    monkeypatch.setattr(langchain_retriever, "_get_compressor", KeepOrder)


def flashrank_picks(res):
    return res["query_enhancements"]["langchain_pipeline"]["top_chunks"]


def test_flashrank_picks_come_from_checked_chunks(ask, flashrank):
    picks = flashrank_picks(ask())
    assert picks and all("ward" in text for text in picks)


def test_flashrank_ignores_text_added_by_the_database(ask, flashrank):
    db, name = main.qdrant_repo.client, main.qdrant_repo.get_collection_name(ORG)
    ids = [point.id for point in db.scroll(name, limit=100)[0]]
    db.set_payload(name, payload={"text": "Forged text."}, points=ids)
    try:
        res = ask()
    finally:
        db.delete_payload(name, keys=["text"], points=ids)
    assert flashrank_picks(res)
    assert "Forged text" not in str(res)


def test_flashrank_refuses_a_changed_chunk(flashrank):
    from core.langchain_retriever import retrieve_optimized_chunks

    db, name = main.qdrant_repo.client, main.qdrant_repo.get_collection_name(ORG)
    point = db.scroll(name, limit=1)[0][0]
    db.set_payload(name, payload={"chunk_hash": "0" * 64}, points=[point.id])
    try:
        assert retrieve_optimized_chunks("How often is ward 3 inspected?", name) == []
    finally:
        db.set_payload(name, payload={"chunk_hash": point.payload["chunk_hash"]}, points=[point.id])


def test_blocked_query_reveals_nothing_from_the_other_organization(flashrank, monkeypatch):
    monkeypatch.setattr(get_settings(), "ALLOW_UNAUTHENTICATED_DEV", False)
    login = client.post("/api/v1/auth/login", json={"username": USER, "password": os.environ["DEMO_PASSWORD"]}).json()
    body = {"query_text": "What was the acquisition price of QuantumTech AI?", "user_id": USER, "org_id": "org_finance_corp"}
    res = client.post("/api/v1/query-verify", json=body, headers={"Authorization": f"Bearer {login['token']}"}).json()
    assert res["status"] == "ACL_VIOLATION"
    assert not flashrank_picks(res)
    assert "45 million" not in str(res) and "doc_org_finance_corp" not in str(res)


def test_shown_root_is_the_saved_one(ask):
    from verification.trusted_store import TrustedStore

    roots = {d.cloud_root for d in TrustedStore.documents(main.qdrant_repo.get_collection_name(ORG)).values()}
    assert ask()["verification_breakdown"]["integrity"]["enterprise_root"] in roots


def test_organization_without_documents_is_not_reported_as_tampered():
    body = {"query_text": "What is in my documents?", "user_id": "usr_admin_root", "org_id": "org_without_documents"}
    res = client.post("/api/v1/query-verify", json=body).json()
    assert res["status"] == "SUCCESS"
    assert "No documents found" in res["answer"]
