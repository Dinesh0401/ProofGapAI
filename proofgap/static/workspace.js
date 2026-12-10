'use strict';
const workspace=document.querySelector('#workspace');
const output=document.querySelector('#workspace-result');
function node(tag,value,parent){const el=document.createElement(tag);el.textContent=value;parent.append(el);return el;}
workspace.addEventListener('submit',async e=>{
 e.preventDefault();const button=workspace.querySelector('button');button.disabled=true;output.replaceChildren();node('p','Executing isolated workflow…',output);
 try{
 const response=await fetch('/workspace/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({report:document.querySelector('#report').value,scenario:document.querySelector('#scenario').value,budget:Number(document.querySelector('#budget').value)})});
 if(!response.ok)throw Error('Execution failed');
 const data=await response.json();output.replaceChildren();
 const verdict=node('h2',data.assessment.decision,output);verdict.className='verdict '+data.assessment.decision.toLowerCase();
 node('p',data.claim,output);node('p','Task ID: '+data.task_id,output);
 node('h3','Adaptive verification',output);node('p','DA-CAV · '+data.planning.spent+' / '+data.planning.budget+' checks used',output);node('p','Probe order: '+(data.planning.attempted.join(' → ')||'No checks authorized by budget'),output);node('p','Unresolved: '+(data.assessment.unresolved.join(', ')||'None'),output);node('h3','Independent evidence',output);const list=node('ul','',output);
 for(const item of data.evidence)node('li',item.condition+' — '+item.source+' — '+(item.satisfied===true?'Supported':item.satisfied===false?'Contradicted':'Unknown'),list);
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
 node('p','Expected SHA-256: '+data.expected_digest,output);
 node('p','Temporary artifacts removed after inspection. Scripted worker, not an LLM.',output);
 const download=node('button','Download assurance report',output);download.addEventListener('click',()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='proofgap-'+data.task_id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
 }catch{output.replaceChildren();node('p','Execution unavailable. No assurance verdict.',output);}
 finally{button.disabled=false;}
});
