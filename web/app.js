/* LA CASA DE LOS AGENTES · CINEMATIC EDITION
   Una sola experiencia visual. El backend original sigue haciendo IA, RAG y MCP.
   INTRO y REPETICIÓN son exclusivamente visuales: 0 solicitudes adicionales a LLM.
   Los votos individuales NUNCA aparecen mientras la fase no sea finished.
*/
'use strict';

const $ = id => document.getElementById(id);
const IDS = ['alex', 'valeria', 'dante', 'luna'];
const NAMES = {alex:'Alex',valeria:'Valeria',dante:'Dante',luna:'Luna'};
const ROLES = {alex:'EL OBSERVADOR',valeria:'LA LÍDER',dante:'EL PROVOCADOR',luna:'LA ESTRATEGA'};
const COLORS = {alex:'#68b9fc',valeria:'#c59afa',dante:'#ffa36b',luna:'#81e8cd'};
const PERSONA = {
  alex: 'Soy Alex. Aquí observar vale más que hablar de más. Aunque Valeria conoce todos mis trucos.',
  valeria: 'Soy Valeria. Si hay que organizar esta casa, ya saben a quién llamar. Y a Alex, mejor que ni me lo toquen.',
  dante: 'Soy Dante. Vine a divertirme, a provocar un poquito y a demostrar que el más simpático también puede ganar.',
  luna: 'Soy Luna. Escucho, observo y tomo nota. Dante es mi amigo, pero en esta casa todos tenemos nuestro propio juego.'
};
const INTRO_IDS = ['presentador', ...IDS];
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const setText = (id, value) => { $(id).textContent = String(value ?? ''); };
const names = id => NAMES[id] || String(id || 'Todos');
const formatClock = n => {const s=Math.max(0,Math.floor(Number(n)||0));return String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0');};
const formatTime = t => t ? new Date(Number(t)*1000).toLocaleTimeString('es-CO',{hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}) : '';
const wait = ms => new Promise(resolve=>setTimeout(resolve,ms));

const show = {
  state:null, season:null, phase:'idle', busy:false,
  introActive:true, introPlaying:false, introIndex:-1, introTimer:0,
  eventQueue:[], shownIds:new Set(), displaying:false, displayTimer:0,
  replay:false, replayToken:0, replayTimer:0,
  lastSpeaker:null, lastTarget:null,
  galaShown:false, mute:true, toastTimer:0,
  initialized:false, meta:null
};

function toast(message){const el=$('toast');setText('toast',message);el.classList.remove('is-hidden');clearTimeout(show.toastTimer);show.toastTimer=setTimeout(()=>el.classList.add('is-hidden'),4400);}
async function api(path, payload){
  const options={cache:'no-store'};
  if(payload!==undefined){options.method='POST';options.headers={'Content-Type':'application/json'};options.body=JSON.stringify(payload);}
  const response=await fetch(path,options);
  let data;
  try { data=await response.json(); } catch { throw new Error('El servidor no devolvió JSON válido'); }
  if(!response.ok||data.ok===false)throw new Error(data.error||'Error de conexión con producción');
  return data;
}
function sound(text, actor='presentador'){
  if(show.mute||!('speechSynthesis' in window)||!text)return;
  try {
    window.speechSynthesis.cancel();
    const utterance=new SpeechSynthesisUtterance(String(text).slice(0,550));
    utterance.lang='es-CO';utterance.rate=actor==='presentador'?.92:1.05;
    utterance.pitch={presentador:.85,alex:1,valeria:1.17,dante:.91,luna:1.06}[actor]||1;
    utterance.volume=.85;
    window.speechSynthesis.speak(utterance);
  }catch(error){console.warn('Narración no disponible',error);}
}
function toggleSound(){
  show.mute=!show.mute;
  $('soundBtn').setAttribute('aria-pressed',String(!show.mute));
  $('soundBtn').setAttribute('aria-label',show.mute?'Activar narración':'Silenciar narración');
  $('soundBtn').title=show.mute?'Activar narración de voz del navegador':'Silenciar narración';
  if(show.mute&&'speechSynthesis' in window)window.speechSynthesis.cancel();
  toast(show.mute?'Narración desactivada':'Narración activada (voz del navegador, sin costo de IA)');
}

// Sección de introducción: guion fijo de producción, sin peticiones a Gemini/DeepSeek.
function renderIntro(index){
  const id=INTRO_IDS[index]||'presentador';const host=id==='presentador';
  const root=$('introOverlay');
  root.classList.toggle('is-character',!host);
  root.style.setProperty('--intro-glow', COLORS[id]||'#ab885a');
  const picture=$('introPortrait');picture.src='/assets/'+id+'.svg';picture.alt=host?'El presentador':`Ilustración de ${names(id)}`;
  picture.style.animation='none';void picture.offsetHeight;picture.style.animation='';
  const header=host?'LA PRODUCCIÓN PRESENTA · EPISODIO 01':`PRESENTACIÓN ${index} / 4 · ${id==='alex'||id==='valeria'?'GEMINI':'DEEPSEEK'}`;
  setText('introEyebrow',header);
  $('introTitle').innerHTML=host?'LA CASA <em>DE LOS AGENTES</em>':escapeHTML(names(id));
  setText('introText',host?'Bienvenidos a La Casa de los Agentes. Cuatro inteligencias artificiales entran. Amistades, secretos, juegos y una votación que decidirá quién abandona la casa.':PERSONA[id]);
  setText('introExtra',host?'UNA EXPERIENCIA MULTIAGENTE EN DIRECTO':`${ROLES[id]} · AMISTAD INICIAL: ${names(show.state?.participants?.[id]?.friend||({alex:'valeria',valeria:'alex',dante:'luna',luna:'dante'}[id]))}`);
  setText('introPrimaryLabel',host?'SIGUIENTE ESCENA':index===4?'ABRIR LAS PUERTAS':'SIGUIENTE PARTICIPANTE');
  $('introSkip').classList.toggle('is-hidden',!show.introPlaying);
  document.querySelectorAll('#introProgress b').forEach((el,i)=>el.classList.toggle('active',i<=index));
  sound(host?'Bienvenidos a La Casa de los Agentes. Que comience la convivencia.':PERSONA[id],id);
}
function cancelIntro(){clearTimeout(show.introTimer);show.introTimer=0;show.introPlaying=false;show.introActive=false;$('introOverlay').classList.add('is-hidden');if('speechSynthesis' in window)window.speechSynthesis.cancel();}
function advanceIntro(){
  if(!show.introPlaying)return;
  clearTimeout(show.introTimer);
  show.introIndex++;
  if(show.introIndex>=INTRO_IDS.length){finishIntroAndStart();return;}
  renderIntro(show.introIndex);
  show.introTimer=setTimeout(advanceIntro,show.introIndex===0?4600:3100);
}
function beginIntro(){
  if(show.busy||show.introPlaying)return;
  if(['live','voting'].includes(show.phase)){toast('Ya hay un episodio en curso');return;}
  show.introActive=true;show.introPlaying=true;show.introIndex=-1;
  $('introOverlay').classList.remove('is-hidden');$('galaOverlay').classList.add('is-hidden');
  show.galaShown=false;
  advanceIntro();
}
async function finishIntroAndStart(){
  if(show.busy)return;
  clearTimeout(show.introTimer);show.introPlaying=false;show.busy=true;
  setText('introPrimaryLabel','ABRIENDO LA CASA...');
  $('introPrimary').disabled=true;$('startBtn').disabled=true;
  try {
    const duration=Number(document.querySelector('input[name="duration"]:checked').value);
    await api('/api/start',{duration});
    show.eventQueue=[];show.shownIds=new Set();show.galaShown=false;show.replay=false;
    cancelIntro();
    toast('¡La transmisión ha comenzado!');
    await refresh();
  }catch(error){
    show.introActive=true;$('introOverlay').classList.remove('is-hidden');
    show.introIndex=0;renderIntro(0);toast('No fue posible iniciar: '+error.message);
  }finally {show.busy=false;$('introPrimary').disabled=false;updateControls();}
}
function introSkip(){if(show.replay){stopReplay();return;}if(!show.introPlaying){beginIntro();return;}finishIntroAndStart();}

function setSpotlights(actor,target){
  show.lastSpeaker=actor;show.lastTarget=target;
  IDS.forEach(id=>{
    $('stage-'+id).classList.toggle('active',id===actor);
    $('stage-'+id).classList.toggle('hearing',id===target&&id!==actor);
    document.querySelector(`.mini-cast[data-id="${id}"]`).classList.toggle('is-active',id===actor);
  });
}
function showSubtitle(event){
  const host=event.kind!=='speech';const who=host?'PRESENTADOR':names(event.actor);
  setText('subtitleKind',host?(event.kind==='error'?'AVISO TÉCNICO · PRODUCCIÓN':'EL PRESENTADOR'):`${who.toUpperCase()} · ${event.target&&NAMES[event.target]?'A '+names(event.target).toUpperCase():'A TODA LA CASA'}`);
  setText('subtitleTime',formatTime(event.time)||'EN DIRECTO');
  setText('subtitleText',event.body||'');
  setText('subtitleTarget',host?'MENSAJE DE PRODUCCIÓN':`${names(event.actor)} está hablando`);
  $('subtitle').classList.toggle('is-host',host);
  $('subtitle').classList.remove('pop');void $('subtitle').offsetWidth;$('subtitle').classList.add('pop');
  $('hostCameo').classList.toggle('active',host);
  setSpotlights(host?null:event.actor,host?null:event.target);
  setText('directorLine',host?'El presentador interviene en la convivencia.':`${names(event.actor)} tomó la palabra en el escenario.`);
  sound(event.body,host?'presentador':event.actor);
}
function clearStage(){setSpotlights(null,null);$('hostCameo').classList.remove('active');}
function phaseScene(phase){
  $('theater').classList.toggle('is-live',phase==='live');
  $('theater').classList.toggle('is-voting',phase==='voting');
  $('theater').classList.toggle('is-finished',phase==='finished');
  $('theater').classList.toggle('is-replay',show.replay);
  const stageLabels={idle:'EL ESTRENO TE ESPERA',live:'TRANSMISIÓN EN VIVO',voting:'URNA SECRETA',finished:'GALA FINAL',error:'PRODUCCIÓN · ERROR',stopped:'EMISIÓN DETENIDA'};
  setText('liveMarker',show.replay?'REPETICIÓN':stageLabels[phase]||phase);
  setText('stagePhase',show.replay?'REPLAY / EPISODIO ANTERIOR':phase==='voting'?'CONFESIONARIO EN PROCESO':phase==='live'?'CONVIVENCIA EN DIRECTO · CUATRO AGENTES':phase==='finished'?'RESULTADO OFICIAL':'PREPARANDO LA CASA');
}
function renderEventQueue(){
  if(show.displaying||show.replay||show.introActive)return;
  if(!show.eventQueue.length){if(show.phase==='finished'&&!show.galaShown) setTimeout(()=>{if(!show.eventQueue.length&&show.phase==='finished'&&!show.replay&&!show.galaShown)openGala();},950);return;}
  show.displaying=true;
  const next=show.eventQueue.shift();showSubtitle(next);
  show.displayTimer=setTimeout(()=>{
    show.displaying=false;
    renderEventQueue();
  },next.kind==='speech'?2250:1750);
}
function publicEventsOnly(events){return (events||[]).filter(e=>e&&['speech','host','error'].includes(e.kind)&&typeof e.body==='string');}
function ingestEvents(events,firstLoad){
  const all=publicEventsOnly(events);
  const unseen=all.filter(e=>!show.shownIds.has(e.id));
  all.forEach(e=>show.shownIds.add(e.id));
  if(!unseen.length)return;
  if(firstLoad){
    // Reabrir una temporada no fuerza a mirar toda la cinta desde el inicio.
    show.eventQueue=[];
    if(all.length){showSubtitle(all[all.length-1]);}
    return;
  }
  show.eventQueue.push(...unseen.slice(-16));
  if(show.eventQueue.length>18)show.eventQueue=show.eventQueue.slice(-18);
  renderEventQueue();
}
function renderMoments(events){
  const all=publicEventsOnly(events);setText('eventCounter',`${all.length} evento${all.length===1?'':'s'}`);
  const area=$('moments');if(!all.length){area.innerHTML='<div class="moments-empty">Los diálogos aparecerán aquí cuando empiece la convivencia.</div>';return;}
  area.innerHTML=all.slice(-7).reverse().map(e=>`<div class="moment ${e.kind!=='speech'?'is-host':''}"><div class="moment-top"><b>${escapeHTML(e.kind==='speech'?names(e.actor):'PRODUCCIÓN')}${e.kind==='speech'&&NAMES[e.target]?' → '+escapeHTML(names(e.target)):''}</b><time>${escapeHTML(formatTime(e.time))}</time></div><p>${escapeHTML(e.body)}</p></div>`).join('');
}
function renderRadar(events){
  const pairs={};for(let i=0;i<IDS.length;i++)for(let j=i+1;j<IDS.length;j++)pairs[[IDS[i],IDS[j]].sort().join(':')]={a:IDS[i],b:IDS[j],count:0,friction:0,warmth:0};
  for(const e of publicEventsOnly(events)){
    if(e.kind!=='speech'||!IDS.includes(e.actor)||!IDS.includes(e.target)||e.actor===e.target)continue;
    const entry=pairs[[e.actor,e.target].sort().join(':')];entry.count++;
    const t=e.body.toLowerCase();if(/traici|sospech|mentir|mentiro|culpa|no conf|desconf|riña|rival|acus/.test(t))entry.friction++;
    else if(/confío|confio|amig|apoy|gracias|juntos|aliad|te creo/.test(t))entry.warmth++;
  }
  const found=Object.values(pairs).filter(p=>p.count).sort((a,b)=>b.count-a.count).slice(0,4);
  $('socialRadar').innerHTML=found.length?found.map(p=>`<div class="social-pair ${p.friction>p.warmth?'tension':p.warmth>p.friction?'positive':''}"><b>${escapeHTML(names(p.a))} ↔ ${escapeHTML(names(p.b))}</b><small>${p.count} interacción${p.count===1?'':'es'}</small></div>`).join(''):'<div class="mini-empty">El radar se activará cuando haya interacción.</div>';
}
function renderConfessions(data){
  const area=$('confessionPreview');
  if(data.phase!=='finished'||!Array.isArray(data.reveals)){
    area.className='locked-preview';area.innerHTML='<div class="lock-icon">◇</div><strong>LA URNA ESTÁ SELLADA</strong><span>Las papeletas y las entrevistas se revelan únicamente al terminar.</span>';return;
  }
  area.className='confession-stack';
  area.innerHTML=data.reveals.map(v=>`<div class="confession-row"><img src="/assets/${IDS.includes(v.voter)?v.voter:'alex'}.svg" alt=""><div><b>${escapeHTML(names(v.voter))} → ${escapeHTML(names(v.target))}</b><small>${escapeHTML(v.confession||v.initial_reason||'Sin declaración')}</small></div></div>`).join('');
}
function renderMetrics(data){
  const phase=data.phase||'idle',p=data.production||{};
  const duration=Number(data.duration||document.querySelector('input[name="duration"]:checked').value||120);
  const turns=Object.values(p.turns||{}).reduce((a,b)=>a+Number(b||0),0);
  const desired=Number(p.target_turns||(duration===360?16:8));
  setText('timer',formatClock(phase==='idle'?duration:data.remaining));
  setText('sceneClock',formatClock(phase==='idle'?duration:data.remaining));
  setText('turnCount',`${String(turns).padStart(2,'0')} / ${String(desired).padStart(2,'0')}`);
  setText('voteCount',`${String(data.votes_cast||0).padStart(2,'0')} / 04`);
  setText('logicalCalls',p.calls??0);
  setText('physicalRequests',p.physical_requests??p.calls??0);
  setText('fallbackCount',p.fallback_switches??0);
  $('progressBar').style.width=(phase==='idle'?0:Math.max(0,Math.min(100,(1-Math.max(0,Number(data.remaining)||0)/duration)*100)))+'%';
  setText('statusLine',({idle:'El primer capítulo está por empezar',live:p.extension?'Prórroga de convivencia':'La convivencia está en marcha',voting:'Los votos permanecen secretos',finished:'La casa ya tomó una decisión',stopped:'La emisión fue detenida',error:'Hubo un error técnico'})[phase]||phase);
  setText('episodeState',({idle:'PREPRODUCCIÓN',live:'EN DIRECTO',voting:'VOTANDO',finished:'FINALIZADO',stopped:'DETENIDO',error:'ERROR'})[phase]||phase);
  $('episodeState').classList.toggle('is-live',phase==='live');
  setText('episodeLabel',data.id?`TEMPORADA ${String(data.id).padStart(2,'0')}`:'EPISODIO 01');
  IDS.forEach(id=>document.querySelector(`.mini-cast[data-id="${id}"]`).classList.toggle('is-out',phase==='finished'&&data.eliminated===id));
  setText('directorLine',phase==='error'?`Problema técnico: ${String(data.error||'Revisa la terminal').slice(0,180)}`:phase==='voting'?'Los votos están protegidos hasta el cierre de la urna.':phase==='finished'?'El resultado oficial y los confesionarios están disponibles.':phase==='live'?'Los personajes reaccionan a conversaciones reales de IA.': 'El presentador te está esperando. Prepara la temporada y entra a la casa.');
  updateControls();
}
function updateControls(){
  const phase=show.phase,active=phase==='live'||phase==='voting';
  $('startBtn').disabled=show.busy||show.introPlaying||active;
  $('stopBtn').disabled=!active||show.busy;
  document.querySelectorAll('input[name="duration"]').forEach(x=>x.disabled=active||show.introPlaying||show.busy);
  $('introPrimary').disabled=show.busy;
  setText('startBtn',active?'● EPISODIO EN DIRECTO':['finished','error','stopped'].includes(phase)?'▶ NUEVO EPISODIO':'▶ COMENZAR EPISODIO');
  $('eventInput').disabled=phase!=='live';$('eventBtn').disabled=phase!=='live';
  $('exportBtn').disabled=phase!=='finished';$('replayBtn').disabled=phase!=='finished';
}
function openGala(){
  const data=show.state;
  if(!data||data.phase!=='finished'||show.replay)return;
  show.galaShown=true;show.displaying=false;clearTimeout(show.displayTimer);
  const who=IDS.includes(data.eliminated)?data.eliminated:'alex';
  setText('eliminatedName',names(data.eliminated));
  $('eliminatedPortrait').src=`/assets/${who}.svg`;
  $('eliminatedPortrait').alt=`${names(who)}, participante eliminado`;
  $('galaTally').innerHTML=Object.entries(data.tally||{}).sort((a,b)=>b[1]-a[1]).map(([id,count])=>`<div class="tally-item"><span>${escapeHTML(names(id))}</span><strong>${Number(count)||0}</strong></div>`).join('');
  const total=Object.values(data.tally||{}).reduce((n,v)=>n+Number(v||0),0);
  setText('galaSubhead',`${total} votos registrados. Una decisión que nació de las conversaciones de la casa.`);
  $('galaOverlay').classList.remove('is-hidden');
  setText('directorLine',`${names(who)} abandona la casa. El resultado es oficial.`);
  sound(`La casa ha decidido. La persona eliminada es ${names(who)}.`, 'presentador');
}
function closeGala(){$('galaOverlay').classList.add('is-hidden');}
function showConfessions(){closeGala();$('confessionPreview').scrollIntoView({behavior:'smooth',block:'center'});}
function setPhaseMessage(phase){
  if(phase==='voting'){
    showSubtitle({kind:'host',body:'La convivencia terminó. Cada participante entra a votar en secreto. El contenido de las papeletas se conocerá cuando cierre la urna.',time:Date.now()/1000});
    setText('cameraLabel','CÁMARA 02 · CONFESIONARIO');
  } else if(phase==='finished'){
    setText('cameraLabel','CÁMARA 03 · GALA FINAL');
  } else if(phase==='error'){
    showSubtitle({kind:'error',body:'La producción tuvo una interrupción técnica. No se han fabricado diálogos ni votos.',time:Date.now()/1000});
  } else if(phase==='stopped'){
    showSubtitle({kind:'host',body:'El episodio fue detenido por producción.',time:Date.now()/1000});
  } else if(phase==='live'){
    setText('cameraLabel','CÁMARA 01 · SALA PRINCIPAL');
  }
}
function handleState(data){
  const first=!show.initialized;show.initialized=true;
  const different=show.season!==null&&data.id!==show.season;
  if(different){
    show.shownIds.clear();show.eventQueue=[];show.galaShown=false;show.displaying=false;
    clearTimeout(show.displayTimer);closeGala();
  }
  if(data.id)show.season=data.id;
  const previous=show.phase;
  show.state=data;show.phase=data.phase||'idle';
  if(!show.replay){
    if((first||different)&&show.phase!=='idle')cancelIntro();
    if(show.phase==='live'&&!show.introPlaying)show.introActive=false;
  }
  renderMetrics(data);phaseScene(show.replay?'live':show.phase);
  renderMoments(data.events||[]);renderRadar(data.events||[]);renderConfessions(data);
  if(!show.replay&&!show.introActive){
    ingestEvents(data.events||[],first||different);
    if(previous!==show.phase)setPhaseMessage(show.phase);
    if(show.phase==='finished'&&!show.eventQueue.length&&!show.displaying&&!show.galaShown)openGala();
  }
}
async function refresh(){
  try{const data=await api('/api/state');handleState(data);}catch(error){setText('connectionText','Sin conexión con producción');$('connectionDot').className='signal-dot is-off';console.warn('Sin conexión con backend:',error.message);}
}
async function loadMeta(){try{const m=await api('/api/meta');show.meta=m;setText('connectionText',m.configured?'PRODUCCIÓN CONECTADA':'FALTAN CLAVES API');$('connectionDot').className='signal-dot '+(m.configured?'is-on':'is-off');setText('modelLabel',`${m.models?.Gemini||'Gemini'} + ${m.models?.DeepSeek||'DeepSeek'}`);}catch{setText('connectionText','SIN SERVIDOR');$('connectionDot').className='signal-dot is-off';}}

// Repetición visual. Usa los eventos almacenados en la memoria local de la última API/state.
// No invoca /api/start, /api/test, Gemini, DeepSeek ni herramientas MCP.
function stopReplay(){
  show.replay=false;show.replayToken++;
  clearTimeout(show.replayTimer);closeGala();
  cancelIntro();phaseScene(show.phase);
  if(show.state?.phase==='finished')openGala();
}
async function replayEpisode(){
  const data=show.state;
  if(!data||data.phase!=='finished'){toast('Solo puedes repetir una temporada terminada.');return;}
  const token=++show.replayToken;show.replay=true;show.galaShown=false;
  show.eventQueue=[];clearTimeout(show.displayTimer);show.displaying=false;
  closeGala();clearStage();
  setText('directorLine','Repetición de eventos reales guardados. 0 llamadas nuevas a IA.');
  phaseScene('live');
  const events=publicEventsOnly(data.events);
  // Título de repetición con el mismo avatar del presentador.
  show.introActive=true;show.introPlaying=false;show.introIndex=0;
  $('introOverlay').classList.remove('is-hidden');renderIntro(0);
  setText('introEyebrow','REPETICIÓN · TEMPORADA '+String(data.id));
  setText('introPrimaryLabel','VER LA REPETICIÓN');
  $('introSkip').classList.add('is-hidden');
  const beginReplay=async()=>{
    if(token!==show.replayToken||!show.replay)return;
    show.introActive=false;$('introOverlay').classList.add('is-hidden');
    for(const event of events){
      if(token!==show.replayToken||!show.replay)return;
      showSubtitle(event);await wait(event.kind==='speech'?3400:2400);
    }
    if(token!==show.replayToken||!show.replay)return;
    show.replay=false;phaseScene('finished');openGala();
  };
  show.replayStart=beginReplay;
  // El usuario pulsa "Ver la repetición" para iniciar; sin temporizador oculto.
}
function onIntroPrimary(){
  if(show.replay){if(typeof show.replayStart==='function')show.replayStart();show.replayStart=null;return;}
  if(!show.introPlaying)beginIntro();else advanceIntro();
}
async function sendEvent(){
  const input=$('eventInput');const text=input.value.trim();
  if(text.length<5){toast('Escribe un acontecimiento de al menos 5 caracteres.');return;}
  try{await api('/api/event',{text});input.value='';toast('Producción anunció el acontecimiento');await refresh();}catch(error){toast(error.message);}
}
async function stopSeason(){
  try{await api('/api/stop',{});await refresh();toast('La producción detuvo el episodio.');}catch(error){toast(error.message);}
}
async function loadTrace(){
  if(!$('technicalDetails').open)return;
  try{
    const trace=await api('/api/trace');
    $('mcpLogs').innerHTML=(trace.mcp||[]).length?trace.mcp.map(e=>`<div class="trace-entry"><b>${escapeHTML(e.tool)}</b><small>${escapeHTML(formatTime(e.time))} ${escapeHTML(NAMES[e.actor]||'')}</small><p>${escapeHTML(e.summary)}</p></div>`).join(''):'<div class="mini-empty">Todavía no hay llamadas MCP.</div>';
    $('ragLogs').innerHTML=(trace.rag||[]).length?trace.rag.map(e=>{
      let sources=[];try{sources=JSON.parse(e.sources||'[]');if(!Array.isArray(sources))sources=[];}catch{sources=[];}
      return `<div class="trace-entry"><b>${escapeHTML(names(e.actor))} · ${Number(e.count)||0} recuerdos</b><small>${escapeHTML(formatTime(e.time))}</small><p>Consulta: ${escapeHTML(e.query)}</p><p>Fuentes: ${escapeHTML(sources.join(', '))}</p></div>`;
    }).join(''):'<div class="mini-empty">Todavía no hay consultas RAG.</div>';
  }catch(error){console.warn('No se pudieron cargar evidencias',error);}
}
async function exportSeason(){
  if(show.phase!=='finished')return;
  try{
    const data=await api('/api/export');const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'});
    const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='agent-house-temporada-'+data.id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),8000);
  }catch(error){toast(error.message);}
}
function wire(){
  $('introPrimary').addEventListener('click',onIntroPrimary);
  $('introSkip').addEventListener('click',introSkip);
  $('startBtn').addEventListener('click',()=>{if(show.replay)stopReplay();beginIntro();});
  $('stopBtn').addEventListener('click',stopSeason);
  $('soundBtn').addEventListener('click',toggleSound);
  $('eventBtn').addEventListener('click',sendEvent);
  $('eventInput').addEventListener('keydown',e=>{if(e.key==='Enter')sendEvent();});
  $('techBtn').addEventListener('click',()=>{$('technicalDetails').open=true;$('technicalDetails').scrollIntoView({behavior:'smooth'});loadTrace();});
  $('technicalDetails').addEventListener('toggle',()=>{if($('technicalDetails').open)loadTrace();});
  $('exportBtn').addEventListener('click',exportSeason);
  $('replayBtn').addEventListener('click',replayEpisode);
  $('galaReplayBtn').addEventListener('click',replayEpisode);
  $('galaCloseBtn').addEventListener('click',closeGala);
  $('galaConfessionBtn').addEventListener('click',showConfessions);
  document.querySelectorAll('input[name="duration"]').forEach(el=>el.addEventListener('change',()=>{
    if(show.phase==='idle'){setText('timer',formatClock(el.value));setText('sceneClock',formatClock(el.value));setText('turnCount',el.value==='360'?'00 / 16':'00 / 08');}
  }));
  window.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('galaOverlay').classList.contains('is-hidden'))closeGala();});
}
wire();renderIntro(0);setText('introPrimaryLabel','ENTRAR A LA CASA');loadMeta();refresh();
setInterval(refresh,1500);
setInterval(()=>{if($('technicalDetails').open)loadTrace();},8500);

