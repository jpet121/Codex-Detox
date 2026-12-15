'use strict';
const assert=require('node:assert/strict');
const {buildReviewPayload:build,parseReviewPayload:parse}=require('../assets/report.js');
const findings=[{id:'one',actions:['Archive project copy','Keep']},{id:'two',actions:['Manual review','Keep']}];
const choices=new Map([['one',{selected:true,action:'Keep',comment:'selected note'}],['two',{selected:false,action:'Keep',comment:'unchecked note'}]]);
const payload=build('run','revision',findings,choices);
assert.deepEqual(payload.items,[{id:'one',action:'Keep'}]);
assert.deepEqual(payload.comments,[{id:'one',text:'selected note'},{id:'two',text:'unchecked note'}]);
const restored=parse(payload,'run','revision',findings);
assert.deepEqual(restored.get('one'),choices.get('one'));
assert.deepEqual(restored.get('two'),{selected:false,action:'Manual review',comment:'unchecked note'});
restored.get('two').selected=true;
assert.equal(build('run','revision',findings,restored).items[1].action,'Manual review');
choices.get('one').selected=false;
assert.equal(build('run','revision',findings,choices).items.length,0);
assert.equal(build('run','revision',findings,choices).comments.length,2);
const invalid=[
  p=>({...p,run:'other'}),p=>({...p,findings_revision:'stale'}),p=>({...p,approval:true}),
  p=>({...p,items:[{id:'unknown',action:'Keep'}]}),p=>({...p,items:[{id:'one',action:'Delete'}]}),
  p=>({...p,items:[...p.items,...p.items]}),p=>({...p,comments:[...p.comments,...p.comments]}),
  p=>({...p,comments:[{id:'two',text:1}]}),p=>({...p,comments:[{id:'two',text:'x'.repeat(2001)}]}),
  p=>({...p,comments:[{id:'unknown',text:'note'}]}),p=>({...p,extra:true}),p=>[]
];
for(const transform of invalid){const input=transform(structuredClone(payload)),before=JSON.stringify(input);assert.throws(()=>parse(input,'run','revision',findings));assert.equal(JSON.stringify(input),before);}
console.log('PASS: selected Keep, all unchecked notes, comments-only, truthful unchecked-action reset, select-all neighbor and 12 atomic reject cases. Pure data execution; no browser/DOM pass.');
