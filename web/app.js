import {api, brand, escape as esc, hero, html, icon, notify, problem} from './common.js';
import {watchAlerts} from './bell.js';
import {checkedSize,recipe} from './commands.js';

import {historyPanel,watchDecisions,why} from './decisions.js';

watchDecisions();
const programs='<a href="/programs">'+icon('book',16)+'Программы .qf</a>';
const root=document.querySelector('#app');
const dialog=document.querySelector('#dialog');
const modes=[
  ['daily','sun','Обычный','Один или два выпуска, до 7 карточек за день.'],
  ['minimal','leaf','Минимализм','Один короткий выпуск, до 3 карточек.'],
  ['vacation','plane','Отпуск','До 2 карточек по выбранным темам.'],
  ['focus','briefcase','Работа','Профессия и выбранные рабочие темы.'],
  ['family','users','Семейный','Город, дети, образование и здоровье.'],
  ['weekly','calendar','Раз в неделю','Один выпуск в удобный день недели.'],
  ['quiet','moon','Тишина','Приостановить чтение и сбор новостей.'],
  ['custom','settings','Свой режим','Задайте объём, порог влияния и время.']
];
const docStatus={draft:'Проект',published:'Опубликован',adopted:'Принят',signed:'Подписан',
  unknown:'Статус неизвестен',in_force:'Вступил в силу',rejected:'Отклонён',repealed:'Утратил силу'};
const labels={urgency:'срочность',clickbait:'кликбейт',fear:'запугивание',pressure:'давление',opinion:'оценочное суждение'};
const days=['понедельник','вторник','среда','четверг','пятница','суббота','воскресенье'];
let data,draft,step=0,expanded=false,editing=false,peek=false,closed=false,saving=false,attempted=false;
let pollId;
const profile=()=>draft.profile;
const plural=(n,forms)=>forms[n%10===1 && n%100!==11?0:n%10>=2 && n%10<=4 && !(n%100>=12 && n%100<=14)?1:2];
const themes=n=>`${n} ${plural(n,['тема','темы','тем'])}`;
const opt=(values,current)=>values.map(([value,text])=>`<option value="${esc(value)}" ${value===current?'selected':''}>${esc(text)}</option>`).join('');
const btn=(action,text,cls='plain',extra='')=>`<button type="button" class="${cls}" data-action="${action}" ${extra}>${text}</button>`;
const addTitle=(label)=>html`aria-label="${label}" title="${label}"`;
const header=(right='')=>`<header><div class="wrap top">${brand}${right}</div></header>`;
const editable=()=>editing||!data.configured;
const sourceId=s=>draft.sources.findIndex(x=>x.url===s.url);
const activeFeeds=()=>draft.sources.filter(x=>x.kind!=='service'&&x.enabled);
const hasOutput=()=>Boolean(data.digest);
const prettyDate=day=>new Date(day+'T12:00:00').toLocaleDateString('ru-RU',{weekday:'long',day:'numeric',month:'long'});

function progress(){
  return `<nav class="steps" aria-label="Шаги настройки">${['Интересы','Источники','Режим'].map((title,i)=>
    `<button type="button" data-action="step" data-index="${i}" class="${step===i?'current':step>i?'done':''}"
    ${step===i?'aria-current="step"':''} ${!editing && i>step?'disabled':''}>
    <span>${step>i?icon('check',15):i+1}</span>${title}</button>`).join('<i></i>')}</nav>`;
}

