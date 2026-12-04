from pathlib import Path
import csv,zipfile,hashlib,json,statistics,sys,importlib.metadata
import joblib
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
R=Path(__file__).parent
read=lambda name:list(csv.DictReader(open(R/name,encoding='utf-8-sig',newline='')))
selected=read('Selected_Models.csv');folds=read('Fold_Metrics.csv');rank=read('Category_Ranking_Diagnostic_Folds.csv')
artifact=joblib.load(R/'SiteWise_Four_Category_PU_RESEARCH_ONLY.joblib')
models_dir=R/'models';models_dir.mkdir(exist_ok=True)
slugs={'Restaurant':'Restaurant','Cafe / Coffee':'Cafe_Coffee','Bakery / Dessert / Beverage':'Bakery_Dessert_Beverage','Fast Food / Takeaway':'Fast_Food_Takeaway'}
for c in artifact['classes']:
 short={k:v for k,v in artifact.items() if k not in ('models','feature_lists')}
 short.update({'category':c,'model':artifact['models'][c],'feature_names':artifact['feature_lists'][c]})
 joblib.dump(short,models_dir/f'SiteWise_{slugs[c]}_PU_RESEARCH_ONLY.joblib',compress=3)
auc_grid=[];auc_loso=[]
for s in selected:
 c=s['category'];cfg=s['config'];rr=[r for r in folds if r['category']==c and r['config']==cfg]
 auc_grid.append(statistics.mean(float(t['proxy_auc']) for t in rr if t['protocol']=='geographic_grid'))
 auc_loso.append(statistics.mean(float(t['proxy_auc']) for t in rr if t['protocol']=='leave_one_state_out'))
fig,ax=plt.subplots(figsize=(10.8,5.7));loc=np.arange(4);w=.36
ax.bar(loc-w/2,auc_grid,width=w,label='Geographic-grid P-vs-U ROC-AUC')
ax.bar(loc+w/2,auc_loso,width=w,label='Leave-one-state-out P-vs-U ROC-AUC')
ax.axhline(.5,linestyle='--',alpha=.65,label='Chance (0.5)')
ax.set_ylim(0,1.0);ax.set_ylabel('P-versus-U proxy ROC-AUC');ax.set_xticks(loc,['Restaurant','Café / Coffee','Bakery / Dessert','Fast Food / Takeaway'])
ax.set_title('SiteWise: four separate P-versus-U models (research only)')
for idx,v in enumerate(auc_grid):ax.text(idx-w/2,v+.018,f'{v:.3f}',ha='center',fontsize=9)
for idx,v in enumerate(auc_loso):ax.text(idx+w/2,v+.018,f'{v:.3f}',ha='center',fontsize=9)
ax.legend(loc='lower right',fontsize=8);ax.grid(axis='y',alpha=.17)
fig.text(.03,.01,'ROC-AUC distinguishes labelled P from U; U outcomes are unknown. This is NOT business-success prediction.',fontsize=8)
fig.tight_layout(rect=[0,.04,1,1]);fig.savefig(R/'Four_Category_PU_Proxy_ROC_AUC.png',dpi=180);plt.close(fig)
# Summary Markdown report.
md=['# SiteWise — Four category-specific P-vs-U research experiment','',
'**Status:** Research only. No model in this package is suitable for live business-success or suitability claims.','',
'## Method', '',
'- Dataset: **1,796 observations** from the SiteWise 61-feature aligned CSV: **880 labelled established F&B outlets (P)** and **916 unlabelled commercial properties (U)**.',
'- Four *independent* binary discriminators: each uses only that category’s P records and the same 916 U properties. Other P categories are not treated as negative outcome examples.',
'- Compared **Logistic Regression, Extra Trees, and Histogram Gradient Boosting**, with **54 and 61 features** (24 experiments = four categories × three algorithms × two feature sets).',
'- Splits: 4 repeated grouped holdouts based on ~0.12-degree cells; additional four leave-one-state-out holdouts for selected models.',
'- Models selected using mean grouped-fold **P-vs-U proxy ROC-AUC**, with average precision as tiebreak.',
'- Training is a **biased P-vs-U classifier**, not a class-prior-corrected or calibrated PU learning estimator. U is treated as 0 solely for optimization and proxy metrics, NOT as a known negative ground truth.',
'', '## Selected model metrics', '',
'| Category | P | U | Selected model | Features | Grid ROC-AUC | Grid AP | State-holdout ROC-AUC |','|---|---:|---:|---|---:|---:|---:|---:|']
for s,g,l in zip(selected,auc_grid,auc_loso):
 c=s['category'];cfg=s['config'];p=artifact['counts'][c]['P'];
 gp=statistics.mean(float(t['proxy_average_precision']) for t in folds if t['category']==c and t['config']==cfg and t['protocol']=='geographic_grid')
 md.append(f'| {c} | {p} | 916 | {cfg} | {s["features"]} | {g:.3f} | {gp:.3f} | {l:.3f} |')
md.extend(['', '## Do the four PU models correctly identify business categories?', '',
'The four P-vs-U models were also scored on *all* geographically held-out known P outlets. A preliminary ranking by each model’s raw proxy output resulted in:', '',
'| Ranking diagnostic | Geographic grid | Leave-one-state-out |','|---|---:|---:|'])
for key,text in [('macro_f1','4-category macro-F1'),('top1_accuracy','Top-1 category accuracy'),('top2_hit_rate','Top-2 category hit rate')]:
 vs=[]
 for protocol in ['geographic_grid','leave_one_state_out']:
  matching=[x for x in rank if x['protocol']==protocol and x['score_method']=='raw_proxy_score']
  vs.append(statistics.mean(float(v[key]) for v in matching))
 md.append(f'| {text} | {vs[0]:.3f} | {vs[1]:.3f} |')
