"""tool-09 P170 landing: per-word coverage (counts of each of the 1,000 vocabulary words in every sample of the landing
rerun; same draws as tool09_p170_landing_rerun_20261204.py). Counts only; no clustering."""
import os, json, numpy as np
H=os.path.dirname(os.path.abspath(__file__))
src=open(os.path.join(H,'tool09_p170_corpus_size_curve_pilot_20261204.py')).read()
g={'__file__':os.path.join(H,'x.py')}; exec(src.split('SETTINGS=')[0],g)
sents,ids_all,V,gold=g['sents'],g['ids_all'],g['V'],g['gold']; T=len(sents)
perm=np.random.default_rng(170).permutation(T); out=dict(vocab=V,gold=gold,sizes={})
for N in (500,1000,3000,10000,30000,T):
    if N==T: draws=[np.arange(T)]
    elif 3*N<=T: draws=[perm[i*N:(i+1)*N] for i in range(3)]
    else: draws=[np.random.default_rng(1000*d+N).choice(T,N,replace=False) for d in range(3)]
    cs=[]
    for idx in draws:
        wc=np.zeros(1000,int)
        for i in idx:
            for x in ids_all[i]:
                if x>=0: wc[x]+=1
        cs.append(wc.tolist())
    out['sizes'][str(N)]=cs
json.dump(out,open(os.path.join(H,'tool09_p170_landing_coverage_20261204.json'),'w'))
print({k:[sum(1 for c in s if c>=5) for s in v] for k,v in out['sizes'].items()})
