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

// Exercise the actual report listeners with a small DOM fixture.
const vm=require('node:vm'),fs=require('node:fs');
class Element {
  children=[]; handlers={}; selectedIndex=0;
  setAttribute(key,value){this[key]=String(value);}
  addEventListener(key,fn){this.handlers[key]=fn;}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(){this.children=[];}
  get value(){return this.children[this.selectedIndex]?.value??this.textContent;}
  set value(value){Object.defineProperty(this,'value',{value,writable:true});}
}
const elements=new Map();
function get(id){
  if(!elements.has(id))elements.set(id,new Element());
  return elements.get(id);
}
for(const key of ['folder','area'])get(key).append({value:'All '+key+'s'});
get('data').textContent=JSON.stringify({run:'run',revision:'revision',
  findings:['42','All folders','Other'].map((folder,i)=>({
    folder,id:String(i),title:folder,area:'Interface',detail:'a.md\nb.md\n'+'c'.repeat(220)+'.md',actions:['Keep']
  }))});
vm.runInNewContext(fs.readFileSync(require.resolve('../assets/report.js'),'utf8'),
  {document:{getElementById:get,createElement:()=>new Element()}});
const folder=get('folder');
assert.equal(get('cards').children.length,3);
const detail=get('cards').children[0].children.find(node=>node.class==='detail');
assert.equal(detail.textContent.split('\n').length,3);
assert.match(fs.readFileSync(require.resolve('../assets/report.css'),'utf8'),/\.detail\{white-space:pre-wrap;overflow-wrap:anywhere/);
folder.selectedIndex=1;
folder.handlers.change();
assert.equal(get('cards').children.length,1);
assert.equal(get('cards').children[0].children[1].textContent,'42');
console.log('PASS: string project 42 remains visible under its folder.');
folder.selectedIndex=2;
folder.handlers.change();
assert.equal(get('cards').children.length,1);
assert.notEqual(folder.children[2].textContent,'All folders');
get('select-visible').handlers.click();
get('dialog').showModal=()=>{};
get('preview').handlers.click();
assert.deepEqual(JSON.parse(get('draft').textContent).items,[{id:'1',action:'Keep'}]);
console.log('PASS: All folders project is distinct from the wildcard and Select visible selects only its finding.');

// Check actual export and preview handlers with 525 unchecked comments.
elements.clear();
for(const key of ['folder','area'])get(key).append({value:'All '+key+'s'});
const many=Array.from({length:525},(_,i)=>({id:i.toString(16).padStart(64,'0'),
  title:'Item '+i,folder:'Project',area:'Skills',actions:['Keep'],detail:'fixture'}));
get('data').textContent=JSON.stringify({run:'run',revision:'revision',findings:many});
let downloads=0;
vm.runInNewContext(fs.readFileSync(require.resolve('../assets/report.js'),'utf8'),{
  document:{getElementById:get,createElement:()=>new Element()},
  Blob,URL:{createObjectURL(){downloads++;return 'fixture';}},setTimeout(){}});
Element.prototype.click=()=>{};
for(const card of get('cards').children){
  const note=card.children[7];
  note.value='x'.repeat(2000);
  note.handlers.input();
}
get('export').handlers.click();
assert.equal(downloads,0,'Oversized review must not be downloaded');
assert.match(get('status').textContent,/1 MiB/);
get('dialog').showModal=()=>{};
get('preview').handlers.click();
assert.equal(JSON.parse(get('draft').textContent).comments.length,525);
console.log('PASS: oversized export refused with all 525 comments preserved in the preview.');

const {reviewBlob}=require('../assets/report.js');
const maxBytes=1048576;
const rows=Array.from({length:525},(_,i)=>({id:i.toString(16).padStart(64,'0'),actions:['Keep']}));
for(const prefix of ['a','界']){
  const data={...payload,items:[],comments:rows.map(r=>({id:r.id,text:prefix}))};
  let remaining=maxBytes-1-Buffer.byteLength(JSON.stringify(data,null,2));
  for(const note of data.comments){
    const added=Math.min(remaining,1998);
    note.text+='x'.repeat(added);
    remaining-=added;
  }
  assert.equal(reviewBlob(data).size,maxBytes-1);
  data.comments.at(-1).text+='x';
  assert.equal(reviewBlob(data).size,maxBytes);
  assert.equal(parse(data,'run','revision',rows).size,525);
  data.comments.at(-1).text+='x';
  assert.throws(()=>reviewBlob(data),/1 MiB/);
  assert.equal(Buffer.byteLength(JSON.stringify(data,null,2)),maxBytes+1);
}
console.log('PASS: UTF-8 review export byte limits and preservation.');

// Measure full-row scans separately from timing. No per-input traversal is allowed.
let scans=0;
for(const size of [100,200]){
  elements.clear();
  for(const key of ['folder','area'])get(key).append({value:'All '+key+'s'});
  get('data').textContent=JSON.stringify({run:'run',revision:'revision',findings:many.slice(0,size)});
  const context=vm.createContext({document:{getElementById:get,createElement:()=>new Element()}});
  vm.runInContext(fs.readFileSync(require.resolve('../assets/report.js'),'utf8'),context);
  vm.runInContext(`globalThis.visits=0;
    const filter=Array.prototype.filter;
    Array.prototype.filter=function(...args){visits+=this.length;return filter.apply(this,args)};`,context);
  const input=get('cards').children[0].children[7];
  const times=[];
  for(let repeat=0;repeat<3;repeat++){
    const start=performance.now();
    for(let i=0;i<size;i++){
      input.value=i%2?'note':' ';
      input.handlers.input();
    }
    times.push((performance.now()-start).toFixed(2));
  }
  scans+=context.visits;
  assert.equal(get('count').textContent,'0 selected; 1 comment');
  console.log('Rows and inputs',size,'filter visits',context.visits,'milliseconds',times.join(', '));
  input.value='\u0085';
  input.handlers.input();
  if(!scans)assert.equal(get('count').textContent,'0 selected; 0 comments');
  input.value='🚀'.repeat(2000);
  input.handlers.input();
  get('dialog').showModal=()=>{};
  get('preview').handlers.click();
  assert.equal(JSON.parse(get('draft').textContent).comments[0].text,input.value);
}
assert.equal(scans,0);
console.log('PASS: changing a comment does not rescan rows.');
for(const length of [1001,2000]){
  const note='🚀'.repeat(length);
  const data={...payload,comments:[{id:'two',text:note}]};
  assert.equal(parse(data,'run','revision',findings).get('two').comment,note);
}
for(const text of ['\u0085','🚀'.repeat(2001)]){
  assert.throws(()=>parse({...payload,comments:[{id:'two',text}]},'run','revision',findings));
}
console.log('PASS: Unicode code point and blank-comment boundaries.');

async function importRaces(){
  elements.clear();
  for(const key of ['folder','area'])get(key).append({value:'All '+key+'s'});
  get('data').textContent=JSON.stringify({run:'run',revision:'revision',
    findings:findings.map(f=>({...f,folder:'Project',area:'Skills',title:f.id}))});
  vm.runInNewContext(fs.readFileSync(require.resolve('../assets/report.js'),'utf8'),
    {TextDecoder,document:{getElementById:get,createElement:()=>new Element()}});
  function pending(){
    let resolve;
    const arrayBuffer=()=>new Promise(done=>{resolve=done;});
    const done=get('import').handlers.change({target:{files:[{size:123,arrayBuffer}]}});
    return async data=>{resolve(Buffer.from(JSON.stringify(data)));await done;};
  }
  const old=pending(), newer=pending();
  await newer(payload);
  await old({...payload,comments:[]});
  const note=get('cards').children[0].children.find(el=>el.handlers.input);
  assert.equal(note.value,'selected note');
  const late=pending();
  note.value='new edit';
  note.handlers.input();
  await late(payload);
  assert.match(get('status').textContent,/Choices changed/);
  get('dialog').showModal=()=>{};
  get('preview').handlers.click();
  assert.equal(JSON.parse(get('draft').textContent).comments[0].text,'new edit');
  const importBytes=bytes=>get('import').handlers.change({target:{files:[new Blob([bytes])]}});
  const corrupt=Buffer.from(JSON.stringify(payload));
  corrupt[corrupt.indexOf('selected note')]=0xff;
  for(const bytes of [corrupt,...['\ud800','\udfff'].map(text=>
      JSON.stringify({...payload,comments:[{id:'one',text}]}))]){
    await importBytes(bytes);
    assert.match(get('status').textContent,/Import stopped/);
    get('preview').handlers.click();
    assert.equal(JSON.parse(get('draft').textContent).comments[0].text,'new edit');
  }
  for(const bad of [JSON.stringify(payload).replace('"approval":','"approval":true,"approval":'),
      JSON.stringify(payload).replace('"text":','"te\\u0078t":"lost","text":')]){
    await importBytes(bad);
    assert.match(get('status').textContent,/Duplicate JSON field/);
    get('preview').handlers.click();
    assert.equal(JSON.parse(get('draft').textContent).comments[0].text,'new edit');
  }
  await importBytes(JSON.stringify({...payload,comments:[{id:'one',text:'quote ": and slash \\:'}]}));
  assert.match(get('status').textContent,/Restored/);
  console.log('PASS: duplicate keys rejected, quoted punctuation preserved.');
  const valid='🚀'.repeat(2000);
  await importBytes(JSON.stringify({...payload,comments:[{id:'one',text:valid}]}));
  get('preview').handlers.click();
  assert.equal(JSON.parse(get('draft').textContent).comments[0].text,valid);
  console.log('PASS: invalid bytes and lone surrogates refused, 2000 supplementary characters retained.');
  console.log('PASS: stale imports preserve newer imports and edits.');
}
importRaces().catch(error=>{console.error(error);process.exitCode=1;});