md.extend(['',
'**Key finding:** The separate PU models do not outperform the earlier four-class category classifier (geographic macro-F1 ≈ 0.309). Their proxy ROC-AUC results cannot be compared numerically with macro-F1. Raw scores from independent models are also **not calibrated against one another**.',
'', '## Interpretation / limitations', '',
'1. P-vs-U ROC-AUC measures discrimination between two **data-source groups**, not suitability, new-business viability, or business survival. The 916 U properties may include suitable sites for every category.',
'2. Both P and U have source and regional sampling differences. A model can achieve high proxy AUC by learning source-specific patterns unrelated to suitability.',
'3. Earlier SiteWise audits flagged limited independent verification of many P observations and unresolved subject self-counting for some competition variables. The competition variables are not included in these 54/61 features.',
'4. The four published DOSM variables in the 61-feature version are state-level, not district-level. Pedestrian activity is an engineered proxy, **not measured pedestrian counts**.',
'5. Grid holdouts were used for both model selection and reported grid AUC; this is **development performance**, not unbiased external validation. State holdouts are secondary stress tests, not an untouched prospective external dataset.',
'6. Scores of separate binary models should not be interpreted as calibrated probabilities or directly compared to decide what business to open. The category-ranking diagnostic shows they are not yet trustworthy for this purpose.',
'7. Joblib models should only be loaded from trusted local artifacts. No production integration, SHAP, or calibrated suitability scale is supplied.',
'', '## Deployment recommendation', '',
'**Do not replace** the operational 64-feature general SiteWise PU model. Keep these four binary models in research only. Future work: collect verified category-specific suitability/outcome labels, audit P label quality, assess source differences, calibrate against independent outcome data, and conduct prospective geographic validation.',
'', '## Source and reproducibility', '',
'`train_four_pu.py` creates four P-vs-U models and all grid/LOSO metrics. `check_category_ranking.py` evaluates held-out P classification from the selected models. `predict_research.py` returns research-only scores for a subject ID. Training seed 42. See `DATA_CARD.json` for the dataset SHA-256, columns and state counts.'])
(R/'MODEL_CARD.md').write_text('\n'.join(md),encoding='utf-8')
readme=['# SiteWise — Four Category-Specific PU Research Models','',
'**This package is not approved for production use.**', '',
'## Files', '',
'- `SiteWise_Four_Category_PU_RESEARCH_ONLY.joblib`: all four saved models, exact feature contracts, category names and warnings.',
'- `models/*.joblib`: standalone individual category research models.',
'- `SiteWise_Four_Category_PU_Evaluation.xlsx`: selected metrics, 24 candidate configurations, geographic folds, ranking diagnostics and definitions.',
'- `Grid_Model_Comparison.csv`, `Fold_Metrics.csv`, `Selected_Models.csv`: experiment results.',
'- `Category_Ranking_Diagnostic_Folds.csv`, `Category_Ranking_Diagnostic_PerClass.csv`, `Category_Ranking_Heldout_P.csv`: whether four models identify the actual category of known outlets.',
'- `U_916_Category_PU_Research_Scores.csv`: raw P-vs-U model outputs for each of the 916 U records. **Not suitability probabilities.**',
'- `SiteWise_FNB_Category_61_1796.csv`: original aligned model matrix; use only under source licence.',
'- `train_four_pu.py`, `check_category_ranking.py`: full reproduction.',
'- `predict_research.py`: guarded offline inference; `Example_Prediction_MD-00510.json`: example only.',
'- `MODEL_CARD.md`: methods, evaluation, limitations and deployment decision.',
'', '## Reproduce (Python 3.11+, scikit-learn, numpy, joblib)', '',
'```bash',
'python train_four_pu.py --input SiteWise_FNB_Category_61_1796.csv --out .',
'python check_category_ranking.py .',
'python predict_research.py --model SiteWise_Four_Category_PU_RESEARCH_ONLY.joblib --csv SiteWise_FNB_Category_61_1796.csv --subject-id MD-00510 --acknowledge-research-only',
'```', '',
'## Metric caution', '',
'Your earlier 0.309 score is **4-category macro-F1**. Here the P-versus-U ROC-AUC can be 0.69–0.76 even when the models are poor at distinguishing the four business categories. **Do not present PU AUC as four-class accuracy or site success probability.**', '',
'No FastAPI backend, SHAP code, database, or live SiteWise recommendation ranking was modified.']
(R/'README.md').write_text('\n'.join(readme),encoding='utf-8')
(R/'requirements.txt').write_text('numpy>=1.24\nscikit-learn>=1.3\njoblib>=1.3\nmatplotlib>=3.7\nartifact_tool\n',encoding='utf-8')
# Integrity verification, metadata and final zip.
files=sorted([p for p in R.rglob('*') if p.is_file() and '__pycache__' not in str(p) and p.name!='SHA256_MANIFEST.json'])
(R/'SHA256_MANIFEST.json').write_text(json.dumps({str(p.relative_to(R)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},indent=2))
archive=R.parent/'SiteWise_Four_Category_PU_Models_Complete_Research.zip'
with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
 for p in sorted(R.rglob('*')):
  if p.is_file() and '__pycache__' not in str(p):z.write(p,arcname=str(p.relative_to(R)))
print('ZIP',archive,archive.stat().st_size,'files',len(files)+1)
for p in [R/'SiteWise_Four_Category_PU_RESEARCH_ONLY.joblib',R/'SiteWise_Four_Category_PU_Evaluation.xlsx',archive]:
 assert p.exists() and p.stat().st_size>1000
