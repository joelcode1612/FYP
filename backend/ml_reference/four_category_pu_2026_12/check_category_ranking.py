#!/usr/bin/env python3
"""Evaluate cross-category ranking of four PU models on heldout P only.
Uses model-selection-chosen configs from P-vs-U grid. Each model only trains on
its own positives and U. The category ranking is an exploratory diagnostic, NOT
validated commercial suitability.
"""
import csv,sys,math,json
from pathlib import Path
import numpy as np
from sklearn.metrics import f1_score,accuracy_score,top_k_accuracy_score,classification_report
from sklearn.model_selection import GroupShuffleSplit,LeaveOneGroupOut
from train_four_pu import read,train,CATS,CONFIGS,save_csv,SEED

def main(root):
 root=Path(root)
 rows,names,x,pu,cat,st,groups=read(root/'SiteWise_FNB_Category_61_1796.csv')
 selections={r['category']:r['config'] for r in csv.DictReader(open(root/'Selected_Models.csv'))}
 splitsets={'geographic_grid':list(GroupShuffleSplit(n_splits=4,test_size=.25,random_state=SEED).split(x,pu,groups)),
            'leave_one_state_out':list(LeaveOneGroupOut().split(x,pu,st))}
 d=[];metrics=[];per=[]
 for protocol,splits in splitsets.items():
  for fold,(tr,te) in enumerate(splits,1):
    te_p=te[pu[te]=='P'];tr_u=tr[pu[tr]=='U'];probs=np.zeros((len(te_p),4));percentiles=np.zeros_like(probs)
    for ic,c in enumerate(CATS):
      cfg=selections[c];kind,k=CONFIGS[cfg]
      tr_sel=tr[(pu[tr]=='U')|((pu[tr]=='P')&(cat[tr]==c))];y=(pu[tr_sel]=='P').astype(int)
      model=train(kind,x[tr_sel,:k],y)
      probs[:,ic]=model.predict_proba(x[te_p,:k])[:,1]
      source_u=np.sort(model.predict_proba(x[tr_u,:k])[:,1])
      percentiles[:,ic]=np.searchsorted(source_u,probs[:,ic],side='right')/len(source_u)
    true=cat[te_p]
    for scoretype,scores in [('raw_proxy_score',probs),('training_U_percentile',percentiles)]:
      pred=np.array(CATS)[np.argmax(scores,axis=1)]
      top2=np.argsort(-scores,axis=1)[:,:2]
      acc2=np.mean([CATS.index(t) in inds for t,inds in zip(true,top2)])
      met={'protocol':protocol,'fold':fold,'score_method':scoretype,
          'test_P_all_categories':len(te_p),'macro_f1':float(f1_score(true,pred,average='macro',labels=CATS,zero_division=0)),
          'top1_accuracy':float(accuracy_score(true,pred)),'top2_hit_rate':float(acc2)}
      metrics.append(met)
      report=classification_report(true,pred,labels=CATS,zero_division=0,output_dict=True)
      for c in CATS:
       per.append({'protocol':protocol,'fold':fold,'score_method':scoretype,'category':c,'precision':report[c]['precision'],
        'recall':report[c]['recall'],'f1':report[c]['f1-score'],'support':report[c]['support']})
      for j,i in enumerate(te_p):
       d.append({'protocol':protocol,'fold':fold,'score_method':scoretype,'subject_id':rows[i]['subject_id'],'true_category':cat[i],
        'rank1':pred[j],'rank2':CATS[top2[j,1]],'correct_top1':int(pred[j]==cat[i]),
        'correct_top2':int(CATS.index(cat[i]) in top2[j]),
        **{f'score_{n.replace(" / ","_").replace(" ","_")[:16]}':float(scores[j,cc]) for cc,n in enumerate(CATS)}})
      print(protocol,fold,scoretype,'macro_f1',round(met['macro_f1'],4),'top2',round(float(acc2),4),flush=True)
 save_csv(root/'Category_Ranking_Diagnostic_Folds.csv',metrics)
 save_csv(root/'Category_Ranking_Diagnostic_PerClass.csv',per)
 save_csv(root/'Category_Ranking_Heldout_P.csv',d)
 print('SUMMARY',json.dumps([{'protocol':v,'method':m,'mean_macro_f1':float(np.mean([z['macro_f1'] for z in metrics if z['protocol']==v and z['score_method']==m])),
     'mean_top2_hit':float(np.mean([z['top2_hit_rate'] for z in metrics if z['protocol']==v and z['score_method']==m]))} for v in splitsets for m in ('raw_proxy_score','training_U_percentile')],indent=2),flush=True)
if __name__=='__main__':main(sys.argv[1])
