'use strict';
// Offline source/extraction parity only; never launches a browser or an API.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const {run} = require('./reference_engine.cjs');
const sourceMap = require('./SOURCE_MAP.json');
const crypto = require('node:crypto');
const html = fs.readFileSync(sourceMap.source, 'utf8');
assert.equal(crypto.createHash('sha256').update(fs.readFileSync(sourceMap.source)).digest('hex'), sourceMap.source_sha256);
let original = html.match(/<script[^>]*>([\s\S]*?)<\/script>/i)[1];
// Exclude the demonstration inventory before evaluating any reference code.
original = original.replace(/^const DATA=.*$/m, 'const DATA=INPUT.peers;');
original = original.replace(/^renderRefs\(\);render\(\);\s*$/m, '');
const project = `
p=INPUT.property;a=INPUT.answers;detail=INPUT.details;budget=INPUT.budget;
revision=INPUT.revision-1;selected=rules().filter(x=>x.ok).slice(0,2);
const b=buildBCB(); const f=findings(b);
OUTPUT={fixed,catalog,cats,services,features,peer:percentile(),rules:rules(),
selected:selected.map(x=>x.id),diagnostic:diag(),bcb:b,
findings:f.map(x=>({...x,evidence_text:evidenceText(x,b),coverage_explanation:coverageExplanation(x,b)})),
objectives:catalog.map(o=>({id:o.id,...evaluate(o,b)})),
diagnosis_html:diagnosisHTML(b),catalogue_html:catalogueHTML(b),illustrative_items:items(b)};`;
let cases=0;
for (const competitor of [null,14,15,18]) for (const walk of [null,500,501])
for (const concept of ['Café','Not decided']) for (const prepared of [false,true])
for (const delivery of [false,true]) for (const budget of ['', '1000']) {
 const input={property:{id:'SYNTHETIC',state:'Johor',property_type:'Shop',rental_rm:2000,
  fnb_competitors_500m:competitor,nearest_transit_walk_m:walk},
  peers:Array.from({length:20},(_,i)=>({state:'Johor',property_type:'Shop',fnb_competitors_500m:i+1})),
  answers:{F1:'First F&B business',F2:concept,F3:'Office workers',F4:'RM10–19.99',
   F5:prepared?['Competitor analysis','Customer demand research','Pricing research','Site inspection']:['None yet'],
   A1:'Not sure',A2:'Not sure',A3:'Price',A4:'No evidence yet',A5:'Public transport',A6:'Not validated',D1:'No research yet'},
  details:{products:['Coffee and tea'],services:delivery?['Delivery']:['Dine-in'],
   features:['Comfortable seating'],occasion:'During a usual journey'},budget,revision:4,
  confirmed_at:'2026-12-01T00:00:00.000Z'};
 const RealDate=Date;
 const context=vm.createContext({INPUT:input,Date:class extends RealDate{constructor(){super(input.confirmed_at);}}});
 new vm.Script(original+'\n'+project).runInContext(context,{timeout:1000});
 // JSON normalizes cross-realm prototypes and the source's undefined fields.
 assert.deepEqual(JSON.parse(JSON.stringify(run(input))), JSON.parse(JSON.stringify(context.OUTPUT)));
 cases++;
}
process.stdout.write(JSON.stringify({status:'PASS',cases,source_sha256:sourceMap.source_sha256,
 scope:'Original HTML versus exact extraction; not Python/API/database integration.'},null,2)+'\n');
