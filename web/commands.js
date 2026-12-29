// Произвольный текст передаётся только внутри JSON, включая переносы в промпте.
export function recipe(prefs, options){
  const lines=[
    '/profile '+JSON.stringify(prefs.profile), '/mode '+prefs.mode,
    '/sources '+JSON.stringify(prefs.sources), '/protect '+prefs.protection,
    '/focus-list '+JSON.stringify(prefs.focus_topics), '/until '+(prefs.quiet_until||'off'),
    '/week '+prefs.weekly_day, '/impact '+prefs.min_impact
  ];
  if(options)lines.push('/filters '+JSON.stringify(options));
  return lines.join('\n');
}

export function checkedSize(program){
  const bytes=new TextEncoder().encode(JSON.stringify({program,apply:false})).byteLength;
  if(bytes>65536||[...program].length>60000)throw new Error('Слишком много команд для одного запроса. Разделите программу на части.');
  return program;
}
