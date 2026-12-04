"""tool-09 P170 pilot (2026-12-04 16:1x MST; design and predictions declared here before the one run; no tuning after).
Question: how much corpus does a co-occurrence (PPMI) word-class reading need before (i) it separates from a
label-shuffle null against known structure, (ii) the same reading reproduces on a different sample of the same size,
and (iii) the setting it prefers stops changing? Prompted by Poelman et al. (arXiv:2611.37256), who report that their
annotation-free word-order metric gives reliable estimates from as few as a thousand sentences.
Fixture: same as P144: NLTK Brown corpus (brown.zip sha256 9b275f9b...), universal tags via en-brown.map, lowercased;
evaluation vocabulary FIXED = top 1,000 alphabetic word types of the FULL corpus; gold = majority universal tag.
Sizes (sentences, drawn without replacement): 500, 1,000, 3,000, 10,000, 30,000 (3 draws each, seeds 0,1,2) and the
full 57,340 (one draw). Settings (4): context {positional L/R, bag} x window {1,5}; k=12; PPMI over the 1,000 vocab
words as contexts (2,000 for positional), SVD rank 50, unit rows (zero rows stay zero), KMeans(n_init=4, random_state=0).
Per cell: V-measure vs gold; label-shuffle null p95 (R=200); top-word NPMI (sentence co-occurrence within the sample,
10 most frequent members per cluster, as P144); coverage = share of the 1,000 words seen >= 5 times in the sample.
Between-draw agreement: V-measure between the clusterings of draws (0,1), (0,2), (1,2) at the same size and setting.
Predictions:
 Q1 At 1,000 sentences the best setting's V-measure exceeds its label-shuffle p95 in all 3 draws.
 Q2 At 1,000 sentences the best V-measure (mean of 3 draws) is below half the full-corpus best.
 Q3 The full-corpus best setting is best in all 3 draws at 10,000 and 30,000, but not in all 3 draws at 500 or 1,000.
 Q4 Between-draw agreement (positional w=1) is below 0.5 at 1,000 sentences and above 0.7 at 30,000.
 Q5 Spearman(top-word NPMI, V-measure) across the 12 cells (4 settings x 3 draws) is negative at 3,000, 10,000, 30,000.
 Q6 SD of V-measure across the 3 draws (positional w=1) is above 0.03 at 1,000 sentences.
"""
import re, os, json, time, collections, numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import svds
from scipy.stats import spearmanr
from sklearn.cluster import KMeans
from sklearn.metrics import v_measure_score
t0=time.time(); H=os.path.dirname(os.path.abspath(__file__))
mp={}
for l in open(os.path.join(H,'universal_tagset/en-brown.map')):
    p=l.split()
    if len(p)==2: mp[p[0].upper()]=p[1]
def utag(t):
    t=t.upper()
    if t in mp: return mp[t]
    for cut in (t.split('-')[0] if not t.startswith('-') else t, t.split('+')[0], t.rstrip('*').split('-')[0]):
        if cut in mp: return mp[cut]
    return 'X'
sents=[]
for fn in sorted(os.listdir(os.path.join(H,'brown'))):
    if not re.fullmatch(r'c[a-r]\d\d',fn): continue
    for line in open(os.path.join(H,'brown',fn)):
        toks=[w.rsplit('/',1) for w in line.split() if '/' in w]
        if toks: sents.append([(w.lower(),utag(t)) for w,t in toks])
freq=collections.Counter(w for s in sents for w,_ in s)
V=[w for w,_ in freq.most_common() if re.search('[a-z]',w)][:1000]; vi={w:i for i,w in enumerate(V)}
tagc=collections.defaultdict(collections.Counter)
for s in sents:
    for w,t in s:
        if w in vi: tagc[w][t]+=1
gold=[tagc[w].most_common(1)[0][0] for w in V]
ids_all=[[vi.get(w,-1) for w,_ in s] for s in sents]
def counts(ids,w,pos):
    r,c=[],[]
    for s in ids:
        n=len(s)
        for i,x in enumerate(s):
            if x<0: continue
            for d in range(1,w+1):
                for j,side in ((i-d,0),(i+d,1)):
                    if 0<=j<n and s[j]>=0:
                        r.append(x); c.append(s[j]+(1000*side if pos else 0))
    return coo_matrix((np.ones(len(r)),(r,c)),shape=(1000,2000 if pos else 1000)).toarray()
def ppmi_svd(M):
    tot=M.sum(); pr=M.sum(1,keepdims=True)/tot; pc=M.sum(0,keepdims=True)/tot
    with np.errstate(divide='ignore',invalid='ignore'):
        P=np.log((M/tot)/(pr*pc))
    P[~np.isfinite(P)]=0; P=np.maximum(P,0)
    U,s,_=svds(P,k=50); X=U*s; X/=np.linalg.norm(X,axis=1,keepdims=True)+1e-12
    return X
