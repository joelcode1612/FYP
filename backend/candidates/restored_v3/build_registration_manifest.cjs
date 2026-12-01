'use strict';
// Review artifact only. Does not connect to a database or authorize a version.
const fs=require('node:fs');const {run}=require('./reference_engine.cjs');
const source=require('./SOURCE_MAP.json');
const x=run({property:{id:'SYNTHETIC',state:'Synthetic',property_type:'Shop'},peers:[],
 answers:{F1:'First F&B business',F2:'Café',F5:[]},details:{},budget:'',revision:1,
 confirmed_at:'2026-12-01T00:00:00.000Z'});
const diagnostic=run({property:{id:'SYNTHETIC',state:'Synthetic',property_type:'Shop',fnb_competitors_500m:20},
 peers:Array.from({length:20},(_,i)=>({state:'Synthetic',property_type:'Shop',fnb_competitors_500m:i})),
 answers:{F1:'First F&B business',F2:'Café',F5:[],A3:'Price'},details:{},budget:'',revision:1,
 confirmed_at:'2026-12-01T00:00:00.000Z'}).diagnostic;
const manifest={approval_state:'PROPOSED_NOT_AUTHORIZED',code:'M2V3_RESTORED',
 version_tag:'M2V3-RESTORED-'+source.source_sha256.slice(0,12),source_sha256:source.source_sha256,
 registration_executed:false,ordinary_assessment_activation_authorized:false,
 fixed:x.fixed,adaptive:x.rules.map(({id,rank,title,q,opts})=>({id,rank,title,q,opts})),
 adaptive_wording_variants:{A3_expanding_existing:'How will you adapt your existing competitive strategy to this location?'},
 maximum_eligible_adaptive_questions:2,diagnostic,
 supporting_details:{products:x.cats,services:x.services,features:x.features,
  source_fields:['occasion','exact','product','portion','price','fulfil','charges'],
  source_requirement:'Use exact detailHTML, exactReady, toggleDetail and field behaviour; do not reinterpret requiredness.'},
 option_encoding:'Exact source strings; stable F/A/D IDs. No independently invented option codes.',
 legacy_policy:'No M2V2 reclassification, answer copying, confirmation rewriting or historical deletion.',
 approval_scope_requested:'Register and activate only for a controlled owner test assessment; ordinary activation held.',
 unresolved_engineering:['Source-exact supporting detail form port','Authorized property/GEO evidence snapshot adapter',
 'Production BCB envelope and canonical hash adapter','Source-exact draft validation/confirmation integration']};
fs.writeFileSync(__dirname+'/REGISTRATION_MANIFEST_REVIEW.json',JSON.stringify(manifest,null,2)+'\n');
