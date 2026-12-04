"""tool-09 P170 landing rerun (2026-12-04 ~16:40 MST, after Kevin's OK at 4:23 PM MST). Same fixture, vocabulary,
features and KMeans as the P170 pilot (whose fixture/functions are reused verbatim), changed only where P170 says so:
 (a) three samples per size, DISJOINT where 3 x size fits in the corpus (500..10,000), independent draws otherwise (30,000;
     overlap reported); a same-sample re-seed floor (KMeans random_state 0,1,2 on draw 0) at EVERY size;
 (b) size curve at 5 sizes plus the full corpus, known-structure match (V-measure vs majority universal tag) and its
     label-shuffle null p95 (R=200) at each size and draw;
 (c) beats-null, setting stability (best of 4 settings per draw) and membership agreement reported separately;
 (d) per-word coverage: a word seen fewer than MIN_COUNT=5 times in a sample is left unassigned (not clustered, not scored).
Agreement = V-measure between two clusterings over the words assigned in both. No tuning; one run."""
import os, json, time, numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import v_measure_score
H=os.path.dirname(os.path.abspath(__file__)); t0=time.time()
src=open(os.path.join(H,'tool09_p170_corpus_size_curve_pilot_20261204.py')).read()
g={'__file__':os.path.join(H,'x.py')}; exec(src.split('SETTINGS=')[0],g)
sents,ids_all,gold,counts,ppmi_svd=g['sents'],g['ids_all'],np.array(g['gold']),g['counts'],g['ppmi_svd']
MIN_COUNT=5; SETTINGS=[('positional',1),('positional',5),('bag',1),('bag',5)]; READ=('positional',1)
T=len(sents); SIZES=[500,1000,3000,10000,30000]
perm=np.random.default_rng(170).permutation(T)
def cluster(ids,ctx,w,mask,seed=0):
    X=ppmi_svd(counts(ids,w,ctx=='positional'))
    lab=np.full(1000,-1); lab[mask]=KMeans(12,n_init=4,random_state=seed).fit_predict(X[mask]); return lab
def agree(a,b):
    m=(a>=0)&(b>=0); return float(v_measure_score(a[m],b[m])), int(m.sum())
rng=np.random.default_rng(1700); out=dict(min_count=MIN_COUNT,reading_setting=f'{READ[0]}_w{READ[1]}',sentences_total=T,sizes=[])
for N in SIZES+[T]:
    if N==T: draws=[np.arange(T)]; design='full corpus (one sample)'
    elif 3*N<=T: draws=[perm[i*N:(i+1)*N] for i in range(3)]; design='disjoint'
    else: draws=[np.random.default_rng(1000*d+N).choice(T,N,replace=False) for d in range(3)]; design='independent (overlapping)'
    S=dict(sentences=N,fraction=N/T,design=design,draws=[])
    if len(draws)==3:
        sets=[set(d.tolist()) for d in draws]; S['mean_pair_overlap']=float(np.mean([len(sets[a]&sets[b])/N for a,b in ((0,1),(0,2),(1,2))]))
    labs=[]
    for di,idx in enumerate(draws):
        ids=[ids_all[i] for i in idx]; wc=np.zeros(1000)
        for s in ids:
            for x in s:
                if x>=0: wc[x]+=1
        mask=wc>=MIN_COUNT; D=dict(draw=di,tokens=int(sum(len(s) for s in ids)),assigned=int(mask.sum()),unassigned=int((~mask).sum()),settings={})
        for ctx,w in SETTINGS:
            lab=cluster(ids,ctx,w,mask); vm=float(v_measure_score(gold[mask],lab[mask]))
            nul=[v_measure_score(rng.permutation(gold[mask]),lab[mask]) for _ in range(200)]
            D['settings'][f'{ctx}_w{w}']=dict(v_measure=vm,null_p95=float(np.percentile(nul,95)))
            if (ctx,w)==READ: labs.append(lab)
        D['best_setting']=max(D['settings'],key=lambda k:D['settings'][k]['v_measure'])
        if di==0:
            L=[labs[0]]+[cluster(ids,*READ,mask,seed=s) for s in (1,2)]
            fp=[agree(L[a],L[b])[0] for a,b in ((0,1),(0,2),(1,2))]; S['reseed_floor_pairs']=fp; S['reseed_floor']=float(np.mean(fp))
        S['draws'].append(D); print(N,di,D['best_setting'],round(D['settings'][out['reading_setting']]['v_measure'],3),flush=True)
    if len(labs)==3:
        ap=[agree(labs[a],labs[b]) for a,b in ((0,1),(0,2),(1,2))]
        S['agreement_pairs']=[x for x,_ in ap]; S['agreement_pairs_words']=[n for _,n in ap]; S['between_sample_agreement']=float(np.mean([x for x,_ in ap]))
    out['sizes'].append(S); print(N,{k:v for k,v in S.items() if k!='draws'},flush=True)
out['seconds']=time.time()-t0
json.dump(out,open(os.path.join(H,'tool09_p170_landing_rerun_20261204.json'),'w'),indent=1)
