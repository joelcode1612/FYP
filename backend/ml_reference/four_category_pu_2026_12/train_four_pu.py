#!/usr/bin/env python3
"""SiteWise four category P-vs-U research models; U is NOT a known negative."""
import argparse,csv,json,math,hashlib
from collections import Counter
from pathlib import Path
import joblib,numpy as np
from sklearn.ensemble import ExtraTreesClassifier,HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline
from sklearn.model_selection import GroupShuffleSplit,LeaveOneGroupOut
from sklearn.metrics import roc_auc_score,average_precision_score,balanced_accuracy_score,f1_score
CATS=['Restaurant','Cafe / Coffee','Bakery / Dessert / Beverage','Fast Food / Takeaway'];SEED=42
CONFIGS={f'{kind}_{k}':(kind,k) for kind in ['Logistic','ExtraTrees','HistGB'] for k in [54,61]}
def read(path):
 with open(path,encoding='utf-8-sig',newline='') as f:r=csv.DictReader(f); names=r.fieldnames; rows=list(r)
 assert names[:6]==['subject_id','sample_class','business_type','latitude','longitude','state_dosm']
 assert len(rows)==1796 and len(names[6:])==61 and len({x['subject_id'] for x in rows})==1796
 pu=np.array([r['sample_class'] for r in rows]); cat=np.array([r['business_type'] for r in rows]);state=np.array([r['state_dosm'] for r in rows]);
 assert Counter(pu)=={'P':880,'U':916} and not any(cat[pu=='U']) and set(cat[pu=='P'])==set(CATS)
 x=np.array([[float(r[f]) if r[f].strip() and r[f].lower() not in ('nan','null') else np.nan for f in names[6:]] for r in rows],float)
 groups=np.array([f'{math.floor(float(r["latitude"])/.12)}_{math.floor(float(r["longitude"])/.12)}' for r in rows])
 return rows,names[6:],x,pu,cat,state,groups
def getmodel(kind):
 if kind=='Logistic':return Pipeline([('imputer',SimpleImputer(strategy='median')),('scale',StandardScaler()),('model',LogisticRegression(C=.5,class_weight='balanced',max_iter=2500,random_state=SEED))])
 if kind=='ExtraTrees':return Pipeline([('imputer',SimpleImputer(strategy='median')),('model',ExtraTreesClassifier(n_estimators=160,min_samples_leaf=5,max_depth=16,max_features=.85,class_weight='balanced',random_state=SEED,n_jobs=4))])
 return Pipeline([('imputer',SimpleImputer(strategy='median')),('model',HistGradientBoostingClassifier(max_iter=115,max_leaf_nodes=17,min_samples_leaf=20,learning_rate=.065,l2_regularization=2,random_state=SEED))])
def train(kind,x,y):
 m=getmodel(kind)
 if kind=='HistGB':m.fit(x,y,model__sample_weight=np.where(y==1,len(y)/(2*sum(y)),len(y)/(2*sum(y==0))))
 else:m.fit(x,y)
 return m
def metrics(y,s):
 yhat=(s>=.5).astype(int)
 cut=float(np.quantile(s[y==0],.8))
 auc=float(roc_auc_score(y,s));ap=float(average_precision_score(y,s))
 return {'p_test':int(sum(y)),'u_test':int(sum(y==0)),'proxy_auc':auc,'proxy_average_precision':ap,'positive_fraction':float(y.mean()),'ap_lift':float(ap/y.mean()),'proxy_f1_0p5':float(f1_score(y,yhat,zero_division=0)), 'proxy_balanced_accuracy_0p5':float(balanced_accuracy_score(y,yhat)),'p_recall_at_u_top20pct':float(np.mean(s[y==1]>=cut))}
def save_csv(path,data):
 if not data:return
 with open(path,'w',newline='',encoding='utf-8') as f:w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
