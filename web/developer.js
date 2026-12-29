import {api,escape as esc,hero,html,notify,problem} from './common.js';
import {alertCard,watchAlerts} from './bell.js';

const byId=id=>document.getElementById(id);
const root=byId('app');
const words=id=>byId(id).value.split('\n').map(s=>s.trim()).filter(Boolean);
const ready=api('/reader/session','POST').then(()=>watchAlerts()).catch(problem);
const protections={isolated:'выбор предложения',guarded:'пересказ с проверками',local:'только локальные правила'};

async function show(){
  const cfg=await api('/dev/config');
  const registry=cfg.hooks.map(h=>html`<li>${h.stage} · ${h.name}</li>`).join('');
  root.innerHTML=hero('Для разработчиков','Движок — '+cfg.engine+'. Обработка — '+protections[cfg.protection]+'.')+
    `<section class="dev-card">
      <h2>Команды ленты</h2>
      <p>Одна команда в строке. Перед применением проверьте, как изменятся настройки.</p>
      <textarea id="code" rows="5" aria-label="Программа" spellcheck="false" placeholder="/mode minimal&#10;/topic Наука&#10;/protect isolated"></textarea>
      <div class="chips"><button class="outline" id="dry">Проверить</button>
      <button class="primary" id="apply" disabled>Применить</button></div>
      <output id="result"></output>
      <details><summary>Справочник команд</summary><pre>${Object.entries(cfg.commands).map(([k,v])=>'/'+k+'  '+esc(v)).join('\n')}</pre></details>
      <details><summary>Условные правила · ${cfg.options.rules.length}</summary><pre>${cfg.options.rules.map(r=>'/when '+esc(r.field)+' '+esc(r.op)+' '+esc(JSON.stringify(r.value))+' then '+esc(r.effect)).join('\n')||'Правил пока нет.'}</pre></details>
    </section>
    <section class="dev-card">
      <h2>Промпт и правила отбора</h2>
      <p>Дополнение получает только настроенная модель OpenAI или Ollama. Оно передаётся в системном сообщении, отдельно от материала. Не вставляйте секреты или непроверенный текст.</p>
      <details><summary>Основной системный промпт</summary><pre>${esc(cfg.base)}</pre></details>
      <label>Дополнительные инструкции<textarea rows="4" id="prompt" maxlength="6000"
        placeholder="Например, сохраняй название ведомства и даты.">${esc(cfg.options.prompt)}</textarea></label>
      <div class="fields">
        <label>Исключать по словам<textarea rows="3" id="blocked" placeholder="По одному выражению в строке">${esc(cfg.options.blocked.join('\n'))}</textarea></label>
        <label>Поднять приоритет<textarea rows="3" id="boost" placeholder="По одному выражению в строке">${esc(cfg.options.boost.join('\n'))}</textarea></label>
      </div>
      <button id="options" class="primary">Сохранить правила</button>
    </section>
    <section class="dev-card">
      <h2>Красный колокольчик</h2>
      <p>Только для непосредственной угрозы. Сверьте факт, место и время с двумя независимыми официальными сообщениями. Уведомления пройдут даже при включённой тишине.</p>
      <div id="review"></div>
      <button class="outline" id="refresh">Обновить список</button>
    </section>
    <section class="dev-card">
      <h2>Подключённые расширения</h2>
      ${registry?`<ul>${registry}</ul>`:'<p>Пока нет расширений. Их адреса задаются в файле конфигурации узла.</p>'}
      <div class="chips"><a href="/docs">Методы API</a> · <a href="/protocol">Контракты</a> · <a href="/extensions/protocol">Схемы расширений</a></div>
    </section>`;
  byId('options').onclick=async()=>{
    try{
      await api('/dev/config','PUT',{rules:cfg.options.rules,prompt:byId('prompt').value,blocked:words('blocked'),boost:words('boost')});
      notify('Правила сохранены для новых материалов.');
    }catch(error){problem(error);}
  };
  byId('code').oninput=()=>{byId('apply').disabled=true;byId('result').textContent='';};
  async function run(apply){
    const program=byId('code').value;
    byId('apply').disabled=true;
    try{
      const answer=await api('/dev/commands','POST',{program,apply});
      if(apply){await show();notify('Изменения применены.');return;}
      if(program!==byId('code').value)return;
      const p=answer.preferences;
      byId('result').textContent=`Проверено. Режим — ${p.mode}. Тем — ${p.profile.interests.length}, ссылок — ${p.sources.length}. Обработка — ${protections[p.protection]}.`;
      byId('apply').disabled=false;
    }catch(error){byId('result').textContent=error.message;}
  }
  byId('dry').onclick=()=>run(false);
  byId('apply').onclick=()=>run(true);
  byId('refresh').onclick=()=>review().catch(problem);
  byId('review').onclick=async e=>{
    const button=e.target.closest('button');
    if(!button)return;
    const id=button.dataset.id;
    const confirming=button.dataset.act==='confirm';
    if(confirming&&!byId('checked-'+id).checked){
      notify('Нужно подтвердить сверку обоих источников.');return;
    }
    try{
      if(confirming)await api('/dev/alerts/'+id+'/confirm','POST',{checked_both_sources:true});
      else await api('/dev/alerts/'+id,'DELETE');
      await review();notify(confirming?'Оповещение опубликовано.':'Оповещение снято.');
    }catch(error){problem(error);}
  };
  await review();
}
async function review(){
  const items=await api('/dev/alerts');
  byId('review').innerHTML=`<h3>Ожидают проверки</h3>
    ${items.pending.map(row=>alertCard(row)+`<label>
    <input type="checkbox" id="checked-${row.id}">Я сверил оба источника. Угроза подтверждена и актуальна.</label>
    <div class="chips"><button data-act="confirm" data-id="${row.id}" class="outline">Опубликовать оповещение</button>
    <button class="plain" data-id="${row.id}">Отклонить</button></div>`).join('')||'<p>Новых заявок нет.</p>'}
    <h3>Действуют сейчас</h3>
    ${items.active.map(row=>alertCard(row)+`<button class="plain danger" data-id="${row.id}">Отозвать оповещение</button>`).join('')||'<p>Действующих оповещений нет.</p>'}`;
}
byId('continue').onclick=async()=>{
  try{
    await ready;
    await api('/reader/developer/confirm','POST');
    await show();
  }catch(error){problem(error);}
};