function topicTile(name,art,on,action,index){
  return btn(action,`${icon(art,25)}<span>${esc(name)}</span><b>${icon(on?'check':'plus',17)}</b>`,
             'tile',`aria-pressed="${on}" data-index="${index}"`);
}
function interests(){
  let selected=profile().interests;
  const fixed=data.topics.map(([t])=>t);
  const own=selected.filter(name=>!fixed.includes(name));
  const options=data.topics.map(([topic,art],i)=> !expanded && i>=12 && !selected.includes(topic) ? '' :
    topicTile(topic,art,selected.includes(topic),'topic',i)).join('');
  return hero('Что вам интересно?','Выберите темы для своей ленты. Их всегда можно изменить.')+
  `<section aria-label="Темы" class="topics">${options}</section>
  <div class="options">
   ${btn('add-topic',icon('plus',18)+'Своя тема','soft')}
   ${btn('expand',(expanded?'Свернуть':'Ещё темы')+icon('down',16),expanded?'plain flip':'plain')}
  </div>
  ${own.length?`<div class="chips">${own.map(t=>btn('remove-topic',esc(t)+icon('close',16),'chip',
    `data-index="${selected.indexOf(t)}" ${addTitle('Убрать тему «'+t+'»')}`)).join('')}</div>`:''}
  <details class="personal" ${selected.includes('Мой город')?'open':''}>
    <summary>${icon('city',18)} Город и профессия <span>по желанию</span>${icon('down',17)}</summary>
    <div class="fields">${personInput('city','Ваш город','Например, Казань')}${personInput('profession','Профессия','Например, преподаватель')}</div>
  </details>`;
}
function personInput(key,name,hint){
  return html`<label>${name}<input name="${key}" autocomplete="off" placeholder="${hint}" maxlength="100"
              value="${profile()[key]==='—'?'':profile()[key]}"></label>`;
}
function sourceTile(source,index,custom){
  const n=sourceId(source),selected=draft.sources[n],on=!!selected?.enabled;
  const service=source.kind==='service';
  const address=new URL(source.url);
  const sub=source.adapter|| (service?address.host:source.kind==='document'?'Документы':address.host);
  return `<div class="source ${on?'selected':''}">
    ${btn('source',`<b>${on?icon('check',15):''}</b><span>${esc(source.name)}<small>${esc(sub)}</small></span>`,'source-click',
      `data-index="${index}" data-custom="${custom}" aria-pressed="${on}"`)}
    ${!service ? btn('favorite',icon('star',20),'favorite',
       `data-index="${index}" data-custom="${custom}" aria-pressed="${!!selected?.favorite}" ${addTitle(selected?.favorite?'Убрать из избранных':'Сделать избранным')}`):''}
    ${custom ? btn('change-source',icon('pencil',17),'plain mini',
       `data-index="${n}" ${addTitle('Изменить источник')}`):''}
    </div>`;
}
function sourceGroup(service){
  const selectedKind=x=>(x.kind==='service')===service;
  const rows=data.catalog.map((s,i)=>selectedKind(s)?sourceTile(s,i,false):'').join('')+
    draft.sources.map((s,i)=> selectedKind(s)&&!data.catalog.some(c=>c.url===s.url)?sourceTile(s,i,true):'').join('');
  return `<section class="group"><div class="group-head">
    <h2>${service?'Полезные сервисы':'Источники новостей'}</h2>
    ${btn(service?'add-service':'add-feed',icon('plus',17)+(service?'Свой сервис':'Свой источник'),'soft')}</div>
    ${service?'<p>Это закладки под выпуском. Открываются только по вашему нажатию.</p>':''}
    <div class="sources">${rows}</div></section>`;
}
function sources(){
  return hero('Откуда читать?','Отметьте источники. Звёздочка даёт любимым изданиям приоритет.')+
    sourceGroup(false)+sourceGroup(true);
}
function topicDialog(){
  modal('Своя тема',`<label>Что вы хотите добавить?<input name="theme" required maxlength="100" placeholder="Например, городские сады" autofocus></label>`,'Добавить',form=>{
    const topic=form.theme.trim();
    if(!topic)throw new Error('Введите название темы.');
    if(profile().interests.some(t=>t.toLowerCase()===topic.toLowerCase()))throw new Error('Эта тема уже выбрана.');
    if(profile().interests.length>=30)throw new Error('Можно выбрать до 30 тем.');
    profile().interests.push(topic);
    if(step===2&&['focus','vacation'].includes(draft.mode))draft.focus_topics.push(topic);
  });
}
function sourceDialog(service,index=-1){
  const old=draft.sources[index];
  const types=[['news','Новости и статьи'],['document','Официальные документы'],['service','Сервис или закладка']];
  const adapters=[['','Автоматически'],...data.adapters.map(t=>[t,t])];
  modal(old?'Изменить ссылку':service?'Свой сервис':'Свой источник',`
    <label>Ссылка<input name="url" required maxlength="2083" inputmode="url" autofocus
      value="${esc(old?.url)}" placeholder="https://"></label>
    <label>Название <small>по желанию</small><input name="name" maxlength="100"
      value="${esc(old?.name)}" placeholder="По умолчанию — имя сайта"></label>
    <label>Тип ссылки<select name="kind">${opt(types,old?.kind||(service?'service':'news'))}</select></label>
    ${data.adapters.length?`<label>Как читать источник<select name="adapter">${opt(adapters,old?.adapter||'')}</select></label>`:''}
    <p>Подойдёт RSS, Atom, JSON Feed или сайт с открытой лентой. Остальные ссылки можно добавить как сервис.</p>
    ${old?btn('delete-source','Удалить ссылку','plain danger',`data-index="${index}"`):''}`,
    old?'Сохранить':'Добавить',form=>{
      let url;
      try{ url=new URL(/^https?:\/\//i.test(form.url.trim())?form.url.trim():'https://'+form.url.trim()); }
      catch{throw new Error('Проверьте ссылку на сайт.');}
      if(!['http:','https:'].includes(url.protocol)||url.username||url.password||!url.hostname||
        (form.kind!=='service'&&url.port)||/^(?!https?:)[a-z]+:/i.test(form.url.trim()))
        throw new Error('Используйте обычный адрес HTTP или HTTPS без логина и пароля.');
      if(draft.sources.some((s,i)=>s.url===url.href&&i!==index))throw new Error('Такая ссылка уже добавлена.');
      if(!old&&draft.sources.length>=30)throw new Error('Можно сохранить до 30 адресов.');
      const catalog=data.catalog.find(x=>x.url===url.href);
      const entry={name:form.name.trim()||url.host,url:url.href,kind:form.kind,enabled:true,
                   adapter:form.kind==='service'?null:form.adapter||null,favorite:!!old?.favorite&&form.kind!=='service'};
      draft.sources[old?index:draft.sources.length]=catalog?{...catalog}:entry;
    });
}
function modal(title,content,verb,done){
  dialog.innerHTML=`<form><div class="group-head"><h2 id="modal-title">${esc(title)}</h2>
    ${btn('dismiss',icon('close'),'plain mini','aria-label="Закрыть"')}</div>
    ${content}<div id="modal-error" role="alert"></div><button class="primary">${verb}</button></form>`;
  dialog.querySelector('form').onsubmit=e=>{
    e.preventDefault();
    try {done(Object.fromEntries(new FormData(e.target)));dialog.close();render();}
    catch(error){dialog.querySelector('#modal-error').textContent=error.message;}
  };
  dialog.showModal();
}

const labThresholds={importance:'Значимость',urgent:'Повышенная значимость',framing:'Давление в тексте',attributed:'Указание источника',short:'Короткий текст, знаков'};
const labRoutes={
  priority:'Значимая тема. Сверьте факты с источником.',
  review:'Может не хватать контекста. Проверьте первоисточник.',
  context:'Тема для контекста. Факты не проверены.',
  optional:'Дополнительная тема. Факты не проверены.',
  skip:'Есть призыв к вовлечению, но сработало исключение. Проверьте источник.'
};
function labPanel(){
  const lab=draft.lab;
  if(!lab)return '';
  return `<details class="personal" id="lab">
    <summary>${icon('settings',19)}Фильтр без нейросетей <span>Эксперимент · ${lab.enabled?'Включён':'Выключен'}</span>${icon('down',17)}</summary>
    <div class="fields"><label>Экспериментальный фильтр<select name="lab_enabled">
      ${opt([['off','Выключен'],['on','Включён']],lab.enabled?'on':'off')}
    </select></label></div>
    <p>Русские словари помогают отличать важные темы от призывов поставить лайк. Фильтр может скрыть такой призыв и поставить значимую тему раньше при равном приоритете. Он ошибается и не проверяет факты. Причины видны в журнале решений.</p>
    <p>Этот этап работает на устройстве. Чтобы отключить модели и внешние фильтры на остальных этапах, выберите «Только алгоритм на устройстве» в разделе защиты.</p>
    <details id="lab-settings"><summary>Настроить пороги ${icon('down',17)}</summary>
      <p>Для первых четырёх признаков укажите число от 0 до 1. Чем ниже порог, тем чаще срабатывает признак. Короткий вопрос может потребовать дополнительного контекста.</p>
      <div class="fields">${Object.entries(labThresholds).map(([key,title])=>`<label>${title}
        <input type="number" required name="lab_${key}" value="${Number.isFinite(lab[key])?lab[key]:''}"
          ${key==='short'?'min="1" max="1600" step="1"':'min="0" max="1" step="any"'}></label>`).join('')}</div>
    </details>
  </details>`;
}
function rhythm(){
  const mode=draft.mode, p=profile();
  const cap=mode==='minimal'?3:mode==='vacation'?2:7;
  const count=Math.min(cap,p.daily_limit);
  const two=['daily','family','focus','custom'].includes(mode);
  const zone=Intl.supportedValuesOf?.('timeZone')??[];
  const zones=[...new Set([p.timezone,'UTC',...zone])].map(v=>[v,v.replaceAll('_',' ')]);
  const filter=['focus','vacation'].includes(mode);
  return hero('В каком ритме?','Выберите удобный режим. В любой день в ленте будет не больше семи карточек.')+
    `<div class="modes">${modes.map(([id,pic,title,hint])=>
       btn('mode',`${icon(pic,23)}<span>${title}<small>${hint}</small></span><b>${mode===id?icon('check',15):''}</b>`,
         'tile',`data-mode="${id}" aria-pressed="${mode===id}"`)).join('')}</div>
    <div class="panel">
    ${mode==='quiet'?`<label>Возобновить с <small>оставьте пустым для бессрочной паузы</small>
      <input type="date" name="quiet_until" min="${esc(data.date)}" value="${esc(draft.quiet_until)}"></label>`:`
    ${filter?`<h3>${mode==='focus'?'Рабочие темы':'Какие темы оставить?'}</h3>
      <div class="chips">${p.interests.map((v,i)=>btn('focus',esc(v),'chip',
        `data-index="${i}" aria-pressed="${draft.focus_topics.includes(v)}"`)).join('')}
        ${btn('add-topic',icon('plus',17)+'Своя тема','soft')}</div>
      ${mode==='focus'?personInput('profession','Профессия','Например, преподаватель'):''}`:''}
    <div class="fields">
    <label>Карточек ${mode==='weekly'?'за выпуск':'в день'}<select name="daily_limit">
      ${opt(Array.from({length:cap},(_,i)=>[i+1,'До '+(i+1)]),count)}</select></label>
    ${two?`<label>Выпуски<select name="evening_hour">
       ${opt([['','Один в день'],...Array.from({length:23},(_,i)=>[i+1,'Два · второй с '+(i+1)+':00'])],p.evening_hour??'')}</select></label>`:''}
    ${mode==='weekly'?`<label>День недели<select name="weekly_day">${opt(days.map((d,i)=>[i,d]),draft.weekly_day)}</select></label>`:''}
    ${mode==='custom'?`<label>Минимальное влияние<select name="min_impact">
       ${opt(Array.from({length:11},(_,i)=>[i,i===0?'Любое':i+' из 10']),draft.min_impact)}</select></label>`:''}
    <label>Часовой пояс<select name="timezone">${opt(zones,p.timezone)}</select></label>
    </div>`}</div>
    <details class="personal" id="balance">
      <summary>${icon('leaf',19)}Баланс выпуска <span>${draft.balance==='off'?'Выключен':'Включён'}</span>${icon('down',17)}</summary>
      <div class="fields">
        <label>После тяжёлых тем<select name="balance">
          ${opt([['off','Сохранить обычный порядок'],['calm','Спокойная тема'],['positive','Положительное событие'],['constructive','Практическая помощь'],['mixed','Любой из трёх вариантов']],draft.balance)}
        </select></label>
        <label>Как часто<select name="balance_after" ${draft.balance==='off'?'disabled':''}>
          ${opt([[1,'После одной тяжёлой темы'],[2,'После двух подряд'],[3,'После трёх подряд']],draft.balance_after)}
        </select></label>
      </div>
      <p>Меняется только порядок уже отобранных карточек. Если подойдёт цитата из источника, она появится ближе к тяжёлой теме. Если такой цитаты нет, ничего не добавится.</p>
      <p>Оценка по словам может ошибаться. Она не определяет ваше состояние. Срочные оповещения идут отдельно.</p>
    </details>
    ${labPanel()}
    <details class="personal" id="safety">
      <summary>${icon('shield',19)}Защита и фильтрация${icon('down',17)}</summary>
      <div class="fields"><label>Обработка новостей<select name="protection">
        ${opt([['isolated','Выбор готовой цитаты'],['local','Только алгоритм на устройстве'],['guarded','Пересказ с проверками']],draft.protection)}
      </select></label>
      <label>Порог для тревожных материалов<select name="anxiety_threshold">
      ${opt(Array.from({length:11},(_,i)=>[i,i+' из 10']),p.anxiety_threshold)}</select></label></div>
      <p>Чем выше порог, тем важнее должна быть новость с признаками давления, чтобы попасть в выпуск.</p>
      <p>В режиме цитат модель выбирает предложение, личный профиль остаётся на устройстве.
      Пересказ разрешает передачу профиля настроенному движку. Локальный алгоритм отключает сетевые фильтры и адаптеры.</p>
    </details>
    <details class="personal" id="bell-info">
      <summary>${icon('bell',19)}Красный колокольчик <span>${data.automatic_alerts?'Разрешена автоматическая подача':'Ручная проверка'}</span>${icon('down',17)}</summary>
      <p>Если подтверждена непосредственная угроза, сообщение со ссылками на два источника появится над лентой. Расписание, интересы, лимит карточек и режим тишины его не скроют.</p>
      <p>${data.automatic_alerts?
        'Внешней службе разрешено передавать проверенные оповещения. Приложение не отслеживает доступность этой службы.':
        'Автоматический канал не настроен. Здесь появятся только сообщения, проверенные и опубликованные вручную.'}
        Колокольчик работает на открытой странице. Сохраняйте доступ к официальным оповещениям.</p>
    </details>
    <p class="caption">${icon('lock',16)}${engineNote()}</p>`;
}
function engineNote(){
  if(draft.protection==='local')return 'Только локальная фильтрация. Ленты загружаются с выбранных сайтов.';
  const hookNote=data.hooks?' Включены внешние расширения.':'';
  if(data.engine==='rules')return 'Новости обрабатываются на этом устройстве.'+hookNote;
  return (draft.protection==='isolated'?'Материалы без профиля передаются настроенному движку.':
      'Материалы и профиль передаются настроенному движку.')+hookNote;
}
function setup(){
  const selected=step===0?themes(profile().interests.length):
    step===1?`${activeFeeds().length} ${plural(activeFeeds().length,['источник','источника','источников'])}`:'';
  const right=editing?btn('cancel',icon('close',17)+'Отменить','outline'):
     btn('preview',icon('book',19)+'Пример выпуска','outline');
  const next=step===2?(editing?'Сохранить':draft.mode==='quiet'?'Включить паузу':
     draft.mode==='weekly'||!activeFeeds().length?'Готово':'Собрать выпуск'):'Далее';
  return header(right)+`<main class="wrap setup">${progress()}${[interests,sources,rhythm][step]()}
    <div class="bar">
      <div>${step?btn('back',icon('back',17)+'Назад','plain'):''}
      ${selected?`<span class="counter">${selected}</span>`:''}</div>
      <div>${editing && step<2?btn('save','Сохранить','outline'):''}
      ${btn('next',next+icon('arrow',20),'primary')}</div>
    </div>
    ${editing?`<p class="caption">Новые настройки применятся к следующему выпуску. Уже открытый выпуск сохранится.</p>`:''}
    <div class="bottom">${programs}${editing?`<a href="/developer">${icon('code',16)}Для разработчиков</a>`:''}</div>
  </main>`;
}
function shortcuts(){
  const links=data.prefs.sources.filter(s=>s.enabled&&s.kind==='service');
  if(!links.length)return '';
  return `<section class="services"><h3>Мои сервисы</h3><div class="chips">${links.map(link=>
    `<a class="soft" target="_blank" rel="noopener noreferrer" href="${esc(link.url)}">${esc(link.name)}${icon('out',16)}</a>`).join('')}</div></section>`;
}
function card(c,i){
  const route=!peek&&data.lab_routes?.[c.item_id];
  const domain=new URL(c.source_url).hostname.replace(/^www\./,'');
  const date=c.published_at?new Date(c.published_at).toLocaleDateString('ru-RU',{day:'numeric',month:'short'}):'';
  return `<article>
    <div class="byline"><span>0${i+1}</span> ${esc(domain)} ${date?' · '+esc(date):''}
      ${c.document_status?`<em>${docStatus[c.document_status]}</em>`:''}</div>
    <h2>${esc(c.fact)}</h2>
    ${route?html`<p class="lab-note">Эксперимент · ${labRoutes[route]}</p>`:''}
    <details><summary>Что в моих силах ${icon('down',16)}</summary>
      <h3>Вне вашего контроля</h3><p>${esc(c.outside_control)}</p>
      <h3>Что можно сделать сейчас</h3>
      ${c.actions.map(s=>html`<p>${s}</p>`).join('')}
      <p class="meta">Личное влияние · ${c.impact_score}/10${c.manipulations.length?' · В оригинале встречается '+c.manipulations.map(l=>labels[l]).join(', '):''}</p>
    </details>
    ${peek?'':why(c.item_id)}
    <div class="article-links">
      ${peek?'<span>Учебная карточка</span>':`<a href="${esc(c.source_url)}" target="_blank" rel="noopener noreferrer">Первоисточник ${icon('out',16)}</a>`}
      ${c.confirmation_url?`<a href="${esc(c.confirmation_url)}" target="_blank" rel="noopener noreferrer">Подтверждение ${icon('out',16)}</a>`:''}
    </div></article>`;
}
function paper(){
  const digest=peek?data.preview:data.digest;
  const prefs=data.prefs;
  const mainHeader=header(peek?btn('return',icon('back',17)+'К настройке','outline'):
    btn('edit',icon('settings',18)+'Настройки','outline'));
  const total=prefs.sources.filter(x=>x.kind!=='service'&&x.enabled).length;
  const report=data.report;
  const problems=report?.sources.filter(s=>s.error)??[];
  const warnings=problems.length?`<details class="warnings"><summary>Не удалось проверить ${problems.length} из ${report.sources.length} источников ${icon('down',16)}</summary>
    ${problems.map(p=>html`<p>${p.name} — ${p.error}</p>`).join('')}</details>`:'';
  let title='Ваш выпуск',subtitle=prettyDate(data.date),content='';
  if(peek){
    title='Пример выпуска';subtitle='События вымышлены. Личный выпуск останется свободным.';
  }else if(data.busy){
    title='Собираем выпуск';subtitle='Проверяем выбранные источники и убираем повторы.';
    content=`<div class="panel"><progress value="${data.progress}" max="${Math.max(1,total)}"></progress>Проверено ${data.progress} из ${total}</div>`;
  }else if(data.paused){
    title=data.paused==='weekly'?'Раз в неделю':'Время тишины';
    subtitle=data.paused==='weekly'?'Ваш день выпуска — '+days[prefs.weekly_day]+'.':
      prefs.quiet_until?'Пауза до '+prefs.quiet_until.split('-').reverse().join('.')+'.':'Чтение приостановлено.';
    content=btn('mode-edit','Изменить режим','outline');
  }else if(closed){
    title='Выпуск прочитан';subtitle='Пора закрыть экран и жить реальную жизнь.';
    content=btn('reopen','Перечитать этот выпуск','outline');
  }else if(!digest){
    if(!total){
      title='Лента настроена';subtitle='Добавьте источники или читайте публикации от подключённых сервисов.';
      if(attempted)subtitle='В очереди пока нет подходящих материалов.';
    }else if(attempted||report?.failed){
      title='Пока нет выпуска';subtitle='Проверить все источники не удалось. Попробуйте позже или измените список.';
    }else subtitle+=' · '+modes.find(m=>m[0]===prefs.mode)[2];
    content=`${attempted?warnings:''}<div class="chips">
      ${total?btn('collect','Собрать выпуск '+icon('arrow'),'primary'):btn('source-edit','Добавить источники '+icon('plus'),'primary')}
      ${total?btn('source-edit',icon('rss',18)+'Источники','outline'):btn('collect','Проверить очередь','outline')}
      ${btn('preview','Пример выпуска','plain')}</div>`;
  }else{
    title=({daily:'Выпуск на сегодня', morning:'Утренний выпуск',evening:'Вечерний выпуск'})[digest.edition];
    subtitle=prettyDate(digest.day)+' · '+digest.cards.length+' '+plural(digest.cards.length,['карточка','карточки','карточек']);
  }
  if(digest&&(peek||(!closed&&!data.busy))){
    content=(peek?'':warnings)+`<div class="paper">
      ${digest.cards.length?digest.cards.map(card).join(''):'<p class="panel">В проверенных источниках нет новых материалов по вашим настройкам.</p>'}
      <div class="end"><h2>На этом всё</h2>${btn(peek?'return':'finish',peek?'Вернуться к настройке':'Закрыть выпуск','primary')}</div></div>`;
  }
  return mainHeader+`<main class="wrap journal">${hero(title,subtitle)}${content}
    ${peek?'':shortcuts()}${!peek&&!data.busy&&!closed?historyPanel():''}${!peek&&!data.busy?`<div class="bottom">${programs}<a href="/developer">${icon('code',16)}Для разработчиков</a></div>`:''}</main>`;
}

function render(top=false){
  const el=document.activeElement;
  const openIds=[...document.querySelectorAll('details[open][id]')].map(e=>e.id);
  const old=el?.dataset?.action;
  root.innerHTML=peek||!editable()?paper():setup();
  if(top){
    window.scrollTo(0,0);
    root.querySelector('h1')?.focus({preventScroll:true});
  }else{
    openIds.forEach(id=>{const d=document.getElementById(id);if(d)d.open=true;});
    if(old){
      const target=[...root.querySelectorAll('button')].find(x=>x.dataset.action===old&&
        x.dataset.index===el.dataset.index&&x.dataset.mode===el.dataset.mode&&x.dataset.custom===el.dataset.custom);
      target?.focus({preventScroll:true});
    }
  }
}
function toggle(array,key){
  const i=array.indexOf(key);
  if(i<0)array.push(key);else array.splice(i,1);
}
function visit(i){step=i;render(true);}
function edit(i){draft=structuredClone(data.prefs);editing=true;expanded=false;visit(i);}
async function save(){
  if(saving)return;
  const lab=draft.lab;
  if(lab){
    if(Object.keys(labThresholds).some(k=>k!=='short'&&!(lab[k]>=0&&lab[k]<=1)))
      return notify('Пороги экспериментального фильтра должны быть от 0 до 1.');
    if(!Number.isInteger(lab.short)||lab.short<1||lab.short>1600)
      return notify('Укажите целое число знаков от 1 до 1600.');
    if(lab.urgent<lab.importance)return notify('Повышенная значимость должна быть не ниже обычной.');
  }
  if(draft.mode==='vacation'&&!draft.focus_topics.length)return notify('Выберите хотя бы одну тему на время отпуска.');
  if(draft.mode==='focus'&&!draft.focus_topics.length&&['—',''].includes(profile().profession))
    return notify('Укажите профессию или выберите рабочие темы.');
  if(draft.mode==='quiet'&&draft.quiet_until&&draft.quiet_until<=data.date)
    return notify('Для паузы выберите будущую дату или оставьте поле пустым.');
  if(draft.mode!=='quiet')draft.quiet_until=null;
  for(const key of ['profession','city'])profile()[key]=profile()[key].trim()||'—';
  saving=true;
  const first=!data.configured;
  try{
    await api('/reader/commands','POST',{program:checkedSize(recipe(draft)),apply:true});
    data=await api('/reader/state');draft=structuredClone(data.prefs);
    editing=false;attempted=false;closed=false;
    if(first&&!hasOutput()&&!data.paused&&(activeFeeds().length||data.prefs.sources.length===0)){
      await collect();
    }else{
      render(true);
      if(!first)notify(hasOutput()?'Сохранено. Изменения со следующего выпуска.':'Настройки сохранены.');
    }
  }finally{saving=false;}
}
async function status(){
  clearTimeout(pollId);
  const current=await api('/reader/status');
  const changed=Object.keys(current).some(key=>JSON.stringify(current[key])!==JSON.stringify(data[key]));
  Object.assign(data,current);
  if(changed&&!editing&&!peek)render();
  if(data.busy)pollId=setTimeout(()=>status().catch(problem),900);
}
async function collect(){
  if(data.busy)return;
  data.busy=true;data.progress=0;attempted=true;render(true);
  try{
    await api('/reader/collect','POST');
    await status();
  }catch(error){data.busy=false;render();throw error;}
}
async function handle(button){
  const {action,mode}=button.dataset,index=Number(button.dataset.index);
  switch(action){
    case 'topic': {
      const current=data.topics[index][0];
      if(profile().interests.length>=30&&!profile().interests.includes(current))return notify('Выберите до 30 тем.');
      toggle(profile().interests,current);
      draft.focus_topics=draft.focus_topics.filter(t=>profile().interests.includes(t));
      break;
    }
    case 'expand':expanded=!expanded;break;
    case 'add-topic':return topicDialog();
    case 'remove-topic':profile().interests.splice(index,1);
      draft.focus_topics=draft.focus_topics.filter(t=>profile().interests.includes(t));break;
    case 'focus':toggle(draft.focus_topics,profile().interests[index]);break;
    case 'source':
    case 'favorite':{
      const custom=button.dataset.custom==='true';
      const source=custom?draft.sources[index]:data.catalog[index];
      const n=sourceId(source);
      if(n<0){
        if(draft.sources.length>=30)return notify('Можно сохранить до 30 адресов.');
        draft.sources.push({...source,enabled:true,favorite:action==='favorite'});
      }else if(action==='favorite'){
        const s=draft.sources[n];s.favorite=!s.favorite;s.enabled=true;
      }else if(custom){
        const s=draft.sources[n];s.enabled=!s.enabled;if(!s.enabled)s.favorite=false;
      }else draft.sources.splice(n,1);
      break;
    }
    case 'add-feed':return sourceDialog(false);
    case 'add-service':return sourceDialog(true);
    case 'change-source':return sourceDialog(draft.sources[index].kind==='service',index);
    case 'delete-source':draft.sources.splice(index,1);dialog.close();break;
    case 'dismiss':return dialog.close();
    case 'mode':draft.mode=mode;break;
    case 'step':return visit(index);
    case 'next':return step===2?save():visit(step+1);
    case 'back':return visit(step-1);
    case 'edit':return edit(0);
    case 'source-edit':return edit(1);
    case 'mode-edit':return edit(2);
    case 'cancel':editing=false;draft=structuredClone(data.prefs);return render(true);
    case 'save':return save();
    case 'preview':peek=true;return render(true);
    case 'return':peek=false;return render(true);
    case 'collect':return collect();
    case 'finish':closed=true;return render(true);
    case 'reopen':closed=false;return render(true);
  }
  render();
}
document.addEventListener('click',event=>{
  if(event.target.closest('a[href="/programs"]')&&editable()&&JSON.stringify(data.prefs)!==JSON.stringify(draft)
     && !window.confirm('Перейти в библиотеку? Несохранённые изменения формы будут потеряны.')){
    event.preventDefault();
    return;
  }
  const button=event.target.closest('button[data-action]');
  if(button&&!button.disabled&&!saving)handle(button).catch(problem);
});
root.addEventListener('input',event=>{
  const {name,value}=event.target;
  if(['city','profession'].includes(name))profile()[name]=value||'—';
  if(name?.startsWith('lab_')&&Object.hasOwn(labThresholds,name.slice(4)))draft.lab[name.slice(4)]=event.target.valueAsNumber;
});
root.addEventListener('change',event=>{
  const {name,value}=event.target;
  if(['daily_limit','anxiety_threshold'].includes(name))profile()[name]=Number(value);
  else if(name==='evening_hour')profile().evening_hour=value?Number(value):null;
  else if(name==='timezone')profile().timezone=value;
  else if(name==='lab_enabled')draft.lab.enabled=value==='on';
  else if(['weekly_day','min_impact','balance_after'].includes(name))draft[name]=Number(value);
  else if(['protection','quiet_until','balance'].includes(name))draft[name]=value||null;
  else return;
  if(profile().daily_limit===1&&profile().evening_hour!=null){
    if(name==='evening_hour')profile().daily_limit=2;else profile().evening_hour=null;
    notify('Для двух выпусков нужны хотя бы две карточки.');
  }
  render();
  root.querySelector('[name="'+name+'"]')?.focus({preventScroll:true});
});
async function start(){
  await api('/reader/session','POST');
  watchAlerts();
  data=await api('/reader/state');
  draft=structuredClone(data.prefs);
  if(!data.configured)profile().timezone=Intl.DateTimeFormat().resolvedOptions().timeZone||profile().timezone;
  render();
  if(data.busy)await status();
}
start().catch(e=>{
  root.innerHTML=header()+`<main class="wrap">${hero('Не удалось открыть ленту',e.message)}
     <a class="primary" href="/">Попробовать снова</a></main>`;
});
document.addEventListener('visibilitychange',()=>{
  if(document.visibilityState==='visible'&&data?.configured&&!editable()&&!peek)
    status().catch(problem);
});
