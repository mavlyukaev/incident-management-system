const tabs = document.querySelectorAll('[data-tab]');
tabs.forEach(b => b.onclick = () => {
  document.querySelectorAll('.tab').forEach(t => t.hidden = t.id !== b.dataset.tab);
  tabs.forEach(t => t.classList.toggle('active',t===b));
});
tabs[0]?.click();

document.querySelectorAll('main form[method=post]').forEach(form=>{
  if(location.pathname==='/login')return;
  form.addEventListener('submit',async e=>{
    e.preventDefault();
    if(form.hasAttribute("aria-busy"))return;
    const data=new URLSearchParams(new FormData(form,e.submitter));
    const message=document.createElement('p');
    form.querySelector('[role=alert]')?.remove();
    form.setAttribute('aria-busy','true');
    try{
      const response=await fetch(form.action,{method:'POST',body:data,headers:{'X-Form':'1'}});
      if(response.ok){
        location.assign((await response.json()).next);
        return;
      }
      if(response.status===401){location.assign('/login');return;}
      message.textContent=(await response.json()).detail;
      if(response.status===409){
        const refresh=document.createElement('a');
        refresh.href=location.href;
        refresh.textContent=' Обновить данные';
        message.append(refresh);
      }
    }catch{message.textContent='Ответ не получен. Проверьте состояние карточки перед повтором.';}
    form.removeAttribute('aria-busy');
    message.className='late';message.setAttribute('role','alert');form.append(message);
  });
});

if(document.body.dataset.preview){
  let dirty=false, version;
  document.addEventListener('input',()=>dirty=true);
  setInterval(async()=>{
    if(dirty||document.querySelector('dialog[open]'))return;
    try{
      const response=await fetch('/preview/version',{cache:'no-store'});
      if(!response.ok)return;
      const next=await response.json();
      if(version&&next!==version&&!dirty)location.reload();
      version=next;
    }catch{}
  },2000);
}
if (matchMedia('(min-width:861px)').matches) document.querySelector('.filter-box')?.setAttribute('open','');
