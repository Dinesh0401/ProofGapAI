'use strict';
const workspace=document.querySelector('#workspace');
const output=document.querySelector('#workspace-result');
function node(tag,value,parent){const el=document.createElement(tag);el.textContent=value;parent.append(el);return el;}
function coreState(state,label,description,symbol){
 document.querySelector('#machine').dataset.state=state;
 document.querySelector('#core-status').textContent=label;
 document.querySelector('#core-description').textContent=description;
 document.querySelector('#core-symbol').textContent=symbol;
}
workspace.addEventListener('submit',async e=>{
 e.preventDefault();coreState('running','Checking evidence','Executing the local workflow and inspecting evidence…','◇');const button=workspace.querySelector('button');button.disabled=true;output.replaceChildren();node('p','Executing isolated workflow…',output);
 try{
 const response=await fetch('/workspace/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({report:document.querySelector('#report').value,scenario:document.querySelector('#scenario').value,budget:Number(document.querySelector('#budget').value)})});
 if(!response.ok)throw Error('Execution failed');
 const data=await response.json();output.replaceChildren();const state=data.assessment.decision.toLowerCase();coreState(state,data.assessment.decision,({verified:'Both required conditions supported.',disproved:'Contradictory evidence found.',unknown:'Evidence is insufficient.'})[state],({verified:'✓',disproved:'×',unknown:'?'})[state]);
 const verdict=node('h2',data.assessment.decision,output);verdict.className='verdict '+data.assessment.decision.toLowerCase();
 node('p',({VERIFIED:'Both required checks confirmed the report was saved correctly.',DISPROVED:'We found evidence that the task did not happen as claimed.',UNKNOWN:'There is not enough evidence to confirm the task. Do not assume success.'})[data.assessment.decision],output).className='plain-verdict';
 node('p',data.claim,output);node('p','Task ID: '+data.task_id,output);
 const technical=node('details','',output);node('summary','Technical verification details',technical);node('h3','Adaptive verification',technical);node('p','DA-CAV · '+data.planning.spent+' / '+data.planning.budget+' checks used',technical);node('p','Probe order: '+(data.planning.attempted.join(' → ')||'No checks authorized by budget'),technical);node('p','Unresolved: '+(data.assessment.unresolved.join(', ')||'None'),technical);node('h3','What we checked',output);const list=node('ul','',output);
 for(const item of data.evidence)node('li',(item.condition==='file-created'?'Report file':'Saved database record')+' — '+(item.satisfied===true?'Supported':item.satisfied===false?'Contradicted':'Unknown'),list);
 node('h3','Claim–evidence graph',output);
 const graph=node('div','',output);graph.className='claim-graph';
 node('div','Report delivery claim',graph).className='graph-root';
 const branches=node('div','',graph);branches.className='graph-branches';
 for(const condition of ['file-created','record-saved']){
 const state=data.assessment.supported.includes(condition)?'verified':data.assessment.contradicted.includes(condition)?'disproved':'unknown';
 const branch=node('div','',branches);branch.className='graph-branch '+state;
 node('strong',condition,branch);node('small',state==='verified'?'Supported':state==='disproved'?'Contradicted':'Unresolved',branch);
 }
 node('div',data.assessment.decision,graph).className='graph-root '+data.assessment.decision.toLowerCase();
 node('h3','Execution timeline',output);const steps=node('ol','',output);for(const step of data.timeline)node('li',step,steps);
 node('p','Expected SHA-256: '+data.expected_digest,technical);
 node('p','Temporary artifacts removed after inspection. Scripted worker, not an LLM.',output);
 const download=node('button','Download assurance report',output);download.addEventListener('click',()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='proofgap-'+data.task_id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
 }catch{coreState('unknown','Unavailable','No verification conclusion.','?');output.replaceChildren();node('p','Execution unavailable. No assurance verdict.',output);}
 finally{button.disabled=false;}
});
