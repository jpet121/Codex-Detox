'use strict';
function buildReviewPayload(run, revision, rows, choices) {
  const items=[], comments=[];
  for(const {id} of rows) {
    const c=choices.get(id);
    if(c?.selected) items.push({id,action:c.action});
    if(c?.comment?.trim()) comments.push({id,text:c.comment});
  }
  const result={format:'codex-detox-review-v2',purpose:'review-selection',approval:null,run,findings_revision:revision,items,comments};
  parseReviewPayload(result,run,revision,rows);
  return result;
}
function parseReviewPayload(data,run,revision,rows) {
  function requireValid(ok){if(!ok)throw Error('Check the run, revision, choices and comments.');}
  function keys(o,s){requireValid(o && Object.keys(o).sort().join(' ')===s);}
  keys(data,'approval comments findings_revision format items purpose run');
  requireValid(data.run===run && data.findings_revision===revision && data.approval===null && data.format==='codex-detox-review-v2' && data.purpose==='review-selection');
  const allowed=new Map(rows.map(x=>[x.id,x.actions]));
  const result=new Map(rows.map(x=>[x.id,{action:x.actions[0],selected:false,comment:''}]));
  for(const entries of [data.items,data.comments]){
    const seen=new Set();
    requireValid(Array.isArray(entries));
    for(const entry of entries){
      const {id,action,text}=entry;
      requireValid(allowed.has(id)&&!seen.has(id));seen.add(id);
      if(entries===data.items){
        keys(entry,'action id');requireValid(allowed.get(id).includes(action));
        Object.assign(result.get(id),{selected:true,action});
      }else{
        keys(entry,'id text');requireValid(typeof text==='string'&&text.trim()&&text.length<=2000);
        result.get(id).comment=text;
      }
    }
  }
  return result;
}
if(typeof module!=='undefined')module.exports={buildReviewPayload,parseReviewPayload};
if(typeof document!=='undefined'){
  const el=id=>document.getElementById(id);
  const {run,revision,items}=JSON.parse(el('data').textContent);
  const controls=new Map();
  items.forEach((row,i)=>{
    const card=document.createElement('section');
    card.innerHTML='<h2></h2><p></p><small></small><div><label><input type="checkbox"> Select</label> <select aria-label="Action"></select></div><label>Comment<textarea maxlength="2000"></textarea></label>';
    const get=s=>card.querySelector(s);
    get('h2').textContent=(i+1)+'. '+row.area+' · '+row.title;
    get('p').textContent=row.detail;
    get('small').textContent=[row.source,row.origin,row.observed_at,row.coverage].join(' • ');
    for(const action of row.actions)get('select').add(new Option(action,action));
    controls.set(row.id,[get('input'),get('select'),get('textarea')]);el('rows').append(card);
  });
  const tools=document.createElement('nav');
  tools.innerHTML='<label>Area <select id="area"></select></label> <label>Folder <select id="folder"></select></label><div><button id="select-visible">Select visible</button> <button id="clear-visible">Clear visible</button> <button id="select-all">Select all</button> <button id="clear-all">Clear all</button></div><output id="count"></output> <button id="preview">Preview review</button><dialog aria-label="Review draft" id="dialog"><pre id="draft"></pre><button id="close">Back to findings</button></dialog>';
  el('rows').before(tools);
  for(const key of ['area','folder']){
    const menu=el(key);
    menu.add(new Option('All '+key+'s',''));
    for(const value of new Set(items.map(row=>row[key])))menu.add(new Option(value,value));
    menu.onchange=()=>refresh();
  }
  function refresh(mode){
    let visible=0,selected=0,notes=0;
    for(const row of items){
      const [box,action,comment]=controls.get(row.id);
      const show=['area','folder'].every(k=>!el(k).value||row[k]===el(k).value);
      box.closest('section').hidden=!show;
      if(mode && (show||mode.endsWith('all')))box.checked=mode.startsWith('select');
      visible+=Number(show);selected+=Number(box.checked);notes+=Number(!!comment.value.trim());
    }
    el('count').textContent=visible+' visible · '+selected+' selected · '+notes+' comments';
    el('export').disabled=el('preview').disabled=!(selected||notes);
  }
  for(const id of ['select-visible','clear-visible','select-all','clear-all'])el(id).onclick=()=>refresh(id);
  el('rows').oninput=()=>refresh();
  refresh();
  function collect(){
    const state=new Map();
    controls.forEach(([box,action,note],id)=>state.set(id,{selected:box.checked,action:action.value,comment:note.value}));
    return buildReviewPayload(run,revision,items,state);
  }
  el('preview').onclick=()=>{
    el('draft').textContent=JSON.stringify(collect(),null,2);
    el('dialog').showModal();
  };
  el('close').onclick=()=>el('dialog').close();
  el('export').onclick=()=>{
    const data=collect();
    if(new Blob([JSON.stringify(data)]).size>1048576){el('notice').textContent='Split the review into smaller exports.';return;}
    const a=document.createElement('a');a.download='review-'+run+'.json';
    a.href=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  };
  el('import').onchange=async e=>{
    try{
      const f=e.target.files[0];if(f.size>1048576)throw Error('Review exceeds one MiB.');
      const choices=parseReviewPayload(JSON.parse(await f.text()),run,revision,items);
      choices.forEach((c,id)=>{const [b,a,t]=controls.get(id);b.checked=c.selected;a.value=c.action;t.value=c.comment;});
      refresh();el('notice').textContent='Imported. Unchecked actions reset to their defaults. All comments are retained.';
    }catch(error){el('notice').textContent=error.message;}
  };
}
