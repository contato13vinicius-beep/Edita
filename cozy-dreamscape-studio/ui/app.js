const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
const api=(u,b,m)=>fetch(u,b===undefined?{}:{method:m||'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}).then(r=>r.json());
const DURS=[["30 min",1800],["1 hora",3600],["2 horas",7200],["3 horas",10800],["4 horas",14400],["8 horas",28800],["10 horas",36000],["12 horas",43200],["Personalizada","c"]];
const QS={fast:["Fast Export","Repetição direta (stream copy) sempre que possível. Se algo precisar mudar, recodifica só o clipe curto com preset rápido/GPU."],balanced:["Balanced Quality","Equilíbrio entre qualidade, tamanho e velocidade (CRF moderado, GPU quando disponível)."],max:["Maximum Quality","Prioriza qualidade visual (CRF baixo, preset lento, somente CPU)."]};
const NAV=[["video","Vídeo"],["dur","Duração e loop"],["mus","Música"],["amb","Sons ambientes"],["exp","Exportação"],["yt","YouTube"],["proj","Projetos"]];
let X=null,ST=defState(),JOB=null,timer=null;
function defState(){return{video:null,dur:3600,cust:[1,0],lmode:'auto',lxf:1.5,music:[],nomusic:false,shuf:false,norm:true,keepa:false,mdb:-2,mxf:6,fin:3,fout:6,
 amb:[],q:'balanced',res:'original',fps:'original',codec:'h264',hwp:'auto',outdir:'',outname:'Cozy_Dreamscape_Christmas_Village_1Hour.mp4',theme:'Christmas Village',chan:'Cozy Dreamscape',hash:'',tags:'',project:null}}
const fmtT=s=>{if(s==null)return'–';s=Math.round(s);const h=Math.floor(s/3600),m=Math.floor(s%3600/60);return(h?h+'h ':'')+(m||h?String(m).padStart(2,'0')+'m ':'')+String(s%60).padStart(2,'0')+'s'};
const fmtB=b=>b==null?'–':b>=1e9?(b/1e9).toFixed(2)+' GB':(b/1e6).toFixed(0)+' MB';
const durS=()=>ST.dur==='c'?Math.max(10,(+$('#ch').value||0)*3600+(+$('#cm').value||0)*60):ST.dur;
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function tab(n){$$('.tab').forEach(t=>t.classList.toggle('on',t.id==='t-'+n));$$('#nav button').forEach(b=>b.classList.toggle('on',b.dataset.n===n))}
// ---- upload com progresso
function upload(file,kind,cb){return new Promise((ok,err)=>{const x=new XMLHttpRequest();x.open('POST'+'','/api/upload?kind='+kind+'&name='+encodeURIComponent(file.name));
 x.upload.onprogress=e=>cb&&cb(e.loaded/e.total);x.onload=()=>{const j=JSON.parse(x.responseText);j.error?err(j.error):ok(j)};x.onerror=()=>err('Falha no upload');x.send(file)})}
function dropzone(el,input,fn){el.onclick=()=>input.click();['dragover','dragenter'].forEach(e=>el.addEventListener(e,ev=>{ev.preventDefault();el.classList.add('hov')}));
 ['dragleave','drop'].forEach(e=>el.addEventListener(e,ev=>{ev.preventDefault();el.classList.remove('hov')}));el.addEventListener('drop',ev=>fn([...ev.dataTransfer.files]));input.onchange=()=>{fn([...input.files]);input.value=''}}
// ---- vídeo
async function setVideo(v){ST.video=v;showVideo();save()}
function showVideo(){const v=ST.video;$('#vinfo').style.display=v?'block':'none';if(!v){refresh();return}
 $('#vplayer').src='/api/media?path='+encodeURIComponent(v.path);
 $('#kv').innerHTML=[[v.width+'×'+v.height,'resolução'],[(+v.fps).toFixed(2)+' fps','FPS'],[fmtT(v.duration),'duração'],[fmtB(v.size),'tamanho']].map(([a,b])=>`<div><b>${a}</b><span>${b}</span></div>`).join('')+
  [[v.codec.toUpperCase()+' · '+v.pix_fmt,'codec'],[((v.bitrate||0)/1e6).toFixed(1)+' Mbps','bitrate'],[v.frames+' frames','quadros'],[v.has_audio?v.audio_codec:'sem áudio','áudio']].map(([a,b])=>`<div><b>${a}</b><span>${b}</span></div>`).join('');
 const a=v.analysis||{};$('#an').innerHTML=a.verdict?`<span class="pill ${{perfect:'ok',good:'ok',duplicate:'warn',bad:'bad'}[a.verdict]||'warn'}">Emenda do loop: ${{perfect:'perfeita',good:'boa',duplicate:'frame repetido',bad:'com salto'}[a.verdict]} (${a.ratio}× o normal)</span> <span class="hint">${a.message}</span>`:'';
 $('#thr').max=Math.floor(v.duration);refresh()}
async function loadVideoFile(f){const dz=$('#dz');dz.innerHTML='Enviando… 0%';try{const j=await upload(f,'video',p=>dz.innerHTML='Enviando… '+Math.round(p*100)+'%');await setVideo(j)}catch(e){alert(e)}dz.innerHTML='🎞️ Arraste um vídeo MP4, MOV ou WebM aqui<br><span class="hint">ou clique para escolher · o original nunca é alterado</span>'}
// ---- música
function renderMus(){const b=$('#mlist');b.innerHTML=ST.music.length?'':'<div class="hint">Nenhuma música. Arraste arquivos acima.</div>';
 ST.music.forEach((m,i)=>{const d=document.createElement('div');d.className='item';d.innerHTML=`<span>${i+1}</span><div class="n" title="${esc(m.path)}">${esc(m.title||m.name)} <span class="hint">${fmtT(m.duration)}</span></div><span><button class="b">↑</button><button class="b">↓</button></span><button class="b red">✕</button>`;
  const [u,dn]=d.querySelectorAll('span button'),x=d.querySelector('.red');u.onclick=()=>{if(i){[ST.music[i-1],ST.music[i]]=[ST.music[i],ST.music[i-1]];renderMus();save()}};dn.onclick=()=>{if(i<ST.music.length-1){[ST.music[i+1],ST.music[i]]=[ST.music[i],ST.music[i+1]];renderMus();save()}};x.onclick=()=>{ST.music.splice(i,1);renderMus();save()};b.appendChild(d)});refresh()}
async function addMusic(files){for(const f of files){try{ST.music.push(await upload(f,'music'))}catch(e){alert(f.name+': '+e)}renderMus()}save()}
function renderAmb(){const b=$('#alist');b.innerHTML='';ST.amb.forEach((a,i)=>{const d=document.createElement('div');d.className='item';d.style.gridTemplateColumns='auto 1fr 150px auto';
 d.innerHTML=`<input type="checkbox" ${a.on?'checked':''}><div class="n">${esc(a.label||a.name.replace(/_/g,' '))}</div><input type="range" min="-30" max="12" value="${a.db}" title="${a.db} dB"><button class="b">▶</button><audio src="/api/media?path=${encodeURIComponent(a.path)}" loop></audio>`;
 const[cb,rg]=d.querySelectorAll('input'),bt=d.querySelector('button'),au=d.querySelector('audio');cb.onchange=()=>{a.on=cb.checked;save();refresh()};rg.oninput=()=>{a.db=+rg.value;rg.title=a.db+' dB';save()};
 bt.onclick=()=>{if(au.paused){$$('audio').forEach(x=>x.pause());au.play();bt.textContent='⏸'}else{au.pause();bt.textContent='▶'}};b.appendChild(d)});refresh()}
// ---- cfg
function cfg(){const v=ST.video;const amb=ST.amb.filter(a=>a.on).map(a=>({path:a.path,gain_db:a.db}));
 return{video:{path:v&&v.path},duration_s:durS(),out_dir:$('#outdir').value,out_name:$('#outname').value,project:ST.project,
  loop:{mode:ST.lmode,xfade_s:ST.lxf,verdict:v&&v.analysis&&v.analysis.verdict},export:{res:ST.res,fps:ST.fps,codec:ST.codec,quality:ST.q,hw:ST.hwp},
  audio:{keep_original:ST.keepa,music:ST.nomusic?[]:ST.music.map(m=>({path:m.path,title:m.title})),music_db:ST.mdb,xfade:ST.mxf,shuffle:ST.shuf,normalize:ST.norm,fade_in:ST.fin,fade_out:ST.fout,ambience:amb},state:JSON.parse(JSON.stringify(ST))}}
function readUI(){ST.lmode=$('#lmode').value;ST.lxf=+$('#lxf').value;ST.nomusic=$('#nomusic').checked;ST.shuf=$('#shuf').checked;ST.norm=$('#norm').checked;ST.keepa=$('#keepa').checked;
 ST.mdb=+$('#mdb').value;ST.mxf=+$('#mxf').value;ST.fin=+$('#fin').value;ST.fout=+$('#fout').value;ST.res=$('#res').value;ST.fps=$('#fps').value;ST.codec=$('#codec').value;ST.hwp=$('#hwp').value;
 ST.outdir=$('#outdir').value;ST.outname=$('#outname').value;ST.theme=$('#ytheme').value;ST.chan=$('#ychan').value;ST.hash=$('#yhash').value;ST.tags=$('#ytags').value;ST.cust=[+$('#ch').value,+$('#cm').value]}
function writeUI(){$('#lmode').value=ST.lmode;$('#lxf').value=ST.lxf;$('#nomusic').checked=ST.nomusic;$('#shuf').checked=ST.shuf;$('#norm').checked=ST.norm;$('#keepa').checked=ST.keepa;
 $('#mdb').value=ST.mdb;$('#mxf').value=ST.mxf;$('#fin').value=ST.fin;$('#fout').value=ST.fout;$('#res').value=ST.res;$('#fps').value=ST.fps;$('#codec').value=ST.codec;$('#hwp').value=ST.hwp;
 $('#outdir').value=ST.outdir||X.default_out;$('#outname').value=ST.outname;$('#ytheme').value=ST.theme;$('#ychan').value=ST.chan;$('#yhash').value=ST.hash;$('#ytags').value=ST.tags;$('#ch').value=ST.cust[0];$('#cm').value=ST.cust[1];$('#pname').value=(ST.project&&ST.project.name)||'';
 drawDurs();drawQ();renderMus();renderAmb();showVideo();labels()}
function labels(){[['mdb','v1',x=>x+' dB'],['mxf','v2',x=>x+' s'],['fin','v3',x=>x+' s'],['fout','v4',x=>x+' s'],['lxf','vxf',x=>(+x).toFixed(1)+' s']].forEach(([i,v,f])=>$('#'+v).textContent=f($('#'+i).value));$('#cust').style.display=ST.dur==='c'?'flex':'none'}
function save(){try{readUI();localStorage.setItem('cozy_state',JSON.stringify(ST))}catch(e){}}
function drawDurs(){$('#durs').innerHTML='';DURS.forEach(([l,v])=>{const c=document.createElement('span');c.className='chip'+(ST.dur===v?' on':'');c.textContent=l;c.onclick=()=>{ST.dur=v;drawDurs();labels();save();refresh()};$('#durs').appendChild(c)})}
function drawQ(){const b=$('#qc');b.innerHTML='';for(const k in QS){const d=document.createElement('div');d.className='qc'+(ST.q===k?' on':'');d.innerHTML=`<b>${QS[k][0]}</b><div class="hint">${QS[k][1]}</div>`;d.onclick=()=>{ST.q=k;drawQ();save();refresh()};b.appendChild(d)}}
// ---- plano / estimativa
function refresh(){readUI();const v=ST.video,D=durS();$('#sdur').textContent=fmtT(D);const fr=X?X.free_gb:null;$('#sfree').textContent=fr!=null?fr+' GB':'–';
 let meth='–',est=null,notes=[];
 if(v){const ch=[];let tw=v.width,th=v.height;if(ST.res!=='original'){const h=+ST.res;if(h<v.height){ch.push('resolução');th=h;tw=Math.round(v.width*h/v.height/2)*2}else if(h>v.height)notes.push('sem upscale: resolução original mantida')}
  if(ST.fps!=='original'&&Math.abs(+ST.fps-v.fps)>.01)ch.push('FPS');if(v.codec!==(ST.codec==='h264'?'h264':'hevc')||v.pix_fmt!=='yuv420p')ch.push('codec');
  const vd=v.analysis&&v.analysis.verdict;if(ST.lmode==='crossfade'||(ST.lmode==='auto'&&(vd==='bad'||vd==='duplicate')))ch.push('crossfade');
  meth=ch.length?'Recodifica o clipe do loop ('+ch.join(', ')+') e repete':'Repetição direta · sem recompressão';
  let br=v.bitrate||0;if(ch.length&&(ch.includes('resolução')||ch.includes('codec')))br=Math.min(br,{fast:25,balanced:35,max:50}[ST.q]*1e6*tw*th/(3840*2160));if(ST.codec==='h265'&&ch.includes('codec'))br*=.6;
  est=D*br/8+((ST.music.length&&!ST.nomusic)||ST.amb.some(a=>a.on)||ST.keepa?D*224e3/8:0)}
 $('#smeth').textContent=meth;$('#ssize').textContent=est?'≈ '+fmtB(est):'–';
 const warn=est&&fr&&est/1e9>fr*0.98?'<span class="pill bad">⚠ espaço insuficiente</span>':'';
 $('#plan').innerHTML=`<b style="color:var(--g2)">Plano:</b> ${meth}${notes.length?'<br><span class="hint">'+notes.join(' · ')+'</span>':''}<br><span class="hint">Tamanho estimado: ${est?fmtB(est):'–'} · livre: ${fr??'–'} GB</span> ${warn}`;
 $('#bexp').disabled=!v||!!(JOB&&JOB.status==='running');$('#bprevloop').disabled=!v;$('#thv').textContent=fmtT(+$('#thr').value)}
// ---- jobs
async function startJob(mode){save();const c=cfg();if(!c.video.path)return alert('Carregue um vídeo primeiro.');if(mode==='export'){const nm=c.audio.music.length||c.audio.ambience.length||c.audio.keep_original;if(!nm&&!confirm('Nenhum áudio selecionado. Exportar sem som?'))return}
 const r=await api('/api/jobs',{mode,cfg:c});if(r.error)return alert(r.error);JOB={id:r.id,mode,status:'running'};$('#jp').style.display='block';$('#bcancel').style.display=mode==='export'||mode==='preview'?'block':'none';$('#jres').innerHTML='';poll(true)}
async function poll(first){clearTimeout(timer);if(!JOB)return;const js=await api('/api/jobs');const j=js.find(x=>x.id===JOB.id);if(!j)return;JOB=j;
 $('#jpct').textContent=Math.round(j.pct*100)+'%';$('#jbar').style.width=j.pct*100+'%';$('#jst').textContent={analise:'Analisando',loop:'Preparando loop',audio:'Mixando áudio',mux:'Montando vídeo',validate:'Validando',done:'Concluído',error:'Erro'}[j.stage]||j.stage;
 $('#jel').textContent=fmtT(j.elapsed);$('#jeta').textContent=j.status==='running'?fmtT(j.eta):'–';$('#jwr').textContent=j.written?fmtB(j.written)+(j.est?' / '+fmtB(j.est):''):'–';$('#jmsg').textContent=j.msg||'';
 if(j.status==='running'){timer=setTimeout(poll,1000);$('#bexp').disabled=true;$('#bcancel').style.display='block';return}
 $('#bcancel').style.display='none';$('#bexp').disabled=false;
 if(j.status==='done'){$('#jbar').style.width='100%';const r=j.result||{},val=r.validation||{};
  $('#jres').innerHTML=`<div class="pill ${val.ok?'ok':'bad'}">${val.ok?'✔ Arquivo validado':'⚠ Verifique a validação'}</div> <span class="hint">${fmtB(r.size)} · ${r.encoder||''}</span><div class="hint" style="margin-top:6px">${(val.checks||[]).map(c=>(c.ok?'✔ ':'✖ ')+esc(c.msg)).join('<br>')}</div><div class="hint" style="margin-top:6px;word-break:break-all">${esc(j.output)}</div>`+(j.mode==='preview'?'':`<a href="/api/download?path=${encodeURIComponent(j.output)}"><button class="b" style="margin-top:6px">Baixar</button></a>`);
  if(j.mode==='preview'||j.output.length){const v=$(j.mode==='preview'?'#lprev':'#rv');if(j.mode==='preview'){tab('dur')}v.style.display='block';v.src='/api/media?path='+encodeURIComponent(j.output);}
  X=await api('/api/state?out_dir='+encodeURIComponent($('#outdir').value));renderHist();$('#sfree').textContent=X.free_gb+' GB'}
 else if(j.status==='error')$('#jres').innerHTML=`<div class="pill bad">Erro</div> <span class="hint">${esc(j.error||'')}</span>`;
 else $('#jres').innerHTML='<div class="pill warn">Cancelado</div>'}
// ---- projetos / histórico
function renderLists(){const L=(el,arr,kind)=>{const b=$(el);b.innerHTML=arr.length?'':'<div class="hint">Nada salvo ainda.</div>';arr.forEach(p=>{const d=document.createElement('div');d.className='item';d.style.gridTemplateColumns='1fr auto auto auto';
  d.innerHTML=`<div class="n">${esc(p.name)} <span class="hint">${new Date(p.updated*1000).toLocaleString()}</span></div><button class="b">Abrir</button>${kind==='projects'?'<button class="b">Duplicar</button>':'<span></span>'}<button class="b red">✕</button>`;
  const[o,du,x]=d.querySelectorAll('button');o.onclick=async()=>{const j=await api(`/api/${kind}/${p.id}`);if(kind==='projects'){ST={...defState(),...j.state};ST.project={id:p.id,name:j.name};writeUI();save()}else{ST.music=j.music;renderMus();save()}};
  du.onclick=async()=>{if(kind==='projects'){await api('/api/projects/dup',{id:p.id});await reload()}};x.onclick=async()=>{if(confirm('Excluir?')){await fetch(`/api/${kind}/${p.id}`,{method:'DELETE'});await reload()}};b.appendChild(d)})};
 L('#plist',X.projects,'projects');L('#pllist',X.playlists,'playlists');$('#presel').innerHTML=Object.keys(X.presets).map(k=>`<option>${k}</option>`).join('');renderHist()}
function renderHist(){const b=$('#hist');b.innerHTML=X.history.length?'':'<div class="hint">Nenhuma exportação ainda.</div>';X.history.forEach(h=>{const d=document.createElement('div');d.className='item';d.style.gridTemplateColumns='1fr auto';
 d.innerHTML=`<div class="n" title="${esc(h.output||'')}">${h.ok?'✔':'⚠'} ${esc(h.name)} <span class="hint">${fmtT(h.duration_s)} · ${fmtB(h.size)} · ${new Date(h.time*1000).toLocaleString()}</span></div><button class="b">Reutilizar config</button>`;
 d.querySelector('button').onclick=()=>{if(h.cfg&&h.cfg.state){ST={...defState(),...h.cfg.state};writeUI();save();tab('exp')}};b.appendChild(d)})}
async function reload(){X=await api('/api/state?out_dir='+encodeURIComponent($('#outdir').value||''));renderLists()}
function applyPreset(n){const p=X.presets[n];if(!p)return;ST.amb.forEach(a=>{const f=p.ambience.find(x=>x.name===a.name);a.on=!!f;if(f)a.db=f.db});ST.mdb=p.music_db;ST.mxf=p.xfade;ST.theme=p.theme;ST.hash=p.hashtags;ST.tags=p.tags;writeUI();save()}
// ---- init
(async function(){X=await api('/api/state');try{ST={...defState(),...JSON.parse(localStorage.getItem('cozy_state')||'{}')}}catch(e){}
 $('#nav').innerHTML=NAV.map(([k,l])=>`<button data-n="${k}">${l}</button>`).join('');$$('#nav button').forEach(b=>b.onclick=()=>tab(b.dataset.n));tab('video');
 const known=new Set(ST.amb.map(a=>a.name));X.ambience.forEach(a=>{if(!known.has(a.name))ST.amb.push({...a,on:false,db:-6})});ST.amb=ST.amb.filter(a=>X.ambience.some(b=>b.name===a.name)||a.custom);
 const tp=X.templates;$('#tt').value=tp.title;$('#td').value=tp.description;$('#tg').value=tp.tags;
 writeUI();renderLists();
 $('#hwinfo').textContent=X.hw.available.length?'GPU detectada: '+X.hw.available.join(', ')+' — usada no Fast/Balanced quando for recodificar.':'Nenhuma aceleração por hardware detectada: a CPU (x264/x265) será usada. '+(X.hw.ffmpeg||'');
 dropzone($('#dz'),$('#fv'),f=>f[0]&&loadVideoFile(f[0]));dropzone($('#dzm'),$('#fm'),addMusic);
 $('#vuse').onclick=async()=>{const r=await api('/api/usepath',{path:$('#vpath').value});r.error?alert(r.error):setVideo(r)};
 $('#aadd').onclick=()=>$('#fa').click();$('#fa').onchange=async e=>{for(const f of e.target.files){try{const j=await upload(f,'ambience');ST.amb.push({name:f.name,label:f.name,path:j.path,on:true,db:-6,custom:true})}catch(x){alert(x)}}renderAmb();save()};
 $$('input,select').forEach(i=>{if(!i.type||i.type!=='file')i.addEventListener('input',()=>{labels();save();refresh()})});
 $('#bexp').onclick=()=>startJob('export');$('#bprevloop').onclick=()=>{startJob('preview')};$('#bcancel').onclick=()=>api('/api/jobs/'+JOB.id+'/cancel',{});
 $('#browse').onclick=()=>{ls($('#outdir').value||X.default_out);$('#modal').classList.add('on')};$('#mx').onclick=()=>$('#modal').classList.remove('on');$('#mok').onclick=()=>{$('#outdir').value=$('#mpath').dataset.p;$('#modal').classList.remove('on');save();reload()};
 $('#outdir').onchange=async()=>{const r=await api('/api/free?path='+encodeURIComponent($('#outdir').value));X.free_gb=r.free_gb;refresh()};
 $('#psave').onclick=async()=>{readUI();const n=$('#pname').value||'Projeto';const r=await api('/api/projects',{id:ST.project&&ST.project.id,data:{name:n,state:ST}});ST.project={id:r.id,name:n};save();reload()};
 $('#psavenew').onclick=async()=>{readUI();const n=$('#pname').value||'Projeto';const r=await api('/api/projects',{data:{name:n,state:ST}});ST.project={id:r.id,name:n};save();reload()};
 $('#preapply').onclick=()=>applyPreset($('#presel').value);$('#presave').onclick=async()=>{const n=$('#prename').value;if(!n)return;readUI();await api('/api/presets',{name:n,preset:{ambience:ST.amb.filter(a=>a.on).map(a=>({name:a.name,db:a.db})),music_db:ST.mdb,xfade:ST.mxf,theme:ST.theme,hashtags:ST.hash,tags:ST.tags}});reload()};
 $('#plsave').onclick=async()=>{await api('/api/playlists',{data:{name:$('#plname').value||'Playlist',music:ST.music}});reload()};
 // YouTube
 $('#tsave').onclick=async()=>{await api('/api/templates',{title:$('#tt').value,description:$('#td').value,tags:$('#tg').value,channel:$('#ychan').value});alert('Modelos salvos.')};
 let CH='';$('#ychap').onclick=async()=>{if(!ST.music.length)return alert('Adicione músicas primeiro.');const r=await api('/api/yt/chapters',{music:ST.music,duration_s:durS(),xfade:ST.mxf,shuffle:ST.shuf,first_cycle:$('#ycyc').checked});CH=r.text;$('#ymsg').textContent=r.chapters.length+' capítulos gerados.'};
 $('#ygen').onclick=async()=>{readUI();const r=await api('/api/yt/generate',{tpl:{title:$('#tt').value,description:$('#td').value,tags:$('#tg').value,channel:ST.chan},theme:ST.theme,duration_s:durS(),chapters:CH,hashtags:ST.hash,tags:ST.tags});$('#ot').value=r.title;$('#od').value=r.description;$('#og').value=r.tags};
 $('#ysave').onclick=async()=>{const r=await api('/api/yt/save',{out_dir:$('#outdir').value,name:$('#outname').value.replace(/\.mp4$/i,''),parts:{title:$('#ot').value,description:$('#od').value,tags:$('#og').value,hashtags:ST.hash}});$('#ymsg').textContent=r.error||'Salvo: '+r.path};
 $('#thr').oninput=refresh;$('#thgo').onclick=async()=>{if(!ST.video)return alert('Carregue um vídeo.');const r=await api('/api/thumbnail',{video:ST.video.path,t:+$('#thr').value,out_dir:$('#outdir').value,name:$('#outname').value.replace(/\.mp4$/i,'')});if(r.error)return alert(r.error);const i=$('#thimg');i.style.display='block';i.src='/api/media?path='+encodeURIComponent(r.path);$('#ymsg').textContent='Thumbnail salvo: '+r.path};
 refresh()})();
async function ls(p){const r=await api('/api/ls?path='+encodeURIComponent(p));$('#mpath').textContent=r.path;$('#mpath').dataset.p=r.path;const b=$('#mdirs');b.innerHTML='';const up=document.createElement('div');up.className='dir';up.textContent='⬆ ..';up.onclick=()=>ls(r.parent);b.appendChild(up);
 r.dirs.forEach(d=>{const e=document.createElement('div');e.className='dir';e.textContent='📁 '+d;e.onclick=()=>ls(r.path+'/'+d);b.appendChild(e)})}
