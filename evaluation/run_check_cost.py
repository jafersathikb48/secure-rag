"""Client-side cost of the complete live check. usage: run_check_cost.py <project copy> <outdir>"""
import sys,os,json,time,logging,tempfile
sys.stdout.reconfigure(encoding='utf-8'); P,OUT=sys.argv[1:3]; os.chdir(P); sys.path.insert(0,P); logging.disable(logging.CRITICAL)
import numpy as np
from database.qdrant_client import QdrantClientManager; QdrantClientManager._mode='local'   # on-disk trusted store
import verification.trusted_store as TS; TS.DB_PATH=os.path.join(tempfile.mkdtemp(),'t.db')
from verification.boundary_validation import IVFBoundaryValidator as V
from database.schemas import EncryptedChunkRecord,ChunkMetadata
from mmr.cloud_mmr import CloudMMR; from crypto.encryption import encrypt_aes_gcm,decrypt_aes_gcm; from crypto.hashing import sha256_hex
from config.settings import get_settings
K=get_settings().DEFAULT_ENCRYPTION_KEY; rs=np.random.RandomState(0); d=tempfile.mkdtemp(); v=V(1.5,d+'/c.npy',d+'/r.npy'); X=rs.rand(100,384).astype('float32'); v.build_ivf_index(X,list(range(100)),6)
q=X[0]; R={}
for n in (5,22,50):
    recs=[]
    for i in range(n):
        t=f'{i:04d} '+'A'*495; e=encrypt_aes_gcm(t,K)
        recs.append(EncryptedChunkRecord(point_id=str(i),chunk_id=f'c{i}',doc_id='d',org_id='o',user_id='u',chunk_index=i,encrypted_content=e.ciphertext_b64,nonce=e.nonce_b64,chunk_hash=sha256_hex(t),metadata=ChunkMetadata(),cluster_id=str(i%6)))
    m=CloudMMR('o').build_from_chunks(recs); docs=[]
    for r in recs: r.proof_path=m.get_two_tier_proof('u',r.chunk_id).model_dump(); docs.append(r.to_qdrant_payload())
    TS.TrustedStore.record(f'col{n}','u','d',m.cloud_root,[r.cluster_id for r in recs]); A=[]; B=[]
    for _ in range(1000):
        t0=time.perf_counter(); a=TS.TrustedStore.audit(f'col{n}',docs); assert a.integrity_ok and not a.missing_chunks and not a.incomplete_cells
        assert v.verify_query_boundary(q,a.populated_cells+[c for c in range(6) if c not in a.populated_cells])['is_complete']; t1=time.perf_counter()
        for x in docs: assert sha256_hex(decrypt_aes_gcm(x['encrypted_content'],x['nonce'],K))==x['chunk_hash']
        t2=time.perf_counter(); A.append((t1-t0)*1e3); B.append((t2-t0)*1e3)
    R[n]={'gates2_3':[round(float(np.percentile(A,p)),3) for p in(50,95)],'gates2_3_4':[round(float(np.percentile(B,p)),3) for p in(50,95)]}
print(R); json.dump(R,open(OUT+'/live_check_cost.json','w'),indent=1)
