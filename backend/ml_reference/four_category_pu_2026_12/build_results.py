from pathlib import Path
import csv,statistics
from artifact_tool import Workbook, SpreadsheetFile
ROOT=Path(__file__).parent

def load(name):
    with open(ROOT/name,encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
sel=load('Selected_Models.csv'); fold=load('Fold_Metrics.csv'); comp=load('Grid_Model_Comparison.csv'); rank=load('Category_Ranking_Diagnostic_Folds.csv')
cats=['Restaurant','Cafe / Coffee','Bakery / Dessert / Beverage','Fast Food / Takeaway']
mean=lambda vals:float(statistics.mean(vals)) if vals else None
f=lambda r,k:float(r[k])
BLUE='#1D4ED8';DARK='#172B4D';WHITE='#FFFFFF';PALE='#EAF2FF';GRAY='#64748B';LIGHT='#EFF4FA'
wb=Workbook.create()

def sheet(name,title,subtitle,heads,data,widths=None):
    s=wb.worksheets.add(name)
    n=len(heads)
    if n>1:s.merge_cells(f'A1:{excelcol(n)}1');s.merge_cells(f'A2:{excelcol(n)}2')
    s.get_range('A1').values=[[title]];s.get_range('A2').values=[[subtitle]]
    s.get_range('A1').format.font.bold=True;s.get_range('A1').format.font.color=DARK
    s.get_range('A1').format.font.size=18
    s.get_range('A2').format.font.color=GRAY;s.get_range('A2').format.font.size=10
    s.get_range_by_indexes(3,0,1,n).values=[heads]
    header=s.get_range_by_indexes(3,0,1,n)
    header.format={'fill':BLUE,'font':{'color':WHITE,'bold':True},'row_height':30,'wrap_text':True,'vertical_alignment':'center'}
    if data:
        s.get_range_by_indexes(4,0,len(data),n).values=data
    s.get_range_by_indexes(0,0,max(5,len(data)+4),n).format.row_height=21
    s.get_range_by_indexes(3,0,1,n).format.row_height=35
    for i,h in enumerate(heads):
        width = (widths[i] if widths and i<len(widths) else min(34,max(14,len(str(h))+3)))
        s.get_range_by_indexes(0,i,max(6,len(data)+4),1).format.column_width=width
    s.freeze_panes.freeze_rows(4)
    return s

def excelcol(n):
    s=''
    while n:n,d=divmod(n-1,26);s=chr(65+d)+s
    return s

headers=['Category','Selected model','Features','Training P','Training U','Grid ROC-AUC (proxy)','Grid average precision','Grid P-recall @ U-top20%','LOSO ROC-AUC (proxy)','LOSO average precision']
data=[]
for x in sel:
    c=x['category'];cfg=x['config'];r0=[r for r in fold if r['category']==c and r['config']==cfg and r['protocol']=='geographic_grid'];r1=[r for r in fold if r['category']==c and r['config']==cfg and r['protocol']=='leave_one_state_out']
    data.append([c,cfg,int(x['features']),{'Restaurant':327,'Cafe / Coffee':253,'Bakery / Dessert / Beverage':183,'Fast Food / Takeaway':117}[c],916,
    mean([f(r,'proxy_auc') for r in r0]),mean([f(r,'proxy_average_precision') for r in r0]),mean([f(r,'p_recall_at_u_top20pct') for r in r0]),mean([f(r,'proxy_auc') for r in r1]),mean([f(r,'proxy_average_precision') for r in r1])])
s=sheet('Overview','SITEWISE | CATEGORY-SPECIFIC PU MODELS','Research comparison • 880 known F&B outlets + 916 unlabelled commercial properties • November 2026',headers,data,[34,20,13,14,14,23,23,26,23,23])
s.get_range('F5:J8').set_number_format('0.000')
s.get_range('A11').values=[['READ THIS BEFORE INTERPRETING THE SCORES']]
s.get_range('A11').format.font.bold=True;s.get_range('A11').format.font.color=DARK
notes=[
 'ROC-AUC and average precision here measure discrimination of known category P outlets from U properties (unknown labels).',
 'U is not a verified unsuitable or failed business location. Scores are NOT probabilities of commercial success.',
 'Each category has its own P-versus-U model; raw scores are NOT calibrated against other categories.',
 'Grid metrics are development/model-selection results. Leave-one-state-out checks are diagnostic, NOT an untouched external test.',
 'Original 4-category classifier macro-F1 = 0.309 (earlier experiment); this is a different task and metric.',
 'Four-PU ranking diagnostic on held-out known P: raw-score category macro-F1 0.261 (grid), 0.180 (LOSO).',
 'Not approved for replacing the operational SiteWise general PU model or showing suitability probabilities to entrepreneurs.'
]
for i,t in enumerate(notes,12):
 s.merge_cells(f'A{i}:J{i}');s.get_range(f'A{i}').values=[[t]];s.get_range(f'A{i}').format.font.color=GRAY;s.get_range(f'A{i}').format.row_height=24

w=sheet('24 Model Comparisons','MODEL SELECTION | 24 CANDIDATES','Three algorithms × 54 / 61 features × four categories; geographic-grid fold means',
 ['Category','Model configuration','Features','Mean proxy ROC-AUC','Std proxy ROC-AUC','Mean average precision','Mean proxy F1 @ 0.5','P recall @ top 20% U'],
 [[r['category'],r['config'],int(r['features']),f(r,'grid_mean_proxy_auc'),f(r,'grid_std_proxy_auc'),f(r,'grid_mean_proxy_ap'),f(r,'grid_mean_proxy_f1_0p5'),f(r,'grid_mean_p_recall_at_u_top20pct')] for r in comp], [34,20,14,23,23,24,25,24]);w.get_range('D5:H28').set_number_format('0.000')

keys=['category','config','model','features','protocol','fold','train_p','train_u','test_state','p_test','u_test','proxy_auc','proxy_average_precision','positive_fraction','ap_lift','proxy_f1_0p5','proxy_balanced_accuracy_0p5','p_recall_at_u_top20pct']
fm=[]
for r in fold:
 row=[]
 for k in keys:
  v=r.get(k)
  if k in ('features','fold','train_p','train_u','p_test','u_test'):v=int(v)
  elif k in ('proxy_auc','proxy_average_precision','positive_fraction','ap_lift','proxy_f1_0p5','proxy_balanced_accuracy_0p5','p_recall_at_u_top20pct'):v=float(v)
  row.append(v)
 fm.append(row)
sheet('Fold Metrics','ALL GEOGRAPHIC FOLDS','Four 0.12-degree grid holdouts for all candidates; four leave-one-state-out checks for selected candidates',
 ['Category','Config','Algorithm','Features','Validation','Fold','Train P','Train U','Held-out state','Test P','Test U','Proxy AUC','Average precision','P fraction','AP lift','Proxy F1 @ .5','Proxy balanced acc.','P recall U-top20%'],fm, [33,20,15,12,22,9,12,12,25,11,11,14,17,13,12,16,18,18])

rk=[]
for r in rank:
 rk.append([r['protocol'],int(r['fold']),r['score_method'],int(r['test_P_all_categories']),f(r,'macro_f1'),f(r,'top1_accuracy'),f(r,'top2_hit_rate')])
sheet('4 Category Ranking Diagnostic','DO THEY DISTINGUISH F&B CATEGORIES?','Held-out P only; cross-model raw probabilities are uncalibrated; training-U percentiles are exploratory normalization',
 ['Protocol','Fold','Scoring method','Held-out labelled P','4-class macro-F1','Top-1 accuracy','Top-2 hit rate'],rk,[24,12,26,22,22,20,20])

sc=[]
for r in sel:sc.append([r['category'],r['config'],int(r['features']),f(r,'grid_proxy_auc'),f(r,'grid_proxy_ap')])
sheet('Selected Models','SELECTED EXPERIMENTAL MODELS','One separate estimator per F&B category; selected using mean geographic-grid proxy ROC-AUC',
 ['Category','Selected configuration','Number of features','Grid proxy ROC-AUC','Grid proxy AP'],sc,[37,25,22,24,21])

doc=[
 ['P','Established business operating in the specified F&B category (not verified as economically successful)'],
 ['U','Commercial property with unverified F&B category and unknown outcome; never equivalent to a negative label'],
 ['Proxy ROC-AUC','Ranks a held-out known P above an unlabelled property; 0.5 chance baseline; not viability accuracy'],
 ['Proxy average precision','P-vs-U retrieval metric; compare with P fraction in the held-out fold; not real success precision'],
 ['P recall at U top20%','Share of held-out P above score threshold where roughly the highest 20% of U lie'],
 ['Category macro-F1','Four-class category identity on held-out labelled P; this is more comparable to original category classifier'],
 ['Grid folds','GroupShuffleSplit with floor(lat/.12),floor(lon/.12), seed 42, four repeats'],
 ['LOSO','Leave-one-state-out across four Malaysian states; development stress test'],
 ['Feature sets','First 54 original numeric location features or expanded 61 including 3 Overture and 4 DOSM state-level fields'],
 ['Limitation','LandScan/Overture foot traffic proxy is not measured footfall; DOSM statistics are state-level'],
 ['Source leakage','P and U originate from different collection sources; proxy AUC may reflect survey/catalogue differences'],
 ['Decision','Research-only. Validate true rental outcomes, category-specific viability and score comparability before any live deployment']
]
sheet('Metric Definitions','HOW TO INTERPRET THIS EXPERIMENT','Source: SiteWise_FNB_Category_61_1796.csv and reproducible train_four_pu.py; results generated locally',
 ['Term','Definition / important limitation'],doc,[29,112])

# Small verification: avoid formula dependence and validate key outputs.
try:
 q=wb.inspect({'kind':'table','range':'Overview!A4:J8','include':'values','table_max_rows':7,'table_max_cols':10})
 print('INSPECT',str(q.ndjson)[:2500])
except Exception as e: print('inspect note',str(e)[:400])
path=ROOT/'SiteWise_Four_Category_PU_Evaluation.xlsx'
SpreadsheetFile.export_xlsx(wb).save(str(path))
print('EXPORTED',path,path.stat().st_size)
