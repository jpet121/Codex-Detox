'use strict';
function buildReviewPayload(run, revision, findings, choices) {
  const items=findings.filter(f=>choices.get(f.id).selected).map(f=>({id:f.id,action:choices.get(f.id).action}));
  const comments=findings.filter(f=>choices.get(f.id).comment.trim()).map(f=>({id:f.id,text:choices.get(f.id).comment}));
  return {format:'codex-detox-review-v2',run,findings_revision:revision,purpose:'review-selection',approval:null,items,comments};
}
function hasFields(value,keys) {
  return value && Object.keys(value).sort().join('|')===keys;
}
function parseReviewPayload(data,run,revision,findings) {
  if(typeof data!=='object'||Array.isArray(data)||!hasFields(data,'approval|comments|findings_revision|format|items|purpose|run'))throw Error('Invalid fields');
  if(!Array.isArray(data.items)||!Array.isArray(data.comments))throw Error('Wrong run/revision or approval');
  const expected={format:'codex-detox-review-v2',run,findings_revision:revision,purpose:'review-selection',approval:null};
  for(const [key,value] of Object.entries(expected)){
    if(data[key]!==value)throw Error('Wrong run/revision or approval');
  }
  const byId=new Map(findings.map(f=>[f.id,f])), staged=new Map(findings.map(f=>[f.id,{selected:false,action:f.actions[0],comment:''}]));
  const selected=new Set(),noted=new Set();
  Array.from(data.items).forEach(item=>{
    if(!hasFields(item,'action|id')||!byId.has(item.id)||selected.has(item.id)||!byId.get(item.id).actions.includes(item.action))throw Error('Invalid selected action');
    selected.add(item.id);Object.assign(staged.get(item.id),{selected:true,action:item.action});
  });
  Array.from(data.comments).forEach(note=>{
    if(!hasFields(note,'id|text')||!byId.has(note.id)||noted.has(note.id)||typeof note.text!=='string'||!note.text.trim()||note.text.length>2000)throw Error('Invalid comment');
    noted.add(note.id);staged.get(note.id).comment=note.text;
  });
  return staged;
}
if(typeof module!=='undefined')module.exports={buildReviewPayload,parseReviewPayload};
if(typeof document!=='undefined'){
  const data=JSON.parse(document.getElementById('data').textContent),findings=data.findings;
  let choices=new Map(findings.map(f=>[f.id,{selected:false,action:f.actions[0],comment:''}]));
  const $=id=>document.getElementById(id);
  const node=(tag,text,attrs={})=>{const e=document.createElement(tag);if(text!==null)e.textContent=text;for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);return e;};
  const visible=()=>findings.filter(f=>($('area').value==='All areas'||f.area===$('area').value)&&($('folder').value==='All folders'||f.folder===$('folder').value));
  const payload=()=>buildReviewPayload(data.run,data.revision,findings,choices);
  function counts(){const p=payload();$('count').textContent=p.items.length+' selected; '+p.comments.length+' comments';$('export').disabled=$('preview').disabled=!(p.items.length||p.comments.length);$('visible').textContent=visible().length+' of '+findings.length+' visible';}
  function render(){
    $('cards').replaceChildren();
    for(const f of visible()){
      const c=choices.get(f.id), card=node('article'),check=node('input',null,{type:'checkbox',id:'choose-'+f.id,'aria-label':'Select '+f.title});
      check.checked=c.selected;check.addEventListener('change',()=>{c.selected=check.checked;counts();});
      card.append(check,node('label',f.title,{for:check.id}),node('p',f.area+' · '+f.folder,{class:'small'}),node('p',f.detail));
      const select=node('select',null,{id:'action-'+f.id});for(const a of f.actions)select.append(node('option',a));select.value=c.action;
      select.addEventListener('change',()=>{c.action=select.value;});
      const note=node('textarea',null,{id:'note-'+f.id,maxlength:'2000'});note.value=c.comment;note.addEventListener('input',()=>{c.comment=note.value;counts();});
      const details=node('details');details.append(node('summary','Evidence and target'),node('pre',JSON.stringify({source:f.source,origin:f.origin,observed_at:f.observed_at,coverage:f.coverage},null,2)));
      card.append(node('label','Review action',{for:select.id}),select,node('label','Comment for Codex',{for:note.id}),note,details);$('cards').append(card);
    }counts();
  }
  for(const key of ['area','folder']){for(const value of new Set(findings.map(f=>f[key])))$(key).append(node('option',value));$(key).addEventListener('change',render);}
  for(const [id,rows,value] of [['select-visible',visible,true],['clear-visible',visible,false],['select-all',()=>findings,true],['clear-all',()=>findings,false]])$(id).addEventListener('click',()=>{for(const f of rows())choices.get(f.id).selected=value;render();});
  $('run').textContent='Run '+data.run;
  $('preview').addEventListener('click',()=>{$('draft').textContent=JSON.stringify(payload(),null,2);$('dialog').showModal();});
  $('close').addEventListener('click',()=>{$('dialog').close();$('preview').focus();});
  $('export').addEventListener('click',()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(payload(),null,2)],{type:'application/json'}));const link=node('a');link.href=url;link.download='codex-detox-'+data.run+'-review.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),5000);$('status').textContent='Exported selected actions and all comments. Return this file to Codex.';});
  $('import').addEventListener('change',async event=>{try{const file=event.target.files[0];if(!file)return;if(file.size>1048576)throw Error('File exceeds 1 MiB');const staged=parseReviewPayload(JSON.parse(await file.text()),data.run,data.revision,findings);choices=staged;render();$('status').textContent='Restored selected actions and all comments. Unchecked actions reset to defaults.';}catch(error){$('status').textContent='Import stopped: '+error.message+'. Existing choices preserved.';}event.target.value='';});
  render();
}