// === V4.1: Laboratorio Q-Learning local. Nunca llama directamente al LLM. ===
let rlFirstLoad = true;
let rlBusy = false;
function rlControlsLocked(){
  return rlBusy || ['live','voting'].includes(show.phase);
}
function renderRL(report){
  $('rlStatus').textContent = report.enabled ? 'ACTIVO · LOCAL' : 'INACTIVO';
  $('rlEnabled').checked = !!report.enabled;
  if(rlFirstLoad){
    const p=report.parameters||{};
    for(const [name,id] of [['alpha','rlAlpha'],['gamma','rlGamma'],['epsilon','rlEpsilon']]){
      if(typeof p[name]==='number')$(id).value=String(p[name]);
    }
    if(p.episodes)$('rlEpisodes').value=String(p.episodes);
    displayRLRangeValues();
    rlFirstLoad=false;
  }
  const e=report.evaluation||{};
  const value=n=>Number.isFinite(Number(n))?Number(n).toFixed(3):'—';
  setText('rlLearned',value(e.learned_avg));
  setText('rlRandom',value(e.random_avg));
  const a=Number(e.learned_avg||0),b=Number(e.random_avg||0);
  const low=Math.min(a,b,0),high=Math.max(a,b,0),span=Math.max(.1,high-low);
  $('rlLearnedBar').style.width=`${Math.max(2,100*(a-low)/span)}%`;
  $('rlRandomBar').style.width=`${Math.max(2,100*(b-low)/span)}%`;
  setText('rlDetails',`${e.evaluation_episodes_per_actor||0} episodios de evaluación por personaje con semillas distintas del entrenamiento. Recompensa media en simulador, no tasa real de supervivencia.`);
  const recents=(report.recent_decisions||[]).slice(0,8);
  $('rlDecisions').innerHTML=recents.length?recents.map(d=>`<div class="rl-decision"><div><b>${escapeHTML(names(d.actor))}</b><small>${escapeHTML(d.state.replaceAll('|',' · '))}</small></div><span>${escapeHTML(d.action)}${d.reward===null?'':`<br><small>r = ${Number(d.reward).toFixed(2)}</small>`}</span></div>`).join(''):'<div class="mini-empty">Todavía no hay estrategias ejecutadas en esta temporada.</div>';
  const lock=rlControlsLocked();
  ['rlTrainBtn','rlEnabled','rlAlpha','rlGamma','rlEpsilon','rlEpisodes'].forEach(id=>$(id).disabled=lock);
}
function displayRLRangeValues(){
  for(const [input,output] of [['rlAlpha','rlAlphaValue'],['rlGamma','rlGammaValue'],['rlEpsilon','rlEpsilonValue']]){
    $(output).textContent=Number($(input).value).toFixed(2);
  }
}
async function loadRL(){
  try{renderRL(await api('/api/rl'));}
  catch(error){setText('rlStatus','SIN CONEXIÓN');console.warn('Laboratorio RL:',error.message);}
}
async function trainRL(){
  if(rlControlsLocked()){toast('Detén el episodio antes de entrenar.');return;}
  rlBusy=true;
  $('rlTrainBtn').textContent='ENTRENANDO EN EL SIMULADOR…';
  $('rlTrainBtn').disabled=true;
  try{
    const result=await api('/api/rl/train',{
      alpha:Number($('rlAlpha').value),gamma:Number($('rlGamma').value),
      epsilon:Number($('rlEpsilon').value),episodes:Number($('rlEpisodes').value)
    });
    renderRL(result);
    toast('Q-Learning entrenado y evaluado localmente. No se gastaron tokens.');
  }catch(error){toast('Error en entrenamiento: '+error.message);}
  finally{rlBusy=false;$('rlTrainBtn').textContent='↻ ENTRENAR Y EVALUAR';await loadRL();}
}
async function toggleRL(){
  if(rlControlsLocked())return;
  try{renderRL(await api('/api/rl/enabled',{enabled:$('rlEnabled').checked}));toast($('rlEnabled').checked?'Q-Learning activado':'Q-Learning desactivado');}
  catch(error){toast(error.message);await loadRL();}
}
$('rlTrainBtn').addEventListener('click',trainRL);
$('rlEnabled').addEventListener('change',toggleRL);
['rlAlpha','rlGamma','rlEpsilon'].forEach(id=>$(id).addEventListener('input',displayRLRangeValues));
loadRL();
setInterval(()=>{if($('technicalDetails').open)loadRL();},6500);
