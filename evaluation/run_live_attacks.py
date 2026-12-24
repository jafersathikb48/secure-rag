"""Attacks sent over HTTP to the live query endpoint in main.py, with session tokens. usage: run_live_attacks.py <project copy> <outdir>"""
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
T=[('honest',{}),('A1 bit flip',dict(mut=flip)),('A2 proof hash',dict(mut=ph)),('A3 sibling',dict(mut=sib)),('A4 one cell dropped',dict(mut=drop)),('A4b all but one chunk dropped',dict(mut=one)),('A4c nothing returned by the exact path',dict(mut=empty)),('A4d chunk dropped, cell id relabelled',dict(mut=relabel)),('A5 other org',dict(u='t_other')),('A5b pending',dict(u='t_pending')),('A5c approved default_org member',dict(u='t_default')),('A5d platform administrator',dict(u='t_padmin')),('A6 swap ct+nonce',dict(mut=swap)),('A6b copied record',dict(mut=replay)),('A6c exact duplicate',dict(mut=dup)),('A7 forged proof',dict(mut=forge)),('A8 plaintext instead of ciphertext',dict(mut=plain))]
R={}
for n,k in T: R[n]=call(**k); print(n,R[n],flush=True)
# honest responses must not be rejected: three queries per document, every tenant
fa=[]; ms=[]; N=0
for d in DOCS:
    user('m_'+d['org_id'],d['org_id'],'approved'); w=d['text'].split()
    for a in (0,len(w)//3,2*len(w)//3): r=call(u='m_'+d['org_id'],org=d['org_id'],Q=' '.join(w[a:a+9])); N+=1; ms.append(r['ms']); fa+=[(d['doc_id'],r['status'])] if r['status']!='SUCCESS' else []
R['honest_queries']={'n':N,'not_success':fa,'median_ms':float(np.median(ms))}; print('HONEST',R['honest_queries'])
d=next(x for x in DOCS if x['org_id']=='org_4'); ing=lambda t:D.process_and_ingest(t,d['doc_id'],'admin_org_4','org_4',v,repo,filename=d['filename'])
old=copy.deepcopy(orig(org_id='org_4')); ing(d['text']+'\n\nAppendix: revised inspection interval is 90 days.'); R['after re-ingest']=call(); print('REINGEST',R['after re-ingest'])
def back(ds): ds[:]=copy.deepcopy(old)
R['A9 old version replayed']=call(mut=back); print('A9',R['A9 old version replayed'])
repo.delete_document('org_4',d['doc_id']); R['after delete']=call(); print('DELETE',R['after delete']); ing(d['text']); R['ingest after delete']=call(); print('INGEST2',R['ingest after delete'])
# requests that skip or misuse the session token
A.create_user_direct('t_oadmin','t_oadmin',secrets.token_hex(8),'x','org_5','admin','approved'); doc=next(x for x in DOCS if x['org_id']=='org_4')['doc_id']
import jwt as J
old_secret=J.encode({'sub':'t_padmin','role':'admin','exp':time.time()+999},'super_secret_jwt_key_rag_2026',algorithm='HS256')
q=dict(query_text=Q,user_id='t_ok',org_id='org_4'); ing_=dict(text='x '*50,doc_id='n',user_id='new_user',org_id='org_4'); H=HTTP
def st(m,url,u=None,h=None,**k): return H.request(m,url,headers=h or (tok(u) if u else {}),**k).status_code
W={'query without token':(401,st('POST','/api/v1/query-verify',json=q)),
'query naming another user':(403,st('POST','/api/v1/query-verify','t_other',json=q)),
'pending account':(401,st('POST','/api/v1/query-verify','t_pending',json=q)),
'token signed with the old default secret':(401,st('GET','/api/v1/admin/users',h={'Authorization':'Bearer '+old_secret})),
'old bypass word as administrator':(401,st('GET','/api/v1/admin/users',h={'Authorization':'Bearer admin_secret'})),
'administrator id without token':(401,st('GET','/api/v1/admin/pending-users?admin_id=t_padmin')),
'member calls administrator route':(403,st('GET','/api/v1/admin/users','t_ok')),
'organisation admin calls platform route':(403,st('GET','/api/v1/admin/users','t_oadmin')),
'organisation admin approves other tenant':(403,st('POST','/api/v1/admin/approve-user','t_oadmin',json=dict(admin_user_id='t_oadmin',target_user_id='t_pending',decision='approved'))),
'ingest as unknown user without token':(401,st('POST','/api/v1/ingest-text',json=ing_)),
'ingest into another tenant':(403,st('POST','/api/v1/ingest-text','t_other',json={**ing_,'user_id':'t_other'})),
'read documents without token':(401,st('GET','/api/v1/documents/org_4')),
'read documents of another tenant':(403,st('GET','/api/v1/documents/org_4','t_other')),
'read one document of another tenant':(403,st('GET',f'/api/v1/documents/org_4/{doc}','t_other')),
'delete document of another tenant':(403,st('DELETE',f'/api/v1/documents/org_4/{doc}','t_other')),
'member deletes the collection':(403,st('DELETE','/api/v1/collections/org_4','t_ok')),
'retrieval route, another tenant':(403,st('POST','/api/v1/retrieve-langchain','t_other',json=dict(query_text='x',org_id='org_4'))),
'conversations of another user':(403,st('GET','/api/v1/conversations?user_id=t_ok&org_id=org_4','t_other')),
'user list without token':(401,st('GET','/api/v1/auth/users')),
'OK own documents':(200,st('GET','/api/v1/documents/org_4','t_ok')),
'OK own conversations':(200,st('GET','/api/v1/conversations?user_id=t_ok&org_id=org_4','t_ok')),
'OK own ingestion':(200,st('POST','/api/v1/ingest-text','t_ok',json={**ing_,'user_id':'t_ok'})),
'OK query after ingestion':(200,st('POST','/api/v1/query-verify','t_ok',json=q)),
'OK platform administrator lists users':(200,st('GET','/api/v1/admin/users','t_padmin')),
'OK organisation admin lists own pending':(200,st('GET','/api/v1/admin/pending-users?admin_id=t_oadmin','t_oadmin')),
'OK sign-in page and health':(200,max(st('GET','/health'),st('GET','/login')))}
R['access']={k:{'expected':a,'got':b} for k,(a,b) in W.items()}; bad=[k for k,(a,b) in W.items() if a!=b]; print('ACCESS',len(W)-len(bad),'of',len(W),'as expected; wrong:',{k:W[k] for k in bad})
R['after access']=call(); print('AFTER',R['after access'])
json.dump(R,open(OUT+'/live_attacks.json','w'),indent=1)
