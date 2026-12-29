import {api,escape as esc,html,icon,notify,problem} from './common.js';
import {checkedSize,recipe} from './commands.js';

const fields={
  'lab.enabled':'Экспериментальный фильтр','lab.importance':'Значимость','lab.urgent':'Повышенная значимость',
  'lab.framing':'Давление в тексте','lab.attributed':'Указание источника','lab.short':'Короткий текст, знаков',
  'profile.city':'Город','profile.profession':'Профессия','profile.interests':'Интересы',
  'profile.anxiety_threshold':'Порог фильтра','profile.timezone':'Часовой пояс',
  'profile.daily_limit':'Карточек в день','profile.evening_hour':'Час второго выпуска',
  mode:'Режим',sources:'Источники и закладки',protection:'Обработка новостей',min_impact:'Порог влияния',
  balance:'После тяжёлых тем',balance_after:'Сколько подряд',focus_topics:'Темы режима',
  weekly_day:'День недели',quiet_until:'Пауза до','developer.rules':'Условия',
  'developer.blocked':'Исключения','developer.boost':'Приоритеты','developer.prompt':'Промпт'
};
const names={
  'lab.enabled':{true:'Включён',false:'Выключен'},
  mode:{daily:'Обычный',minimal:'Минимализм',vacation:'Отпуск',focus:'Работа',family:'Семейный',weekly:'Раз в неделю',quiet:'Тишина',custom:'Свой режим'},
  protection:{local:'Только на устройстве',isolated:'Выбор цитаты',guarded:'Пересказ с проверками'},
  balance:{off:'Выключено',calm:'Спокойное',positive:'Позитивное',constructive:'Практическая помощь',mixed:'Любое подходящее'},
  weekly_day:['Пн','Вт','Ср','Чт','Пт','Сб','Вс']
};
function describe(field,value){
  if(value===null||value===''||(Array.isArray(value)&&value.length===0))return 'Нет';
  if(names[field])return names[field][value]??String(value);
  if(field==='sources')return value.map(s=>`${s.name} · ${s.kind} · ${s.enabled?'вкл':'выкл'}${s.favorite?' ★':''}${s.adapter?' · '+s.adapter:''}\n${s.url}`).join('\n\n');
  if(Array.isArray(value))return value.map(x=>typeof x==='string'?x:JSON.stringify(x)).join('\n');
  return String(value);
}

function changes(plan){
  return plan.changes.map(({field,before,after})=>html`<div class="change">
    <h3>${fields[field]||field}</h3>
    <div><small>Сейчас</small>${describe(field,before)}</div>
    <div><small>После применения</small>${describe(field,after)}</div></div>`).join('')+
    plan.warnings.map(note=>html`<p class="warnings">${note}</p>`).join('');
}

