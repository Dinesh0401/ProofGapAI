'use strict';
window.addEventListener('proofgap:assessment',event=>{
  document.querySelector('#evidence-graph')?.remove();
  const section=document.createElement('section');
  section.id='evidence-graph';
  const title=document.createElement('h2');
  title.textContent='Simulated claim evidence graph';
  section.append(title);
  const list=document.createElement('ul');
  for(const [key,label] of [['supported','supports'],['contradicted','contradicts'],['unresolved','unresolved']]){
    for(const condition of event.detail.assessment[key]){
      const item=document.createElement('li');
      item.textContent='Simulated evidence → '+label+' → '+condition+' → claim';
      list.append(item);
    }
  }
  section.append(list);
  document.querySelector('main').append(section);
});
