#!/usr/bin/env python3
"""Inference for SiteWise four category P-vs-U research models.
A P-vs-U score is NOT a commercial success probability or validated suitability.
"""
import argparse,csv,json
from pathlib import Path
import joblib,numpy as np

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--model',required=True)
    p.add_argument('--csv',required=True)
    p.add_argument('--subject-id',required=True)
    p.add_argument('--acknowledge-research-only',action='store_true')
    args=p.parse_args()
    if not args.acknowledge_research_only:
        p.error('Research-only P-vs-U scores; pass --acknowledge-research-only after reviewing model limitations')
    artifact=joblib.load(args.model) # Load only locally trusted artifacts
    with open(args.csv,encoding='utf-8-sig',newline='') as f:
        rows=[r for r in csv.DictReader(f) if r['subject_id']==args.subject_id]
    if len(rows)!=1:raise ValueError('subject_id must match exactly one row in supplied source CSV')
    row=rows[0];preds={}
    for category in artifact['classes']:
        cols=artifact['feature_lists'][category]
        v=np.array([[float(row[c]) if row[c].strip() and row[c].strip().lower() not in ('null','nan') else np.nan for c in cols]],dtype=float)
        prob=float(artifact['models'][category].predict_proba(v)[0,1])
        preds[category]={'p_vs_u_proxy_score':prob,'features':len(cols)}
    print(json.dumps({'subject_id':args.subject_id,'predictions':preds,
         'warning':'Research-only category P-vs-U discrimination; scores from separate models are not calibrated against each other or to business success. Do not use for live recommendations.'},indent=2))
if __name__=='__main__':main()
