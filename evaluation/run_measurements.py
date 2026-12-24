"""Retrieval, answer, cost and boundary measurements. Uses the project's own modules. usage: rebuild.py <project> <docs.zip> <outdir> <t7|t8t10|t9|t11bge|t11hashed>"""
import sys,os,re,json,math,time,random,zipfile,ast,logging,collections
sys.stdout.reconfigure(encoding='utf-8'); P,DOCS,OUT,PART=sys.argv[1:5]; os.chdir(P); sys.path.insert(0,P)
import numpy as np; logging.disable(logging.CRITICAL)
from core.embedding_service import EmbeddingService as E
from core.document_ingestion import DocumentIngestionEngine as D, chunk_text, assign_cluster_id
from core.llm_service import LLMService as L
from core.auth_service import AuthService as A
from verification.hallucination import HallucinationChecker as HC
from verification.boundary_validation import IVFBoundaryValidator as V
from database.qdrant_repository import QdrantRepository
from crypto.encryption import encrypt_aes_gcm,decrypt_aes_gcm
from crypto.hashing import sha256_hex
from config.settings import get_settings
import mmr.proof as MP; from mmr.cloud_mmr import CloudMMR
from database.schemas import EncryptedChunkRecord,ChunkMetadata
REC=lambda **k:EncryptedChunkRecord(point_id='p',encrypted_content='',nonce='',metadata=ChunkMetadata(),**k)
KEY=get_settings().DEFAULT_ENCRYPTION_KEY; rng=random.Random(42); np.random.seed(42); R={}
real=E.get_model(); assert real!='MOCK_MODEL','neural model not loaded'
R['model']=E._model_name
def use(n): E._model=real if n=='bge' else 'MOCK_MODEL'; E._cache.clear()
def lit(f,n):
    for x in ast.walk(ast.parse(open(f,encoding='utf-8').read())):
        t=x.targets[0] if isinstance(x,ast.Assign) else getattr(x,'target',None)
        if getattr(t,'id','')==n: return ast.literal_eval(x.value)
docs=lit('seed_qdrant_data.py','SAMPLE_DOCUMENTS')+lit('seed_8_orgs.py','DOCUMENTS')
seed=[(d['org_id'],d['doc_id'],i,c) for d in docs for i,c in enumerate(chunk_text(d['text'],500,50))]
per=collections.Counter(s[0] for s in seed); R['corpus']={'chunks':len(seed),'tenants':len(per),'per_tenant':dict(per)}; print(R['corpus'])
STOP=set('the and for with that this are was were from have has not all any can must will into its their been than then when which use used using such per via our your you may each other also'.split())
tok=lambda t:[w for w in re.findall(r'[a-z0-9]+',t.lower()) if len(w)>2 and w not in STOP]
def ranked(chunks):
    df=collections.Counter(w for c in chunks for w in set(tok(c))); n=len(chunks)
    return [sorted(set(tok(c)),key=lambda w:(-math.log(n/df[w]),w)) for c in chunks]
def save(): json.dump(R,open(OUT+f'/{PART}.json','w'),indent=1)
def pct(a): return round(float(np.median(a)),4),round(float(np.percentile(a,95)),4)
def live(org,ds,v,qv,req):
    """Complete check of the live path: client-held roots, counts and cells for the whole response, then decryption"""
    from verification.trusted_store import TrustedStore
    a=TrustedStore.audit(repo.get_collection_name(org),ds); assert a.integrity_ok and not a.missing_chunks and not a.incomplete_cells,a
    assert v.verify_query_boundary(qv,a.populated_cells+[c for c in req if c not in a.populated_cells])['is_complete']; out=[]
    for d in ds[:5]:
        t=decrypt_aes_gcm(d['encrypted_content'],d['nonce'],KEY); assert sha256_hex(t)==d['chunk_hash']; out.append(t)
    return out
def gates(ds,v,qv,req):
    MPc=MP._CLOUD_PROOF_CACHE; MPc.clear(); out=[]
    for d in ds:
        p=MP.TwoTierInclusionProof.model_validate(d['proof_path']); assert MP.verify_two_tier_proof(p,p.expected_cloud_root)
    v.verify_query_boundary(qv,req)
    for d in ds:
        t=decrypt_aes_gcm(d['encrypted_content'],d['nonce'],KEY); assert sha256_hex(t)==d['chunk_hash']; out.append(t)
    return out
rk=ranked([s[3] for s in seed]); terms=[]
for k,(s,r) in enumerate(zip(seed,rk)):
    terms.append((k,' '.join(r[:6])))
    if len(r)>=8: terms.append((k,' '.join(r[2:8])))