def main(input,output):
 out=Path(output);out.mkdir(parents=True,exist_ok=True)
 rows,names,x,pu,cat,state,group=read(input)
 splits=list(GroupShuffleSplit(n_splits=4,test_size=.25,random_state=SEED).split(x,pu,group));loso=list(LeaveOneGroupOut().split(x,pu,state))
 results=[];oof=[];selected=[]
 for category in CATS:
  for cfg,(kind,nfeat) in CONFIGS.items():
   for fi,(alltrain,alltest) in enumerate(splits,1):
    tr=alltrain[(pu[alltrain]=='U')|((pu[alltrain]=='P')&(cat[alltrain]==category))]
    te=alltest[(pu[alltest]=='U')|((pu[alltest]=='P')&(cat[alltest]==category))]
    ytr=(pu[tr]=='P').astype(int);yt=(pu[te]=='P').astype(int)
    assert len(set(ytr))==len(set(yt))==2 and len(set(tr)&set(te))==0
    m=train(kind,x[tr,:nfeat],ytr);s=m.predict_proba(x[te,:nfeat])[:,1]
    results.append({'category':category,'config':cfg,'model':kind,'features':nfeat,'protocol':'geographic_grid','fold':fi,'train_p':sum(ytr),'train_u':sum(ytr==0),'test_state':';'.join(sorted(set(state[te]))),**metrics(yt,s)})
    for idx,v in zip(te,s):oof.append({'protocol':'geographic_grid','category':category,'config':cfg,'fold':fi,'subject_id':rows[idx]['subject_id'],'sample_class':pu[idx],'state':state[idx],'proxy_score':float(v)})
   vals=[r for r in results if r['category']==category and r['config']==cfg and r['protocol']=='geographic_grid']
   print('GRID',category,cfg,'AUC',round(float(np.mean([v['proxy_auc'] for v in vals])),4),flush=True)
  rankings=[]
  for cfg in CONFIGS:
   vals=[r for r in results if r['category']==category and r['config']==cfg and r['protocol']=='geographic_grid']
   rankings.append((float(np.mean([v['proxy_auc'] for v in vals])),float(np.mean([v['proxy_average_precision'] for v in vals])),cfg))
  top=max(rankings);cfg=top[2];kind,nfeat=CONFIGS[cfg]
  selected.append({'category':category,'config':cfg,'features':nfeat,'grid_proxy_auc':top[0],'grid_proxy_ap':top[1]})
  for fi,(alltrain,alltest) in enumerate(loso,1):
    tr=alltrain[(pu[alltrain]=='U')|((pu[alltrain]=='P')&(cat[alltrain]==category))]
    te=alltest[(pu[alltest]=='U')|((pu[alltest]=='P')&(cat[alltest]==category))]
    ytr=(pu[tr]=='P').astype(int);yt=(pu[te]=='P').astype(int)
    m=train(kind,x[tr,:nfeat],ytr);s=m.predict_proba(x[te,:nfeat])[:,1]
    results.append({'category':category,'config':cfg,'model':kind,'features':nfeat,'protocol':'leave_one_state_out','fold':fi,'train_p':sum(ytr),'train_u':sum(ytr==0),'test_state':';'.join(sorted(set(state[te]))),**metrics(yt,s)})
    for idx,v in zip(te,s):oof.append({'protocol':'leave_one_state_out','category':category,'config':cfg,'fold':fi,'subject_id':rows[idx]['subject_id'],'sample_class':pu[idx],'state':state[idx],'proxy_score':float(v)})
  print('SELECTED',category,cfg,flush=True)
 # fit final models with entire source data and predict U
 artifact={'type':'SiteWise category-specific PU research','classes':CATS,'feature_lists':{},'models':{},'selected':selected,'counts':{},'warning':'U is unlabelled, NOT a negative outcome. P-vs-U proxy scores do NOT predict commercial success. NOT APPROVED FOR PRODUCTION.'}
 us=np.flatnonzero(pu=='U');final=[]
 for sel in selected:
  category=sel['category'];kind,nfeat=CONFIGS[sel['config']]
  ix=np.flatnonzero((pu=='U')|((pu=='P')&(cat==category)))
  y=(pu[ix]=='P').astype(int);m=train(kind,x[ix,:nfeat],y)
  artifact['models'][category]=m;artifact['feature_lists'][category]=names[:nfeat]
  artifact['counts'][category]={'P':int(sum(y)),'U':int(sum(y==0))}
  scores=m.predict_proba(x[us,:nfeat])[:,1]
  for idx,p in zip(us,scores):final.append({'subject_id':rows[idx]['subject_id'],'state':state[idx],'category':category,'proxy_p_vs_u_score':float(p),'model':sel['config'],'warning':'Research source resemblance, not success probability'})
 joblib.dump(artifact,out/'SiteWise_Four_Category_PU_RESEARCH_ONLY.joblib',compress=3)
 again=joblib.load(out/'SiteWise_Four_Category_PU_RESEARCH_ONLY.joblib')
 for c in CATS:
  z=again['models'][c].predict_proba(x[:5,:len(again['feature_lists'][c])])[:,1]
  assert np.isfinite(z).all() and ((z>=0)&(z<=1)).all()
 summaries=[]
 for c in CATS:
  for cfg in CONFIGS:
   r=[z for z in results if z['category']==c and z['config']==cfg and z['protocol']=='geographic_grid']
   summaries.append({'category':c,'config':cfg,'features':CONFIGS[cfg][1], 'grid_mean_proxy_auc':float(np.mean([v['proxy_auc'] for v in r])), 'grid_std_proxy_auc':float(np.std([v['proxy_auc'] for v in r],ddof=1)), 'grid_mean_proxy_ap':float(np.mean([v['proxy_average_precision'] for v in r])), 'grid_mean_proxy_f1_0p5':float(np.mean([v['proxy_f1_0p5'] for v in r])),'grid_mean_p_recall_at_u_top20pct':float(np.mean([v['p_recall_at_u_top20pct'] for v in r]))})
 save_csv(out/'Grid_Model_Comparison.csv',summaries);save_csv(out/'Fold_Metrics.csv',results);save_csv(out/'Selected_Models.csv',selected)
 save_csv(out/'Heldout_Predictions.csv',oof);save_csv(out/'U_916_Category_PU_Research_Scores.csv',final)
 (out/'DATA_CARD.json').write_text(json.dumps({'positive_count':int(sum(pu=='P')),'unlabelled_count':int(sum(pu=='U')),'category_counts':{k:int(v) for k,v in Counter(cat[pu=='P']).items()},'states_P':{k:int(v) for k,v in Counter(state[pu=='P']).items()},'states_U':{k:int(v) for k,v in Counter(state[pu=='U']).items()},'feature_columns':names,'sha256':hashlib.sha256(Path(input).read_bytes()).hexdigest(),'seed':SEED,'grid':'floor(lat/.12),floor(lon/.12)'},indent=2))
 print('FINISHED',json.dumps({'selected':selected,'transfer':[{ 'category':c,'loso_mean_auc':float(np.mean([v['proxy_auc'] for v in results if v['category']==c and v['protocol']=='leave_one_state_out']))} for c in CATS]},indent=2),flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--out',required=True);a=p.parse_args();main(a.input,a.out)
