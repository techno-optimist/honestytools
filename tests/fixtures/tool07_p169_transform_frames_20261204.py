"""P169 landing data (2026-12-04, Abe): rebuild the P169 pilot's post hoc split-half table with the extra fields a
P169 card needs (fit-item ids, baseline-item ids, bank anisotropy, held-out uncharted COUNT), plus the in-sample
table for the same frames. Same file, seeds, split, model, frames and alpha as tool07_p169_*.py; nothing tuned.
Run: nice -n 19 python3 -B p169_card_data.py"""
import json, random, time, numpy as np, torch, hashlib
from transformers import AutoTokenizer, AutoModel
torch.set_num_threads(3); random.seed(0); np.random.seed(0)
N_ATLAS, N_HOLD, MAXTOK = 1200, 400, 512
raw=open('fof_test.jsonl','rb').read(); sha=hashlib.sha256(raw).hexdigest()
rows=[json.loads(l) for l in raw.decode().splitlines()]
ok=[x for x in rows if all(isinstance(x[k],str) for k in ('anchor','positive','negative'))]
random.shuffle(ok); atlas=ok[:N_ATLAS]; hold=ok[N_ATLAS:N_ATLAS+N_HOLD]
sets={'atlas':[x['anchor'].strip() for x in atlas],'neg':[x['negative'].strip() for x in atlas],
      'pos':[x['positive'].strip() for x in atlas],'hold':[x['anchor'].strip() for x in hold]}
name='sentence-transformers/all-MiniLM-L6-v2'
tok=AutoTokenizer.from_pretrained(name); m=AutoModel.from_pretrained(name).eval()
def enc(texts):
    out=[]
    for i in range(0,len(texts),16):
        b=tok(texts[i:i+16],padding=True,truncation=True,max_length=MAXTOK,return_tensors='pt')
        with torch.no_grad(): h=m(**b).last_hidden_state
        msk=b['attention_mask'].unsqueeze(-1).float(); out.append(((h*msk).sum(1)/msk.sum(1)).numpy())
    X=np.concatenate(out); return X/np.linalg.norm(X,axis=1,keepdims=True)
t0=time.time(); E={k:enc(v) for k,v in sets.items()}
nz=lambda X: X/np.linalg.norm(X,axis=1,keepdims=True)
def make_T(fit):
    mu=E['atlas'][fit].mean(0); C=np.cov((E['atlas'][fit]-mu).T); w,V=np.linalg.eigh(C); w,V=w[::-1],V[:,::-1]
    U=V[:,:8]; P=np.eye(len(mu))-0.5*U@U.T
    Wz=V@np.diag(1/np.sqrt(w.clip(0)+1e-3*w.mean()))@V.T
    return {'EMB':lambda X:X,'CENT':lambda X:nz(X-mu),'CMS':lambda X:nz((X-mu)@P),'WHITE':lambda X:nz((X-mu)@Wz)}
rng=np.random.default_rng(1); perm=rng.permutation(N_ATLAS); fi,bi=sorted(perm[:600].tolist()),sorted(perm[600:].tolist())
res={'fof_sha256':sha,'n_ok':len(ok),'alpha':0.05,'n_hold':N_HOLD,'fit_ids':fi,'baseline_ids':bi,'crossfit':{},'insample':{}}
for tag,fit,base in (('crossfit',fi,bi),('insample',list(range(N_ATLAS)),list(range(N_ATLAS)))):
    T=make_T(fit)
    for fn,f in T.items():
        B=f(E['atlas'][base]); S=B@B.T; n=len(base); off=~np.eye(n,dtype=bool); aniso=float(S[off].mean())
        np.fill_diagonal(S,-9); thr=float(np.quantile(S.max(1),0.05))
        H=f(E['hold'])@B.T; unch=int((H.max(1)<thr).sum())
        Pp=f(E['pos'][base])@B.T
        res[tag][fn]={'threshold_cos':thr,'bank_anisotropy':aniso,'n_bank':n,'hold_uncharted_count':unch,'n_hold':N_HOLD,
                      'pos_own_retrieval':float((Pp.argmax(1)==np.arange(n)).mean())}
        print(tag,fn,json.dumps(res[tag][fn]),flush=True)
res['secs']=round(time.time()-t0,1)
json.dump(res,open('p169_card_data.json','w'),indent=1)