R['t7_queries']=len(terms)
repo=QdrantRepository()
if PART=='t7':
    R['t7']={}
    for emb in ('bge','hashed'):
        use(emb); D._INGESTION_CACHE.clear()
        for o in per: repo.delete_collection(o)
        vec=E.embed_batch([s[3] for s in seed]); v=V(1.5,OUT+f'/{PART}_c_{emb}.npy',OUT+f'/{PART}_r_{emb}.npy'); v.build_ivf_index(vec,list(range(len(seed))),6)
        for d in docs: D.process_and_ingest(d['text'],d['doc_id'],'admin_'+d['org_id'],d['org_id'],v,repo,filename=d['filename'])
        M={k:[] for k in('ordinary','score','docorder')}; nchk=0; same=0
        for k,q in terms:
            org,src=seed[k][0],seed[k][3]; qv=E.embed(q)
            idx=[i for i,s in enumerate(seed) if s[0]==org]; ordn=[seed[i][3] for i in sorted(idx,key=lambda i:-float(vec[i]@qv))]
            ds=repo.search_entire_documents(org,qv.tolist()); tx=gates(ds,v,qv,v.required_clusters(qv)[0]); nchk+=len(ds)
            sc=[t for _,t in sorted(zip([-d['score'] for d in ds],tx),key=lambda z:z[0])]; same+=sc==ordn
            for n,l in(('ordinary',ordn),('score',sc),('docorder',tx)):
                r=l.index(src)+1; h=r<=5; M[n].append((h,h/5,1/r,1/math.log2(r+1) if h else 0))
        R['t7'][emb]={n:dict(zip(('R5','P5','MRR','nDCG5'),np.round(np.mean(m,0),4).tolist())) for n,m in M.items()}|{'verified_chunks':nchk,'identical_ranking_pct':round(100*same/len(terms),1)}
        print('T7',emb,R['t7'][emb])
    save()
if PART in('t8t10','t9'):
    # T8/T10: 200 distinct queries, multi-probe path, all gates, bge
    use('bge'); D._INGESTION_CACHE.clear()
    for o in per: repo.delete_collection(o)
    v=V(1.5,OUT+f'/{PART}_c.npy',OUT+f'/{PART}_r.npy')
    v.build_ivf_index(E.embed_batch([s[3] for s in seed]),list(range(len(seed))),6)
    for d in docs: D.process_and_ingest(d['text'],d['doc_id'],'admin_'+d['org_id'],d['org_id'],v,repo,filename=d['filename'])
if PART=='t8t10':
    qs=[]; seen=set()
    while len(qs)<200:
        k=rng.randrange(len(seed)); w=rk[k][:14]; q=' '.join(rng.sample(w,min(5,len(w))))
        if q not in seen: seen.add(q); qs.append((k,q))
    T=collections.defaultdict(list); G={'ordinary':[],'privacy':[]}; same=0
    def run(priv,org,q):
        E._cache.clear(); t0=time.perf_counter(); qv=E.embed(q); t1=time.perf_counter()
        req=v.required_clusters(qv)[0]; ds=repo.multi_probe_ivf_search(org,qv.tolist(),req,5); t2=time.perf_counter()
        tx=live(org,ds,v,qv,req) if priv else [plain[d['chunk_id']] for d in ds[:5]]; t3=time.perf_counter()
        a=L.generate_response(q,tx); t4=time.perf_counter(); return tx,a,(t1-t0,t2-t1,t3-t2,t4-t3,t4-t0)
    plain={}
    for o in per:
        for d in repo.search_entire_documents(o): plain[d['chunk_id']]=decrypt_aes_gcm(d['encrypted_content'],d['nonce'],KEY)
    for k,q in qs[:10]: run(True,seed[k][0],q)
    for n,(k,q) in enumerate(qs):
        res={}
        for p in ((0,1) if n%2 else (1,0)): res[p]=run(bool(p),seed[k][0],q)
        same+=res[0][1]==res[1][1]
        for p,nm in((0,'ordinary'),(1,'privacy')):
            T[nm].append([x*1000 for x in res[p][2]]); G[nm].append(HC.calculate_grounding(res[p][1],[{'text':t} for t in res[p][0]]))
    R['t8']={n:{'mean':round(float(np.mean(g)),4),'n':len(g)} for n,g in G.items()}|{'identical_answers':same}
    R['t10']={n:{s:{'mean':round(float(np.mean(c)),4),'p95':round(float(np.percentile(c,95)),4)} for s,c in zip(('embed','search','gates2_4','synth','e2e'),np.array(t).T)} for n,t in T.items()}
    print('T8',R['t8']);print('T10',json.dumps(R['t10'])); save()