def npmi_table(ids):
    S=len(ids); df=np.zeros(1000); co=collections.Counter()
    for s in ids:
        u=sorted(set(i for i in s if i>=0)); df[u]+=1
        for a in range(len(u)):
            for b in range(a+1,len(u)): co[(u[a],u[b])]+=1
    def f(a,b):
        a,b=min(a,b),max(a,b); c=co.get((a,b),0)
        if c==0: return -1.0
        pab=c/S; return float(np.log(pab/((df[a]/S)*(df[b]/S)))/-np.log(pab))
    return f
SETTINGS=[('positional',1),('positional',5),('bag',1),('bag',5)]
SIZES=[500,1000,3000,10000,30000,len(sents)]
rng=np.random.default_rng(170); rows=[]; labs={}
for N in SIZES:
    for d in ([0,1,2] if N<len(sents) else [0]):
        idx=np.random.default_rng(1000*d+N).choice(len(sents),N,replace=False) if N<len(sents) else np.arange(N)
        ids=[ids_all[i] for i in idx]
        wc=np.zeros(1000)
        for s in ids:
            for x in s:
                if x>=0: wc[x]+=1
        cov=float((wc>=5).mean()); npmi=npmi_table(ids)
        for ctx,w in SETTINGS:
            X=ppmi_svd(counts(ids,w,ctx=='positional'))
            lab=KMeans(12,n_init=4,random_state=0).fit_predict(X); labs[(N,d,ctx,w)]=lab
            vm=v_measure_score(gold,lab); nul=[v_measure_score(rng.permutation(gold),lab) for _ in range(200)]
            cs=[]
            for c in range(12):
                mem=sorted(np.where(lab==c)[0])[:10]
                if len(mem)>=2: cs.append(np.mean([npmi(a,b) for ai,a in enumerate(mem) for b in mem[ai+1:]]))
            rows.append(dict(N=N,draw=d,context=ctx,window=w,coverage5=cov,tokens=int(sum(len(s) for s in ids)),v_measure=float(vm),
                null_p95=float(np.percentile(nul,95)),topword_npmi=float(np.mean(cs))))
            print(rows[-1],flush=True)
full=[r for r in rows if r['N']==len(sents)]; fb=max(full,key=lambda r:r['v_measure']); fbest=(fb['context'],fb['window'])
summ={}
for N in SIZES[:-1]:
    R=[r for r in rows if r['N']==N]; s={}
    bests=[]
    for d in (0,1,2):
        rd=[r for r in R if r['draw']==d]; b=max(rd,key=lambda r:r['v_measure']); bests.append(b)
    s['best_per_draw']=[(b['context'],b['window'],round(b['v_measure'],3),round(b['null_p95'],3)) for b in bests]
    s['best_beats_null_all']=all(b['v_measure']>b['null_p95'] for b in bests)
    s['best_v_mean']=float(np.mean([b['v_measure'] for b in bests]))
    s['full_best_is_best_all']=all((b['context'],b['window'])==fbest for b in bests)
    s['tokens_mean']=float(np.mean([r['tokens'] for r in R if r['context']=='bag' and r['window']==1]))
    s['coverage5_mean']=float(np.mean([r['coverage5'] for r in R if r['context']=='bag' and r['window']==1]))
    for ctx,w in SETTINGS:
        v=[r['v_measure'] for r in R if r['context']==ctx and r['window']==w]
        ag=[v_measure_score(labs[(N,a,ctx,w)],labs[(N,b,ctx,w)]) for a,b in ((0,1),(0,2),(1,2))]
        s[f'{ctx}_w{w}']=dict(v_mean=float(np.mean(v)),v_sd=float(np.std(v,ddof=1)),between_draw_agreement=float(np.mean(ag)),agreement_pairs=[float(x) for x in ag])
    rho=spearmanr([r['topword_npmi'] for r in R],[r['v_measure'] for r in R]); s['spearman_npmi_v']=[float(rho.statistic),float(rho.pvalue)]
    summ[N]=s
pw1=lambda N:summ[N]['positional_w1']
ver=dict(Q1=summ[1000]['best_beats_null_all'], Q2=summ[1000]['best_v_mean']<0.5*fb['v_measure'],
 Q3=summ[10000]['full_best_is_best_all'] and summ[30000]['full_best_is_best_all'] and not (summ[500]['full_best_is_best_all'] and summ[1000]['full_best_is_best_all']),
 Q4=pw1(1000)['between_draw_agreement']<0.5 and pw1(30000)['between_draw_agreement']>0.7,
 Q5=all(summ[N]['spearman_npmi_v'][0]<0 for N in (3000,10000,30000)), Q6=pw1(1000)['v_sd']>0.03)
res=dict(fixture=dict(sentences=len(sents),vocab=1000,gold_counts=collections.Counter(gold)),full_best=fb,full_rows=full,summary=summ,verdicts=ver,rows=rows,seconds=time.time()-t0)
json.dump(res,open(os.path.join(H,'tool09_p170_corpus_size_curve_pilot_20261204.json'),'w'),indent=1,default=str)
print(json.dumps({k:v for k,v in res.items() if k!='rows'},indent=1,default=str))
