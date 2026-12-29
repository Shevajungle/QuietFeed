import {api,escape as esc,html,icon} from './common.js';

const labels={
  accepted:'Принято в очередь',rejected:'Скрыто фильтром',duplicate:'Повтор',
  quarantined:'На проверке',deferred:'Не вошло в выпуск',published:'В выпуске'
};

export const why = id => `<details data-trace="${esc(id)}" class="why">
  <summary>Почему эта карточка? ${icon('down',16)}</summary>
  <div aria-live="polite"></div></details>`;

export const historyPanel = (technical=false) => `
  <details class="personal history" data-log="${technical?'tech':'reader'}">
    <summary>${icon('eye',18)}Как сработали правила ${icon('down',16)}</summary>
    <p>До 24 последних решений за 48 часов. Для поиска вставьте точную ссылку публикации.
      Сайт не откроется. Тексты скрытых новостей здесь не сохраняются.</p>
    <form class="lookup"><label>Ссылка публикации<input type="url" required autocomplete="off"
      maxlength="2083" placeholder="https://example.org/article" name="url"></label>
      <button class="outline">Найти решение</button>
      <button type="reset" class="plain">Последние решения</button></form>
    <div class="rows" aria-live="polite"></div>
  </details>`;

function explanation(row,technical){
  const steps=row.steps.map(step=>html`<li>${step.message}</li>`).join('');
  return `<ol class="reasons">${steps}</ol>
    <details ${technical?'open':''}><summary>Технические детали ${icon('down',14)}</summary>
      <pre>${esc(JSON.stringify(row,null,2))}</pre></details>`;
}

function heading(row){
  const date=new Date(row.changed).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',second:'2-digit'});
  return html`<strong>${labels[row.outcome]}</strong> ${row.source} · ${date} · №${row.decision_id.slice(0,6)}`;
}

async function journal(panel,url){
  const output=panel.querySelector('.rows');
  const current=String(Number(output.dataset.load||0)+1);
  output.dataset.load=current;
  output.textContent='Проверяем решения…';
  try{
    const result=url?await api('/reader/decisions/lookup','POST',{source_url:url}):await api('/reader/decisions');
    if(current!==output.dataset.load)return;
    output.innerHTML=result.decisions.map(row=>`<details class="entry" ${url?'open':''}>
      <summary>${heading(row)} ${icon('down',14)}</summary>
      ${explanation(row,panel.dataset.log==='tech')}</details>`).join('')||
      '<p>Нет сохранённых решений. Проверьте ссылку и срок хранения.</p>';
  }catch(error){if(current===output.dataset.load)output.textContent=error.message;}
}

export function watchDecisions(){
  document.addEventListener('toggle',async event=>{
    const panel=event.target;
    if(!panel.open)return;
    if(panel.matches('details[data-log]')){
      if(!panel.querySelector('.rows').dataset.load)await journal(panel);
      return;
    }
    if(!panel.matches('details[data-trace]'))return;
    const target=panel.querySelector('div');
    if(target.childElementCount)return;
    try{
      const data=await api('/reader/decisions/'+encodeURIComponent(panel.dataset.trace));
      target.innerHTML=`<div class="origin">${heading(data)}</div>${explanation(data,false)}`;
    }catch(error){target.textContent=error.message;}
  },true);
  document.addEventListener('submit',event=>{
    if(!event.target.matches('.lookup'))return;
    event.preventDefault();
    const url=new FormData(event.target).get('url');
    event.target.elements.url.value='';
    journal(event.target.closest('[data-log]'),url);
  });
  document.addEventListener('reset',event=>{
    if(event.target.matches('.lookup'))journal(event.target.closest('[data-log]'));
  });
}