if PART=='t9':
    # T9
    R['t9']={}
    def org_mmr(n,texts=None):
        ch=[REC(chunk_id=f'c{i}',doc_id=f'd{i%10}',user_id=f'u{i%10}',org_id='o',chunk_index=i,chunk_hash=sha256_hex(f'text {i}')) for i in range(n)]
        return CloudMMR('o').build_from_chunks(ch)
    for n in(100,1000,10000):
        m=org_mmr(n); ids=rng.sample(range(n),100); pr=[m.get_two_tier_proof(f'u{i%10}',f'c{i}') for i in ids]
        sib=np.mean([len(p.user_proof.sibling_path)+len(p.cloud_proof.cloud_sibling_path) for p in pr]); a=[];b=[]
        for _ in range(20):
            for p in pr:
                MP._CLOUD_PROOF_CACHE.clear(); t=time.perf_counter(); ok=MP.verify_two_tier_proof(p,m.cloud_root); a.append((time.perf_counter()-t)*1e3); assert ok
                t=time.perf_counter(); MP.verify_two_tier_proof(p,m.cloud_root); b.append((time.perf_counter()-t)*1e3)
        R['t9'][f'mmr_{n}']={'siblings':round(float(sib),2),'cold_med_p95':pct(a),'cached_med_p95':pct(b)}
    e=encrypt_aes_gcm('A'*500,KEY); a=[]
    for _ in range(5000): t=time.perf_counter(); decrypt_aes_gcm(e.ciphertext_b64,e.nonce_b64,KEY); a.append((time.perf_counter()-t)*1e3)
    R['t9']['aes_500B']=pct(a); qv=E.embed('credential rotation'); a=[]
    for _ in range(3000): t=time.perf_counter(); v.verify_query_boundary(qv,list(range(6))); a.append((time.perf_counter()-t)*1e3)
    R['t9']['dbv_6cells']=pct(a); pool=[d for o in per for d in repo.search_entire_documents(o)]; pool+=pool
    for n in(5,22,50):
        a=[]
        for _ in range(500):
            ds=rng.sample(pool,n); t=time.perf_counter(); gates(ds,v,qv,list(range(6))); a.append((time.perf_counter()-t)*1e3)
        R['t9'][f'gates_{n}']=pct(a)
    print('T9',json.dumps(R['t9'])); save()
if PART.startswith('t11'):
    # T11/T12
    z=zipfile.ZipFile(DOCS); names=sorted(n for n in z.namelist() if '/library/' in n and n.endswith('.txt')); random.Random(42).shuffle(names); extra=[]
    for n in names:
        extra+=[c for c in chunk_text(z.read(n).decode('utf-8','replace'),500,50) if len(tok(c))>=6][:40]
        if len(extra)>=1828: break
    big=[s[3] for s in seed]+extra[:1828]; br=ranked(big); pick=rng.sample(range(len(big)),400); bq=[' '.join(br[i][:6]) for i in pick]
    R['big']={'chunks':len(big),'queries':len(bq)}; import faiss
    class HN:
        """HNSW index (faiss IndexHNSWFlat, M=16, efConstruction=100, efSearch=64) on unit vectors"""
        def __init__(s,X,ids): s.ids=np.asarray(ids); s.h=faiss.IndexHNSWFlat(X.shape[1],16,faiss.METRIC_INNER_PRODUCT); s.h.hnsw.efConstruction=100; s.h.hnsw.efSearch=64; s.h.add(X[ids].astype('float32'))
        def knn_query(s,q,k): d,l=s.h.search(np.atleast_2d(q).astype('float32'),int(k)); return s.ids[l],d
    hn=HN
    R['t11']=[]; R['t12']=[]
    for emb in(PART[3:],):
        use(emb); t=time.time(); X=E.embed_batch(big); Q=E.embed_batch(bq); print(emb,'embedded',round(time.time()-t,1),'s',flush=True)
        top=np.argsort(-(Q@X.T),1)[:,:5]; gl=hn(X,np.arange(len(X))); G10=gl.knn_query(Q,k=10)[0]
        for C in(6,16):
            v=V(1.5,OUT+f'/{PART}_c.npy',OUT+f'/{PART}_r.npy'); lab=v.build_ivf_index(X,list(range(len(X))),C); sz=np.bincount(lab,minlength=C)
            hs={c:hn(X,np.where(lab==c)[0]) for c in range(C)}; pc={(i,c):hs[c].knn_query(Q[i],k=min(5,sz[c]))[0][0] for i in range(400) for c in range(C)}
            for lam in(.1,.25,.5,1,1.2,1.5):
                v.margin_factor=lam; req=[v.required_clusters(q)[0] for q in Q]
                rec=np.mean([np.isin(lab[top[i]],r).mean() for i,r in enumerate(req)]); om=det=0
                for i,r in enumerate(req):
                    for c in r: om+=1; det+=not v.verify_query_boundary(Q[i],[x for x in r if x!=c])['is_complete']
                R['t11'].append([emb,C,lam,round(float(np.mean([len(r) for r in req])),2),round(float(np.mean([sz[r].sum()/len(X) for r in req])),3),round(float(rec),3),det,om])
                if lam in(.1,.25,1.5):
                    chk=lambda i,cells:v.verify_query_boundary(Q[i],[int(c) for c in cells])['is_complete']
                    fa=np.mean([not chk(i,set(lab[G10[i]])) for i in range(400)]); fp=np.mean([not chk(i,r) for i,r in enumerate(req)]); rr=[]
                    for i,r in enumerate(req):
                        c=np.concatenate([pc[i,x] for x in r]); best=c[np.argsort(-(X[c]@Q[i]))[:5]]; rr.append(len(set(best)&set(top[i]))/5)
                    lz=np.mean([not chk(i,[r[0]]) for i,r in enumerate(req)]); R['t12'].append([emb,C,lam]+[round(float(100*x),1) for x in(fa,fp)]+[round(float(np.mean(rr)),3),round(float(100*lz),1)])
        save()
    for k in('t11','t12'):
        print(k); [print(*r) for r in R[k]]
print('DONE')
