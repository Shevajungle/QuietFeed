import {api,problem} from './common.js';
import {watchAlerts} from './bell.js';
import {mountLibrary} from './library.js';

async function start(){
  await api('/reader/session','POST');
  watchAlerts();
  await mountLibrary(document.getElementById('library'),false,()=>location.assign('/'));
}
start().catch(problem);
