import {api,escape as esc,icon} from './common.js';

const categories={fire:'Пожар',disaster:'Стихийное бедствие',evacuation:'Эвакуация',public_danger:'Угроза безопасности'};
export function alertCard(row){
  const exp=new Date(row.expires_at).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'});
  return `<section class="alert-item">
    <strong>${categories[row.category]} · ${esc(row.area)}</strong>
    <p>${esc(row.fact)}</p>
    <small>Действует до ${esc(exp)}${row.confirmed_by==='provider'?' · Подтверждено поставщиком':row.confirmed_by?' · Проверено оператором':''}</small>
    <div class="article-links">
    ${[row.primary,row.corroboration].map(url=>`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(new URL(url).hostname)}${icon('out',16)}</a>`).join('')}
    </div></section>`;
}
export function watchAlerts(){
  let last='',previous=[],pending=false;
  const panel=document.querySelector('#alerts');
  async function check(){
    if(pending)return;
    pending=true;
    let offline=false;
    try{
      previous=(await api('/reader/alerts')).alerts;
    }catch{offline=true;}
    finally{pending=false;}
    const active=previous.filter(a=>Date.parse(a.expires_at)>Date.now());
    const key=active.map(a=>a.id).join('-')+(offline?'offline':'');
    if(key===last)return;
    last=key;
    panel.classList.toggle('offline',offline&&!active.length);
    panel.innerHTML=active.length?`<div class="wrap"><details open>
      <summary>${icon('bell',22)}Срочные оповещения · ${active.length}${icon('down',16)}</summary>
      ${active.map(alertCard).join('')}</details></div>`:'';
    if(offline)panel.insertAdjacentHTML('beforeend','<div class="wrap">Нет связи с узлом. Оповещения могут быть устаревшими.</div>');
  }
  check();
  setInterval(check,15000);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)check();});
}
