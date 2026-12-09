/* OFFLINE DESIGN FIXTURE. Never use this file as a production authority.
   Replace fixtures with existing Jaspr notifier/API readbacks; no fetch(), storage,
   automatic dispatch, or writes. Status names follow stage4_section_status.dart. */
'use strict';
const $ = id => document.getElementById(id);
const scenarios = {
  completed: {label:'Everything completed', ar:'Completed', egd:'Completed', resolved:10, outdated:0, ready:true, adopted:true, stageReady:true, reuse:true},
  new: {label:'First Adaptive Routing execution', ar:'Not started', egd:'Waiting', resolved:0, outdated:0, ready:false, consent:true},
  authorized: {label:'Execution consent recorded', ar:'Waiting', egd:'Waiting', resolved:0, outdated:0, ready:false, authorization:true},
  running: {label:'Execution processing', ar:'Processing', egd:'Waiting', resolved:0, outdated:0, ready:false},
  review: {label:'Generated — awaiting adoption', ar:'Awaiting adoption', egd:'Waiting', resolved:8, outdated:0, ready:false, reuse:true},
  routing: {label:'Routing adopted — EGD-CS not prepared', ar:'Completed', egd:'Waiting', resolved:10, outdated:0, ready:true, reuse:true},
  draft: {label:'Evidence catalogue opened — awaiting preparation', ar:'Completed', egd:'Waiting', resolved:10, outdated:0, ready:true, reuse:true},
  prepared: {label:'EGD-CS prepared — awaiting adoption', ar:'Completed', egd:'Awaiting adoption', resolved:10, outdated:0, ready:true, reuse:true},
  details: {label:'Completed — supporting details unavailable', ar:'Completed', egd:'Completed', resolved:10, outdated:0, ready:true, adopted:true, stageReady:true, reuse:true, detailsError:true},
  failed: {label:'Authoritative routing read failed', ar:'Failed', egd:'Failed', resolved:null, outdated:null, ready:null},
  unavailable: {label:'Current authoritative verdict unavailable', ar:'Unavailable', egd:'Unavailable', resolved:null, outdated:null, ready:null},
  outdated: {label:'Earlier results outdated', ar:'Outdated', egd:'Outdated', resolved:0, outdated:null, ready:false},
  held: {label:'Adopted — separate Stage 4 readiness held', ar:'Completed', egd:'Completed', resolved:10, outdated:0, ready:true, adopted:true, stageReady:false, reuse:true}
};
// Objective counts follow the reported revision-14 acceptance example.
// Only three known question stems are reproduced; unknown wording is not invented.
const questions = [
 ['O01', ['Confirmed question — wording not supplied']],
 ['O02', ['Confirmed question — wording not supplied','Confirmed question — wording not supplied']],
 ['O03', ['Before you could judge whether a meal at this proposed fast-food outlet is good value, which price details would you need? Select all that apply.']],
 ['O04', ['Confirmed question — wording not supplied','Service-format prerequisite — exact wording not supplied']],
 ['O05', ['Confirmed question — wording not supplied','For a family social visit where you would dine in or have no preference between dine-in and takeaway, how important would comfortable seating be to you?','When choosing takeaway for a family social visit to this proposed outlet, how important is it that you can collect your order quickly, without a long wait?']],
 ['O06', ['Confirmed question — wording not supplied']]
];
let n=0;
$('question-list').innerHTML=questions.map(([id,items])=>`<div class="objective"><h4>${id} — Research objective <span class="muted">· ${items.length} ${items.length===1?'question':'questions'}</span></h4>${items.map(stem=>`<div class="question-card"><div class="row"><span class="question-label">Q${++n} · ${stem}</span><span class="status-chip is-done">Selected</span></div><details class="technical"><summary>More details</summary><p>Original revision, original BCB fingerprint, candidate ID, compatibility verdict and generation provenance must be read from the actual question record. These values are not supplied in this fixture.</p></details></div>`).join('')}</div>`).join('');
const tone = status => status==='Completed'?'is-done':status==='Failed'?'is-fail':['Awaiting adoption','Outdated'].includes(status)?'is-warn':'is-muted';
const icon = status => status==='Completed'?'✓':status==='Failed'?'!':status==='Processing'?'':'◷';
function indicator(id,status,badge=false){const el=$(id);el.className=(badge?'status-chip ':'s4d-dash__summary-state ')+tone(status);el.innerHTML=`<span aria-hidden="true">${icon(status)}</span> ${status}`;}
function move(next){$('scenario').value=next;render();}
function modal(msg){$('dialog-text').textContent=msg;$('preview-dialog').showModal();}
const action=(label,handler,secondary=false)=>`<button type="button" class="${secondary?'secondary':'primary'}" data-action="${handler}">${label}</button>`;
const ack=(label,button,handler)=>`<label class="check"><input type="checkbox" data-ack> <span>${label}</span></label><div class="actions"><button class="primary" type="button" data-action="${handler}" data-ack-submit disabled>${button}</button></div>`;
const facts = items=>`<dl class="facts">${items.map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>`;
const rule=(title,desc,pending)=>`<div class="rule-card"><div class="row"><div><strong>${title}</strong><p>${desc}</p></div><span class="status-chip ${pending?'is-warn':'is-done'}">${pending?'Awaiting adoption':'Adopted'}</span></div></div>`;
const patterns=[['P01 — Screen-out','Not applicable'],['P02 — Conditional branching','Applied'],['P03 — Skip logic','Applied'],['P04 — Early completion','Not applicable'],['P05 — Normal completion','Adopted']];
const patternsHtml=()=>patterns.map(([k,v])=>`<div class="pattern-row"><span>${k}</span><span class="${v==='Not applicable'?'is-muted':'is-done'}">${v}</span></div>`).join('');
function render(){
 const key=$('scenario').value, s=scenarios[key];
 indicator('ar-summary',s.ar);indicator('ar-badge',s.ar,true);indicator('egd-summary',s.egd);indicator('egd-badge',s.egd,true);
 $('resolved').textContent=s.resolved??'—';$('unresolved').textContent=s.resolved===null?'—':10-s.resolved;$('outdated').textContent=s.outdated??'—';
 $('readiness-text').textContent=s.ready?'All routing dispositions are resolved. 10 of 10 confirmed questions have exactly one current owner disposition.':s.ready===null?'Current routing readiness cannot be verified. Saved records have not been deleted.':key==='outdated'?'Earlier results no longer bind the current confirmed pool.':`${10-s.resolved} of 10 routing dispositions remain unresolved.`;
 let ar='';
 if(s.reuse){
  ar=`<div class="flow-block"><p class="info-copy">Existing routing results are current</p><p class="hint">${s.ready?'All current routing dispositions are resolved. No further generation or execution consent is required.':'Use the existing review and adoption controls. No additional generation is required.'}</p>`;
  if(s.detailsError) ar+='<div class="message warning"><strong>Adaptive design details temporarily unavailable.</strong><span>The current routing policy remains independently verified.</span></div>';
  else ar+=`<div class="metrics two"><div class="metric"><span>Independent questions</span><strong>8</strong></div><div class="metric"><span>Conditional follow-ups</span><strong>2</strong></div></div>${rule('Conditional follow-up — seating','Show for DINE_IN or EQUAL_PREFERENCE.',!s.ready)}${rule('Conditional follow-up — quick collection','Show for TAKEAWAY or EQUAL_PREFERENCE.',!s.ready)}`;
  if(!s.ready) ar+=`<p class="hint">In the actual app, retain individual review and adoption controls for unresolved candidates. The preview button does not adopt anything.</p><div class="actions">${action('Review recorded dispositions','review',true)}</div>`;
  ar+='</div>';
 } else if(s.consent){ar=`<div class="flow-block"><h4>Execution disclosure</h4>${facts([['Questions in scope','10'],['Maximum calls','1'],['Provider / model','Read exact execution manifest'],['Consent','Required for this new execution']])}<p class="hint">Review the complete disclosure and manifest in the maintained application before recording consent.</p>${ack('I have reviewed this exact disclosure and grant one owner execution consent for it.','Record execution consent','consent')}</div>`;}
 else if(s.authorization){ar=`<div class="flow-block"><h4>Owner consent recorded</h4><p class="hint">No provider call has been made. The existing single-use authorization is required to execute.</p>${ack('I approve using this recorded consent for one genuine Adaptive Routing cloud call now.','Execute Adaptive Routing design','execute')}</div>`;}
 else if(key==='running'){ar='<div class="flow-block"><h4><span class="spinner" aria-hidden="true"></span> Executing Adaptive Routing</h4><p class="hint">Duplicate execution is disabled. Select another simulated condition above to preview the result.</p></div>';}
 else {ar=`<div class="message ${key==='failed'?'error':'warning'}"><strong>${key==='outdated'?'Earlier results are outdated':'Unable to verify current routing readiness'}</strong><span>${key==='outdated'?'Refresh the current binding. Do not silently reuse earlier results.':'Existing stored results are preserved. Refresh the current authoritative read.'}</span><div class="actions">${action('Refresh preparation','refresh',true)}</div></div>`;}
 $('ar-content').innerHTML=ar;
 $('ar-technical').innerHTML=`<p>Fixture of the existing API fields. Technical codes below describe a possible new execution; they are not whole-pool completion blockers.</p><pre>${JSON.stringify({reuse_existing_results:s.reuse??false,ready_for_consent:s.consent??false,execution_preview_blockers:s.reuse?['RD_ADAPTIVE_RESULTS_ALREADY_CURRENT']:[],confirmed_pool_policy:{ready:s.ready,blockers:s.ready===true?[]:s.ready===null?null:'Read actual unresolved question records'}},null,2)}</pre>`;
 let egd='';
 if(s.adopted){egd=`<div class="flow-block"><p class="info-copy">Execution policy adopted</p><div>${patternsHtml()}</div>${facts([['Execution mode','EGD_CS_READY_SET/1'],['Policy adopted','Yes'],['Confirmed questions','10'],['Cloud execution required','No']])}<p class="hint">The adopted policy is verified for this simulated current pool. Publication and respondent authorization are separate operations.</p></div>`;}
 else if(key==='prepared'){egd=`<div class="flow-block"><h4>Prepared execution policy</h4><p class="hint">Review the exact prepared manifest before adopting. A prepared draft is not an adopted policy.</p>${ack('I approve the prepared evidence catalogue and execution policy.','Adopt execution policy','adopt')}</div>`;}
 else if(key==='draft'){egd=`<div class="flow-block"><h4>Review exact evidence catalogue</h4><p class="hint">The actual evidence mappings, stopping policy and terminal policies must come from the backend draft.</p>${ack('I have reviewed the exact evidence catalogue and policy.','Prepare execution policy','prepare')}</div>`;}
 else if(s.ready){egd=`<div class="flow-block"><h4>Routing dispositions resolved</h4><p class="hint">Prepare the deterministic execution policy using the existing scientific review flow.</p><div class="actions">${action('Review exact evidence catalogue','draft')}</div></div>`;}
 else egd='<p class="hint">Complete and verify the current Adaptive Design before preparing or adopting the execution policy.</p>';
 $('egd-content').innerHTML=egd;
 $('egd-technical').textContent=JSON.stringify({ready_set_policy_adopted:s.adopted??(s.ready===null?null:false),future_compilation_mode:s.adopted?'EGD_CS_READY_SET/1':s.ready===null?null:'LEGACY_TRAVERSAL/1',cloud_execution_required:false,blockers:s.adopted?[]:s.ready===null?null:['AR_EGD_APPROVED_EVIDENCE_CATALOGUE_REQUIRED','AR_EGD_EXACT_RELEASE_EXECUTION_POLICY_ADOPTION_REQUIRED']},null,2);
 $('stage-checklist').innerHTML=[['Business context confirmed',true],['Research objectives confirmed',true],['AI execution authorization satisfied',s.reuse||s.authorization===true],['Questions saved and reviewed',true],['Expected responses recorded',true],['Question selection confirmed',true],['Adaptive Design completed',s.ready===true],['EGD-CS execution policy adopted',s.adopted===true],['Authoritative Stage 4 readiness',s.stageReady===true]].map(([label,done])=>`<div class="checkitem ${done?'done':''}"><span class="mark" aria-hidden="true">${done?'✓':'–'}</span><span>${label}</span><span class="check-state">${done?'Verified':'Not verified'}</span></div>`).join('');
 $('continue').disabled=s.stageReady!==true;$('nav-note').textContent=s.stageReady?'Current Stage 4 readiness verified in this fixture.':'Continue remains governed by the separate authoritative Stage 4 readiness verdict.';
 $('journey-current').querySelector('span').textContent=s.stageReady?'✓':'4';$('journey-current').classList.toggle('done',s.stageReady===true);
}
Object.entries(scenarios).forEach(([key,s])=>$('scenario').add(new Option(s.label,key)));
$('scenario').addEventListener('change',render);
document.addEventListener('change',e=>{if(e.target.matches('[data-ack]')){e.target.closest('.flow-block').querySelector('[data-ack-submit]').disabled=!e.target.checked;}});
document.addEventListener('click',e=>{const b=e.target.closest('[data-action]');if(!b||b.disabled)return;switch(b.dataset.action){case'consent':move('authorized');break;case'execute':move('running');break;case'draft':move('draft');break;case'prepare':move('prepared');break;case'adopt':move('completed');break;case'review':modal('Preview only. Reuse the existing individual candidate review, independent confirmation and adoption operations. No decisions have been recorded.');break;case'refresh':modal('Preview only. The real application must refresh the existing authoritative endpoints for the current assessment and revision.');break;}});
$('continue').addEventListener('click',()=>modal('Preview only. The maintained application invokes its existing Stage 5 navigation after authoritative readiness is verified. No real navigation or publication was performed.'));
move('completed');
