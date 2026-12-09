'use strict';
window.addEventListener('proofgap:assessment',event=>{
  const old=document.querySelector('#download-report');
  if(old)old.remove();
  const button=document.createElement('button');
  button.id='download-report';
  button.type='button';
  button.textContent='Download simulation report';
  const report=JSON.stringify(event.detail,null,2);
  button.addEventListener('click',()=>{
    const url=URL.createObjectURL(new Blob([report],{type:'application/json'}));
    const a=document.createElement('a');
    a.href=url;a.download='proofgap-simulation.json';a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  document.querySelector('#result').after(button);
});
