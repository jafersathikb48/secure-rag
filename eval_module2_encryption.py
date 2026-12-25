import os
import json
import numpy as np
from scipy.stats import spearmanr
from crypto.encryption import encrypt_aes_gcm
from core.embedding_service import EmbeddingService

OUTPUT_DIR = "outfolder/module_2_encryption"
os.makedirs(OUTPUT_DIR, exist_ok=True)

def run():
    # 1. Encryption Overhead
    plaintext = "A" * 500 # 500 byte chunk
    encrypted = encrypt_aes_gcm(plaintext, "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef")
    ciphertext_size = len(encrypted.ciphertext_b64)
    plaintext_size = len(plaintext)
    overhead_ratio = (ciphertext_size - plaintext_size) / plaintext_size * 100

    # 2. Masking Rank Correlation
    query = "Enterprise Cloud Security"
    docs = [
        "Enterprise Cloud Security Directive 2026.",
        "Healthcare privacy protocol.",
        "VPN rotation guide.",
        "Kubernetes cluster setup.",
        "Cloud infrastructure.",
        "Security directive for employees.",
        "MFA requirement policy.",
        "Database encryption.",
        "Network firewall rules.",
        "AES-256 encryption standard."
    ]
    
    q_emb = EmbeddingService.embed(query)
    d_embs = EmbeddingService.embed_batch(docs)
    
    # True Ranking (Unmasked)
    true_scores = [float(np.dot(q_emb, d)) for d in d_embs]
    true_rank = np.argsort(true_scores)[::-1]

    # Small noise
    masked_q_orth = q_emb + np.random.normal(0, 0.01, q_emb.shape)
    orth_scores = [float(np.dot(masked_q_orth, d)) for d in d_embs]
    orth_rank = np.argsort(orth_scores)[::-1]

    # Large noise
    masked_q_dp = q_emb + np.random.normal(0, 0.5, q_emb.shape)
    dp_scores = [float(np.dot(masked_q_dp, d)) for d in d_embs]
    dp_rank = np.argsort(dp_scores)[::-1]

    rho_orth, _ = spearmanr(true_rank, orth_rank)
    rho_dp, _ = spearmanr(true_rank, dp_rank)

    results = {
        "encryption_overhead": {
            "plaintext_bytes": plaintext_size,
            "ciphertext_bytes": ciphertext_size,
            "overhead_ratio_pct": round(overhead_ratio, 2),
            "notes": "Base64 text length; AES-GCM itself adds 28 bytes (12-byte nonce and 16-byte tag)."
        },
        "masking_rank_correlation": {
            "spearman_small_noise": round(float(rho_orth), 3),
            "spearman_large_noise": round(float(rho_dp), 3),
            "notes": "Spearman correlation of the ranking after small (0.01) and large (0.5) Gaussian noise."
        }
    }

    with open(f"{OUTPUT_DIR}/encryption_metrics.json", "w") as f:
        json.dump(results, f, indent=4)
    
    print(f"[Module 2] Encryption metrics saved to {OUTPUT_DIR}/encryption_metrics.json")
    print(json.dumps(results, indent=2))

if __name__ == "__main__":
    run()