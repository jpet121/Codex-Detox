'use strict';
// Match Python str.strip and len for Unicode comments.
const hasComment=text=>/[^\p{White_Space}\u001c-\u001f]/u.test(text);
const commentLimit=2000;
function buildReviewPayload(run, revision, findings, choices) {
  const items=findings.filter(f=>choices.get(f.id).selected).map(f=>({id:f.id,action:choices.get(f.id).action}));
  const comments=findings.filter(f=>hasComment(choices.get(f.id).comment)).map(f=>({id:f.id,text:choices.get(f.id).comment}));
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
    if(!hasFields(note,'id|text')||!byId.has(note.id)||noted.has(note.id)||typeof note.text!=='string'||/[\uD800-\uDFFF]/u.test(note.text)||!hasComment(note.text)||Array.from(note.text).length>commentLimit)throw Error('Invalid comment');
    noted.add(note.id);staged.get(note.id).comment=note.text;
  });
  return staged;
}
function importReview(text,run,revision,findings){
  const data=JSON.parse(text);
  const staged=parseReviewPayload(data,run,revision,findings);
  // JSON.parse collapses duplicate keys. Count object members outside strings
  // against the validated seven-field envelope and two-field child objects.
  let fields=0, quoted=false;
  for(let i=0;i<text.length;i++){
    const c=text[i];
    if(quoted && c==='\\') i++;
    else if(c==='"') quoted=!quoted;
    else if(!quoted && c===':') fields++;
  }
  if(fields!==7+2*(data.items.length+data.comments.length))throw Error('Duplicate JSON field');
  return staged;
}
const reviewLimit=1048576;
function reviewBlob(data){
  const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'});
  if(blob.size>reviewLimit)throw Error('Review exceeds 1 MiB. Copy the full preview into a private file before shortening comments. Your choices are unchanged.');
  return blob;
}
if(typeof module!=='undefined')module.exports={buildReviewPayload,parseReviewPayload,reviewBlob};
if(typeof document!=='undefined'){
  const data=JSON.parse(document.getElementById('data').textContent),findings=data.findings;
  let revision=0, latestImport=0;
  let choices=new Map(findings.map(f=>[f.id,{selected:false,action:f.actions[0],comment:''}]));
  const $=id=>document.getElementById(id);
  const node=(tag,text,attrs={})=>{const e=document.createElement(tag);if(text!==null)e.textContent=text;for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);return e;};
  const visible=()=>findings.filter(f=>($('area').value==='All areas'||f.area===$('area').value)&&($('folder').selectedIndex===0||f.folder===$('folder').value));
  const payload=()=>buildReviewPayload(data.run,data.revision,findings,choices);
  let selected=0,commented=0;
  function edited(){
    revision++;
    $('status').textContent='';
  }
  function counts(){
    $('count').textContent=selected+' selected; '+commented+(commented===1?' comment':' comments');
    $('export').disabled=$('preview').disabled=!(selected||commented);
  }
  function render(){
    selected=commented=0;
    for(const choice of choices.values()){
      selected+=Number(choice.selected);
      commented+=Number(hasComment(choice.comment));
    }
    const shown=visible();
    $('visible').textContent=shown.length+' of '+findings.length+' visible';
    $('cards').replaceChildren();
    for(const f of shown){
      const c=choices.get(f.id), card=node('article'),check=node('input',null,{type:'checkbox',id:'choose-'+f.id,'aria-label':'Select '+f.title});
      check.checked=c.selected;check.addEventListener('change',()=>{edited();selected+=Number(check.checked)-Number(c.selected);c.selected=check.checked;counts();});
      card.append(check,node('label',f.title,{for:check.id}),node('p',f.area+' · '+f.folder,{class:'small'}),node('p',f.detail,{class:'detail'}));
      const select=node('select',null,{id:'action-'+f.id,'aria-label':'Review action for '+f.title+' in '+f.folder});for(const a of f.actions)select.append(node('option',a));select.value=c.action;
      select.addEventListener('change',()=>{edited();c.action=select.value;});
      const note=node('textarea',null,{id:'note-'+f.id,'aria-label':'Comment for Codex on '+f.title+' in '+f.folder});
      note.value=c.comment;
      note.addEventListener('input',()=>{
        edited();
        const points=Array.from(note.value);
        if(points.length>commentLimit){
          note.value=points.slice(0,commentLimit).join('');
          $('status').textContent='Comment limited to 2,000 characters.';
        }
        commented+=Number(hasComment(note.value))-Number(hasComment(c.comment));
        c.comment=note.value;
        counts();
      });
      const details=node('details');details.append(node('summary','Evidence and target'),node('pre',JSON.stringify({source:f.source,origin:f.origin,observed_at:f.observed_at,coverage:f.coverage},null,2)));
      card.append(node('label','Review action',{for:select.id}),select,node('label','Comment for Codex',{for:note.id}),note,details);$('cards').append(card);
    }counts();
  }
  for(const key of ['area','folder']){
    for(const value of new Set(findings.map(f=>f[key]))){
      const label=key==='folder'?'Folder: '+value:value;
      $(key).append(node('option',label,{value}));
    }
    $(key).addEventListener('change',render);
  }
  for(const [id,rows,value] of [['select-visible',visible,true],['clear-visible',visible,false],['select-all',()=>findings,true],['clear-all',()=>findings,false]])$(id).addEventListener('click',()=>{edited();for(const f of rows())choices.get(f.id).selected=value;render();});
  $('run').textContent='Run '+data.run;
  $('preview').addEventListener('click',()=>{$('draft').textContent=JSON.stringify(payload(),null,2);$('dialog').showModal();});
  $('close').addEventListener('click',()=>{$('dialog').close();$('preview').focus();});
  $('export').addEventListener('click',()=>{
    let blob;
    try{blob=reviewBlob(payload());}
    catch(error){$('status').textContent=error.message;return;}
    const url=URL.createObjectURL(blob),link=node('a');
    link.href=url;
    link.download='codex-detox-'+data.run+'-review.json';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(url),5000);
    $('status').textContent='Download requested. Return the saved review file to Codex.';
  });
  $('import').addEventListener('change',async event=>{
    const file=event.target.files[0];
    if(!file)return;
    event.target.value='';
    const ticket=++latestImport, before=revision;
    try{
      if(file.size>reviewLimit)throw Error('File exceeds 1 MiB');
      const bytes=await file.arrayBuffer();
      if(ticket!==latestImport)return;
      if(before!==revision)throw Error('Choices changed while reading the file');
      const text=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
      choices=importReview(text,data.run,data.revision,findings);
      render();
      $('status').textContent='Restored selected actions and all comments. Unchecked actions reset to defaults.';
    }catch(error){
      if(ticket===latestImport)$('status').textContent='Import stopped: '+error.message+'. Existing choices preserved.';
    }
  });
  render();
}
