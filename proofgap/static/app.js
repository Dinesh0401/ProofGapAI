'use strict';
const form=document.querySelector('#lab');
const result=document.querySelector('#result');
form.addEventListener('submit',async event=>{
  event.preventDefault();
  const button=form.querySelector('button');
  button.disabled=true;
  result.textContent='Assessing simulation…';
  try{
    const data=new FormData(form);
    const conditions=['file','record'];
    const evidence=conditions.map(condition=>({condition,satisfied:JSON.parse(data.get(condition))}));
    const response=await fetch('/simulate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({conditions,evidence})});
    if(!response.ok)throw new Error('Assessment unavailable');
    const payload=await response.json();
    result.textContent='SIMULATION ONLY\n'+JSON.stringify(payload.assessment,null,2);
  }catch(error){result.textContent='Assessment unavailable. No verification conclusion.';}
  finally{button.disabled=false;}
});