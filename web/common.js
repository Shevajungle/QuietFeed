const paths = {
  bell:'M4 17h16l-2-3V9a6 6 0 0 0-12 0v5Zm6 3a2 2 0 0 0 4 0M12 1v2',
  city:'M2 21h20M4 21V10l5-3v14m0-16 8-3v19m0-11h4v11M12 7h1m-1 4h1m-1 4h1m-7-2v1m0 3v1',
  cpu:'M7 5h10q2 0 2 2v10q0 2-2 2H7q-2 0-2-2V7q0-2 2-2ZM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
  atom:'M12 11a1 1 0 1 0 .01 0M3 3C8-1 25 16 21 21S-2 8 3 3ZM3 21C-2 16 16-2 21 3S8 25 3 21Z',
  heart:'M12 21C9 19 2 14 2 8a5.4 5.4 0 0 1 10-3 5.4 5.4 0 0 1 10 3c0 6-7 11-10 13ZM6 12h3l2-4 2.5 8 2-4H18',
  book:'M12 6Q7 3 2 5v15q5-2 10 1 5-3 10-1V5q-5-2-10 1v15',
  palette:'M12 2a10 10 0 1 0 0 20c4 0-1-6 4-6h2c6 0 5-14-6-14ZM6 12a.8.8 0 1 1 0 .01M9 7a.8.8 0 1 1 0 .01m5-1a.8.8 0 1 1 0 .01M18 10a.8.8 0 1 1 0 .01',
  plane:'m3 8 8 1 6-6q3-2 4 0t-1 4l-6 6 1 8-2 1-3-7-4 3v3l-2 1-1-4-3-1 1-2 4 1 4-5-7-2Z',
  leaf:'M20 3C15 6 6 2 4 11c-2 9 10 12 15 4 2-3 2-8 1-12ZM3 21c3-5 7-6 12-12',
  chart:'M3 3v18h18M7 16v-3m5 3V9m5 7v-5M6 9l5-4 4 1 5-4',
  users:'M8 3a4 4 0 1 1-.01 0M1 21v-2q0-5 7-5t7 5v2M16 4a3.5 3.5 0 0 1 0 7m2 3q5 1 4 7',
  ball:'M12 2a10 10 0 1 0 .01 0M4 6q12 4 15 13M4 18 18 4M10 2q-1 11 12 10M2 12q11-1 10 10',
  scale:'M12 2v19M5 5h14M7 21h10M2 14l3-9 4 9q-4 5-7 0Zm13 0 4-9 3 9q-3 5-7 0Z',
  bus:'M5 19q-1 0-1-3V6q0-4 8-4t8 4v10q0 3-2 3H5ZM5 6h14M4 13h16M8 16h.1m8 0h.1M6 19v3m12-3v3',
  briefcase:'M8 6V3h8v3M2 6h20v14H2zM2 11q10 5 20 0m-10 0v4',
  music:'M9 18V5l12-3v13M9 18a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0Zm12-3a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0Z',
  plus:'M12 5v14M5 12h14', check:'m4 12 5 5L20 6', close:'M6 6l12 12M6 18 18 6',
  arrow:'M3 12h18m-7-7 7 7-7 7', back:'M21 12H3m7-7-7 7 7 7', down:'m6 9 6 6 6-6',
  eye:'M2 12q10-16 20 0-10 16-20 0ZM12 9a3 3 0 1 0 .01 0',
  settings:'M3 7h8m4 0h6M3 17h3m4 0h11M13 5a2 2 0 1 0 .01 0M8 15a2 2 0 1 0 .01 0',
  star:'m12 2 3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1Z',
  link:'m9 15 6-6m-2-4 1-1a4.5 4.5 0 0 1 7 6l-4 4q-3 3-6 0m0 5-1 1a4.5 4.5 0 0 1-7-6l4-4q3-3 6 0',
  out:'M6 18 18 6M7 6h11v11',
  moon:'M20 15a9.5 9.5 0 0 1-11-12 9.5 9.5 0 1 0 11 12Z',
  calendar:'M3 5h18v16H3ZM7 3v4m10-4v4M3 10h18M7 14h2m4 0h2m-8 3h2',
  sun:'M12 7a5 5 0 1 0 .01 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2',
  lock:'M5 10h14v11H5ZM8 10V7a4 4 0 0 1 8 0v3m-4 4v3',
  shield:'M12 2 3 6v5q1 8 9 11 8-3 9-11V6Zm-4 10 3 3 5-6',
  code:'m7 6-6 6 6 6m10-12 6 6-6 6M14 4l-4 16',
  rss:'M4 4q16 0 16 16M4 10q10 0 10 10M5 17a1.5 1.5 0 1 0 .1 0',
  pencil:'m17 3 4 4-14 14H3v-4Zm-3 3 4 4'
};

export const icon = (id, size=20) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path d="${paths[id] || paths.star}"/></svg>`;
export const brand = '<a class="brand" href="/"><img src="/static/mark.svg" width="40" height="38" alt="">Тихая лента</a>';
export const escape = value => String(value ?? '').replace(/[&<>"']/g,ch=>({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
}[ch]));
export const html = (parts,...values) => parts.reduce((s,p,i)=>s+(i?escape(values[i-1]):'')+p,'');
export const hero = (title, subtitle) => html`<section class="hero">
  <div><h1 tabindex="-1">${title}</h1><p>${subtitle}</p></div>
  <img src="/static/landscape.svg" class="view" alt=""></section>`;
export async function api(path, method='GET', value, retry=true) {
  const headers = {'X-QuietFeed':'reader'};
  if(value!==undefined) headers['Content-Type']='application/json';
  const res=await fetch(path,{method,headers,body:JSON.stringify(value),credentials:'same-origin',
    signal:AbortSignal.timeout(12000)});
  if(res.status===401 && retry && method==='GET' && path.startsWith('/reader/')){
    await api('/reader/session','POST');
    return api(path,method,value,false);
  }
  const data=await res.json();
  if(!res.ok){
    let error = data.detail;
    if(Array.isArray(error)) {
      error=error[0].msg.replace(/^Value error, /,'');
      if(!/[а-яё]/i.test(error)) error='Проверьте значения полей и адреса источников.';
    }
    throw new Error(error||'Не удалось выполнить запрос');
  }
  return data;
}
let hideNotice;
export function notify(msg){
  const element=document.getElementById('notice');
  element.hidden=false;
  element.textContent=msg;
  clearTimeout(hideNotice);
  hideNotice=setTimeout(()=>element.hidden=true,4800);
}
export function problem(error){
  notify(error instanceof TypeError ? 'Нет связи с приложением. Проверьте, запущена ли Тихая лента.' : error.message);
}