export async function mountLibrary(root,privileged,onApply){
  const path=privileged?'/dev/programs':'/reader/programs';
  const get=id=>root.querySelector('#'+id);
  root.innerHTML=`<h2>${privileged?'Команды и библиотека .qf':'Локальная библиотека'}</h2>
    <p>${privileged?'Программы разработчика хранятся отдельно. Здесь доступны условия и инструкции для модели.':'Эти программы меняют настройки чтения. Для команд с фильтрами и промптом нужен раздел разработчика.'}</p>
    <div class="templates" id="templates"></div>
    <div class="chips">
      <input hidden type="file" id="file" accept=".qf">
      <button class="outline" id="open">${icon('plus',16)}Открыть .qf</button>
      <button class="plain" id="current">Мои настройки в командах</button>
    </div>
    <label>Текст программы
      <textarea id="code" rows="5" spellcheck="false" placeholder="/mode minimal&#10;/limit 3"></textarea>
    </label>
    <small>UTF-8, до 64 КиБ. В тексте могут быть личные сведения, адреса и ключи в ссылках. Перед передачей файла удалите их.</small>
    <div class="chips">
      <button class="outline" id="dry">Проверить</button>
      <button class="plain" id="download" disabled>Скачать .qf</button>
    </div>
    <output id="result" aria-live="polite"></output>
    <div id="plan" hidden>
      <div id="diff"></div>
      <p>Текущий выпуск сохранится. Применение настроек не запускает сбор.</p>
      <label id="agree"><input type="checkbox" id="consent">Я проверил изменения и разрешаю их применить</label>
      <button class="primary" id="apply" disabled>Применить</button>
      <div class="save-template">
        <label>Название программы<input id="name" maxlength="60" placeholder="Например, выходные"></label>
        <button class="soft" id="save-template">Сохранить в библиотеку</button>
      </div>
      <small>Сохранение оставит текст на этом узле. Активные настройки не изменятся.</small>
    </div>`;

  let approved=null,revision=0,dirty=false;
  const editor=get('code'),upload=get('file'),status=get('result');
  function invalidate(){
    revision++;
    approved=null;
    get('plan').hidden=true;
    get('diff').replaceChildren();
    get('consent').checked=false;
    get('apply').disabled=true;
    get('download').disabled=true;
    status.textContent='';
  }
  editor.oninput=()=>{dirty=true;invalidate();};
  function load(program,name=''){
    checkedSize(program);
    if(dirty&&editor.value.trim()&&!window.confirm('Заменить несохранённый текст программы?'))return;
    invalidate();
    dirty=false;
    editor.value=program;
    get('name').value=name.slice(0,60);
    status.textContent='Текст загружен. Сначала проверьте команды. Настройки не изменились.';
    editor.focus();
  }
  async function refresh(){
    const list=await api(path);
    get('templates').innerHTML=list.templates.map((t,i)=>`<div class="template">
      <button class="plain" data-load="${i}">${icon(t.builtin?'book':'pencil',18)}
      <span>${esc(t.name)}<small>${t.builtin?'Пример':'Моя программа'}</small></span></button>
      ${t.builtin?'':`<button class="plain mini danger" aria-label="Удалить ${esc(t.name)}" data-remove="${i}">${icon('close',17)}</button>`}
    </div>`).join('');
    get('templates').onclick=async event=>{
      const button=event.target.closest('button');
      if(!button)return;
      try{
        const t=list.templates[Number(button.dataset.load??button.dataset.remove)];
        if(button.hasAttribute('data-load'))return load(t.program,t.builtin?t.name:'');
        if(!window.confirm('Удалить «'+t.name+'» из библиотеки? Активные настройки сохранятся.'))return;
        await api(path+'/'+encodeURIComponent(t.id),'DELETE');
        await refresh();
      }catch(error){problem(error);}
    };
  }
  get('current').onclick=async()=>{
    try{
      const state=await api('/reader/state');
      const options=privileged?(await api('/dev/config')).options:undefined;
      load(recipe(state.prefs,options));
    }catch(error){problem(error);}
  };
  get('open').onclick=()=>upload.click();
  upload.onchange=async()=>{
    const file=upload.files[0];
    if(!file)return;
    upload.value='';
    try{
      if(!/\.qf$/i.test(file.name))throw new Error('Выберите файл .qf.');
      if(file.size>65536)throw new Error('Файл больше 64 КиБ.');
      load(new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer()),file.name.slice(0,-3));
    }catch(error){invalidate();status.textContent=error instanceof TypeError?'Нужен текстовый файл в UTF-8.':error.message;}
  };
  get('dry').onclick=async()=>{
    invalidate();
    const id=revision,program=editor.value;
    status.textContent='Проверяем…';
    try{
      checkedSize(program,{review_id:'0'.repeat(32),consent:true});
      const plan=await api(path+'/preview','POST',{program});
      if(id!==revision||program!==editor.value)return;
      approved={program,review_id:plan.review_id};
      const ready=plan.changes.length>0;
      status.textContent=ready?'Проверено. Сравните изменения перед применением.':'Проверено. Настройки уже совпадают.';
      get('diff').innerHTML=changes(plan);
      get('agree').hidden=!ready;
      get('apply').hidden=!ready;
      get('plan').hidden=false;
      get('download').disabled=false;
    }catch(error){if(id===revision)status.textContent=error.message;}
  };
  get('consent').onchange=()=>{get('apply').disabled=!approved||!get('consent').checked;};
  get('apply').onclick=async()=>{
    if(!approved||approved.program!==editor.value||!get('consent').checked)return;
    const job=approved;
    get('apply').disabled=true;
    try{
      await api(path+'/apply','POST',{...job,consent:true});
      invalidate();
      await onApply();
    }catch(error){invalidate();status.textContent=error.message;}
  };
  get('save-template').onclick=async()=>{
    if(!approved||approved.program!==editor.value)return;
    const name=get('name').value.trim();
    if(!name)return notify('Укажите название для библиотеки.');
    try{
      await api(path,'POST',{name,program:checkedSize(approved.program,{name})});
      dirty=false;
      await refresh();
      notify('Программа сохранена. Настройки остались прежними.');
    }catch(error){problem(error);}
  };
  get('download').onclick=()=>{
    if(!approved||approved.program!==editor.value)return;
    const url=URL.createObjectURL(new Blob([editor.value],{type:'text/plain;charset=utf-8'}));
    const a=document.createElement('a');
    a.download='quietfeed.qf';a.href=url;a.click();
    setTimeout(()=>URL.revokeObjectURL(url),2000);
  };
  await refresh();
}
