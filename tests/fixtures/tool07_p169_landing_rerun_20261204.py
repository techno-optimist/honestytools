"""P169 landing rerun (2026-12-04, Abe). Rebuilds the P91 FOF-Bench frames with the fields a P169 card needs, and
cross-fits the one P91 frame that was centred on its own baseline items (SmolLM2-135M L20 mean centred).
Same file (sha256 b8942a40...), seed-0 split (1,200 atlas / 400 held-out anchors), encoders, MAXTOK 512 and alpha 0.05
as tool07_p91_fact_vs_surface_pilot_20261126.py. Raw frames: no transform, baseline = all 1,200 atlas anchors
(unchanged from P91). Centred frame, P169 protocol: mean fitted on 600 atlas anchors (np.random.default_rng(1)
permutation, first 600), baseline and queries on the other 600. The old in-sample centred row is also recomputed
so the change is visible. Nothing tuned.  nice -n 19 python3 -B p169_p91_landing.py"""
import json, random, time, numpy as np, torch, hashlib
from transformers import AutoTokenizer, AutoModel
torch.set_num_threads(7); random.seed(0); np.random.seed(0)
N_ATLAS, N_HOLD, MAXTOK = 1200, 400, 512
raw=open('fof_test.jsonl','rb').read(); sha=hashlib.sha256(raw).hexdigest()
rows=[json.loads(l) for l in raw.decode().splitlines()]
ok=[x for x in rows if all(isinstance(x[k],str) for k in ('anchor','positive','negative'))]
random.shuffle(ok); atlas=ok[:N_ATLAS]; hold=ok[N_ATLAS:N_ATLAS+N_HOLD]
def trunc(p,a): return ' '.join(p.split()[:len(a.split())])
sets={'atlas':[x['anchor'].strip() for x in atlas],'neg':[x['negative'].strip() for x in atlas],
      'pos':[x['positive'].strip() for x in atlas],'pos_trunc':[trunc(x['positive'],x['anchor']) for x in atlas],
      'hold':[x['anchor'].strip() for x in hold]}
def enc_factory(name, layer=None):
    tok=AutoTokenizer.from_pretrained(name); m=AutoModel.from_pretrained(name, output_hidden_states=layer is not None, dtype=torch.float32).eval()  # float32 explicit: transformers 5 would load SmolLM2's bf16 checkpoint as bf16
    if tok.pad_token is None: tok.pad_token=tok.eos_token
    def enc(texts):
        out=[]
        for i in range(0,len(texts),16):
            b=tok(texts[i:i+16],padding=True,truncation=True,max_length=MAXTOK,return_tensors='pt')
            with torch.no_grad(): o=m(**b)
            h=o.hidden_states[layer] if layer is not None else o.last_hidden_state
            msk=b['attention_mask'].unsqueeze(-1).float(); out.append(((h*msk).sum(1)/msk.sum(1)).numpy())
        return np.concatenate(out)
    return enc
nrm=lambda X: X/np.linalg.norm(X,axis=1,keepdims=True)
rng=np.random.default_rng(1); perm=rng.permutation(N_ATLAS); fi,bi=sorted(perm[:600].tolist()),sorted(perm[600:].tolist())
def frame(E, mu, fit_ids, base_ids):
    Z={k:nrm(v-mu) for k,v in E.items()}; idx=np.array(base_ids); A=Z['atlas'][idx]; n=len(idx)
    S=A@A.T; off=~np.eye(n,dtype=bool); aniso=float(S[off].mean()); np.fill_diagonal(S,-9); thr=float(np.quantile(S.max(1),0.05))
    r={'threshold_cos':thr,'bank_anisotropy':aniso,'n_bank':n,'fit_ids':fit_ids,'baseline_ids':base_ids}
    for q in ('neg','pos','pos_trunc'):
        Sq=Z[q][idx]@A.T; r[q]={'n':n,'uncharted_count':int((Sq.max(1)<thr).sum()),'uncharted':float((Sq.max(1)<thr).mean()),
            'own_item_retrieval':float((Sq.argmax(1)==np.arange(n)).mean()),'median_top1':float(np.median(Sq.max(1)))}
    Sh=Z['hold']@A.T; r['hold']={'n':N_HOLD,'uncharted_count':int((Sh.max(1)<thr).sum()),'uncharted':float((Sh.max(1)<thr).mean()),'median_top1':float(np.median(Sh.max(1)))}
    return r
res={'fof_sha256':sha,'alpha':0.05,'frames':{}}
t0=time.time()
for fname,(mid,layer) in {'MiniLM-L6 mean':('sentence-transformers/all-MiniLM-L6-v2',None),'SmolLM2-135M L20 mean':('HuggingFaceTB/SmolLM2-135M',20)}.items():
    enc=enc_factory(mid,layer); E={k:enc(v) for k,v in sets.items()}; print(fname,'encoded',round(time.time()-t0),flush=True)
    allids=list(range(N_ATLAS))
    res['frames'][fname+' raw']=frame(E,0,[],allids); print(fname,'raw',json.dumps({k:v for k,v in res['frames'][fname+' raw'].items() if 'ids' not in k}),flush=True)
    if layer is not None:
        res['frames'][fname+' centred (in-sample, P91)']=frame(E,E['atlas'].mean(0),allids,allids)
        res['frames'][fname+' centred (cross-fit)']=frame(E,E['atlas'][fi].mean(0),fi,bi)
        for k in list(res['frames'])[-2:]: print(k,json.dumps({a:b for a,b in res['frames'][k].items() if 'ids' not in a}),flush=True)
res['secs']=round(time.time()-t0,1)
json.dump(res,open('p169_p91_landing.json','w'),indent=1)
