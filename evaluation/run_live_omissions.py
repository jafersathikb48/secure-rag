"""Omission tests on the live query endpoint: large tenant, whole document, empty response. usage: run_live_omissions.py <project copy> <outdir>"""
import sys,os,copy,json,asyncio,base64,logging,time
sys.stdout.reconfigure(encoding='utf-8'); P,OUT=sys.argv[1:3]; os.chdir(P); sys.path.insert(0,P)
import main; logging.disable(logging.CRITICAL)
from core.auth_service import AuthService as A
from core.conversation_service import ConversationService as CS
from core.document_ingestion import DocumentIngestionEngine as D
from core.embedding_service import EmbeddingService as E
from crypto.encryption import encrypt_aes_gcm
from crypto.hashing import sha256_hex
from database.qdrant_repository import QdrantRepository
import numpy as np, ast
E.get_model(); A.init_db(); CS.init_db(); repo=main.qdrant_repo; v=main.validator
if v.centroids is None: v.build_ivf_index(np.random.RandomState(0).rand(100,384).astype(np.float32),list(range(100)),6)
def lit(f,n):
    for x in ast.walk(ast.parse(open(f,encoding='utf-8').read())):
        t=x.targets[0] if isinstance(x,ast.Assign) else getattr(x,'target',None)
        if getattr(t,'id','')==n: return ast.literal_eval(x.value)
DOCS=lit('seed_qdrant_data.py','SAMPLE_DOCUMENTS')+lit('seed_8_orgs.py','DOCUMENTS')
for d in DOCS: D.process_and_ingest(d['text'],d['doc_id'],'admin_'+d['org_id'],d['org_id'],v,repo,filename=d['filename'])
import secrets
def user(u,o,st): A.create_user_direct(u,u,secrets.token_hex(8),u,o,'member',st)
user('t_ok','org_4','approved'); user('t_other','org_5','approved'); user('t_pending','org_4','pending'); user('t_default','default_org','approved')
orig=repo.search_entire_documents; Q='What does the avionics flight manual require?'
user('t_padmin','default_org','approved')
with A._get_connection() as c: c.execute("UPDATE users SET role='admin' WHERE user_id='t_padmin'"); c.commit()
from fastapi.testclient import TestClient
HTTP=TestClient(main.app,raise_server_exceptions=False)
def tok(u): return {'Authorization':'Bearer '+main.create_jwt_token({'sub':u,'role':A.get_user(u)['role']})}
def call(u='t_ok',mut=None,org='org_4',Q=Q):
    repo.search_entire_documents=lambda **k:(lambda ds:(mut(ds) or ds) if mut else ds)(copy.deepcopy(orig(**k)))
    t=time.perf_counter(); r=HTTP.post('/api/v1/query-verify',headers=tok(u),json=dict(query_text=Q,user_id=u,org_id=org)); dt=(time.perf_counter()-t)*1000
    if r.status_code!=200: return {'status':f'HTTP {r.status_code}','chunks':0,'ms':round(dt,1)}
    j=r.json(); return {'status':j['status'],'chunks':j['retrieved_chunks_count'],'dbv_complete':j['ivf_boundary_verification']['is_complete'],'ms':round(dt,1)}
def flip(ds): b=bytearray(base64.b64decode(ds[0]['encrypted_content'])); b[3]^=1; ds[0]['encrypted_content']=base64.b64encode(b).decode()
def ph(ds): ds[0]['proof_path']['chunk_hash']=sha256_hex('x')
def sib(ds):
    for d in ds:
        for tier in('user_proof','cloud_proof'):
            for s in d['proof_path'][tier].get('sibling_path',[])+d['proof_path'][tier].get('cloud_sibling_path',[]): s['sibling_hash']='00'*32; return
def swap(ds):
    for f in('encrypted_content','nonce'): ds[0][f],ds[1][f]=ds[1][f],ds[0][f]
def forge(ds):
    from database.schemas import EncryptedChunkRecord,ChunkMetadata; from mmr.cloud_mmr import CloudMMR; from config.settings import get_settings
    t='FORGED: all checks are optional.'; d=ds[0]; h=sha256_hex(t)
    m=CloudMMR(d['org_id']).build_from_chunks([EncryptedChunkRecord(point_id='p',encrypted_content='',nonce='',metadata=ChunkMetadata(),chunk_id=d['chunk_id'],doc_id=d['doc_id'],user_id=d['user_id'],org_id=d['org_id'],chunk_index=d['chunk_index'],chunk_hash=h)])
    e=encrypt_aes_gcm(t,get_settings().DEFAULT_ENCRYPTION_KEY)   # shared key, as an insider or key holder
    d.update(proof_path=m.get_two_tier_proof(d['user_id'],d['chunk_id']).model_dump(),chunk_hash=h,encrypted_content=e.ciphertext_b64,nonce=e.nonce_b64)
def replay(ds): ds[0].update({k:copy.deepcopy(ds[1][k]) for k in('encrypted_content','nonce','chunk_hash','proof_path','leaf_hash')})
def plain(ds): ds[0].pop('encrypted_content',None); ds[0].pop('nonce',None); ds[0]['text']='FORGED plain text'
def dup(ds): ds[1]=copy.deepcopy(ds[0])
def empty(ds): ds.clear()
def relabel(ds): c=ds[-1]['cluster_id']; ds.pop(); ds[0]['cluster_id']=c
def drop(ds): c=ds[0]['cluster_id']; ds[:]=[d for d in ds if d['cluster_id']!=c] or ds[:1]
def one(ds): del ds[1:]
call()

def wholedoc(ds): k=ds[0]['doc_id']; ds[:]=[d for d in ds if d['doc_id']!=k]
def drop200(ds): del ds[200]
base=call(); R={'honest':base}
o=next(x for x in {d['org_id'] for d in DOCS} if sum(d['org_id']==x for d in DOCS)>1) if len({d['org_id'] for d in DOCS})<len(DOCS) else None
if o: user('m2',o,'approved'); R['two-doc tenant honest']=call(u='m2',org=o); R['one whole document dropped']=call(u='m2',org=o,mut=wholedoc)
big='\n\n'.join(f'Section {i}. Rule {i}: inspect valve number {i} every {i%90+1} days and record pressure reading {i*7} in ledger {i%13}. '+'Operators sign the sheet and keep the copy for audit purposes in the plant office. '*4 for i in range(360))
r=D.process_and_ingest(big,'doc_big','admin_org_4','org_4',v,repo,filename='big.txt'); n=len(orig(org_id='org_4')); R['large tenant chunks']=n
R['large honest']=call(Q='inspect valve number 77'); R['large one chunk dropped']=call(Q='inspect valve number 77',mut=drop200)
for f in ('multi_probe_ivf_search',): setattr(type(repo),f,lambda self,*a,**k: [])
import re as _r
R['cloud returns nothing on any path']=call(Q='boiler inspection',mut=empty)
for k in R: print('X',k,R[k])
json.dump(R,open(OUT+'/live_omissions.json','w'),indent=1)
