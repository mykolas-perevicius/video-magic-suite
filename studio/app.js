'use strict';
const $ = id => document.getElementById(id);
const key = location.hash.slice(1) || sessionStorage.getItem('access');
if (key) sessionStorage.setItem('access', key);
history.replaceState(null, '', '/');
const clips = [], cards = new Map();
let motion, motionRevision = 0;
let clip, config, caption, active = false, cancel = false, revision = 0, timer;
let position = 50, points = [], auto = false, pending = 0, speed = 'balanced';

async function api(path, data = {}, file = null) {
  const headers = {Authorization: 'Bearer ' + key};
  if (file) headers['X-Filename'] = encodeURIComponent(file.name);
  const res = await fetch('/' + path, {
    method: 'POST', headers, body: file || JSON.stringify(data), redirect: 'error'
  });
  if (!res.ok) throw Error((await res.json()).error || 'This action is unavailable.');
  return ['frame','join'].includes(path) ? res.blob() : res.json();
}
function notice(reason = '') {
  $('notice').textContent = reason.message || reason;
  $('notice').hidden = !reason;
}
function status(message) { $('status').textContent = message; }
function clock(t) {
  return String(Math.floor(t/60)).padStart(2,'0') + ':' + (t%60).toFixed(2).padStart(5,'0');
}
function label(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}
function selected() {
  return [...cards].filter(([, card]) => card.box.checked).map(([site]) => site);
}
function refresh() {
  const count = selected().length;
  $('export').textContent = 'Export ' + (clips.length > 1 ? clips.length + ' clips' :
    count + (count === 1 ? ' format' : ' formats')) + '  →';
  $('export').disabled = active || !count || pending > 0;
  $('all').textContent = count === cards.size ? 'Deselect all' : 'Select all';
}
async function init() {
  config = await api('config');
  for (const name of Object.keys(config.presets)) {
    $('preset').add(new Option(name, 'saved:' + name));
  }
  for (const [site, [name, w, h]] of Object.entries(config.formats)) {
    const card = label('label', '');
    card.className = 'card';
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.checked = true;
    box.id = site;
    box.onchange = refresh;
    const canvas = document.createElement('canvas');
    card.append(canvas, box, label('strong', name), label('small', w + ' × ' + h));
    $('cards').append(card);
    cards.set(site, {box, canvas, ratio: w/h});
  }
  refresh();
}
const ready = init().catch(notice);

async function addFiles(files) {
  if (active) return;
  await ready;
  const videos = [...files].filter(f => /\.(mov|mp4|m4v|avi|webm|mkv)$/i.test(f.name));
  if (!videos.length) return notice('Select MP4, MOV, MKV, AVI or WebM clips.');
  const errors = [];
  pending++;
  refresh();
  for (const file of videos) {
    try {
      const item = await api('clip', {}, file);
      clips.push(item);
      $('queue').add(new Option(item.name, item.id));
      if (clips.length === 1) await select(item);
    } catch (err) { errors.push(file.name + ' — ' + err.message); }
  }
  pending--;
  $('queue').hidden = clips.length < 2;
  notice(errors.join('\n'));
  refresh();
}
async function collect(entry) {
  if (entry.isFile) return [await new Promise((ok, fail) => entry.file(ok, fail))];
  const reader = entry.createReader(), files = [];
  while (true) {
    const batch = await new Promise((ok, fail) => reader.readEntries(ok, fail));
    if (!batch.length) return files;
    for (const child of batch) files.push(...await collect(child));
  }
}
window.ondragover = e => { e.preventDefault(); document.body.classList.add('dragging'); };
window.ondragleave = e => { if (!e.relatedTarget) document.body.classList.remove('dragging'); };
window.ondrop = async e => {
  e.preventDefault();
  document.body.classList.remove('dragging');
  const entries = [...e.dataTransfer.items].map(x => x.webkitGetAsEntry?.()).filter(Boolean);
  try {
    const files = entries.length ? (await Promise.all(entries.map(collect))).flat() : e.dataTransfer.files;
    await addFiles(files);
  } catch (err) { notice(err); }
};
for (const id of ['files','directory']) {
  $(id).onchange = () => { addFiles([...$(id).files]); $(id).value = ''; };
}
$('add').onclick = $('browse').onclick = () => $('files').click();
$('folder').onclick = () => $('directory').click();
$('queue').onchange = () => select(clips.find(item => item.id === $('queue').value)).catch(notice);

function currentEdit() {
  return {start: +$('start').value, end: +$('end').value, seek: +$('seek').value,
          position, points, auto, focus: $('focus').value, caption, mode: $('mode').value};
}

function editFor(item) {
  if (clip === item) return currentEdit();
  return item.edit || {start: 0, end: item.duration, seek: item.duration/2,
                       position: 50, points: [], auto: false, focus: '50', mode: 'burn'};
}

async function select(item) {
  if (clip) clip.edit = currentEdit();
  const edit = editFor(item);
  clearTimeout(timer);
  motionRevision++;
  motion = null;
  clip = item;
  drawCuts();
  $('drop').hidden = true;
  $('editor').hidden = false;
  $('name').textContent = clip.name;
  $('spec').textContent = [clip.width + ' × ' + clip.height, clock(clip.duration),
    clip.audio ? clip.audio + ' audio' : 'Silent'].join('  ·  ');
  $('seek').max = clip.duration;
  $('total').textContent = clock(clip.duration);
  $('seek').value = edit.seek;
  $('start').value = edit.start;
  $('end').value = edit.end;
  $('focus').value = edit.focus;
  ({position, points, auto, caption} = edit);
  $('mode').value = edit.mode;
  $('captions').value = '';
  $('attach').textContent = caption?.name || '＋  Add SRT or VTT';
  $('clear').hidden = $('mode').hidden = !caption;
  drawPoints();
  await loadFrame();
  if (auto && clip === item) updateMotion();
}
async function loadFrame() {
  const n = ++revision, time = +$('seek').value;
  $('clock').textContent = clock(time);
  const blob = await api('frame', {id: clip.id, time});
  if (n !== revision) return;
  const old = $('frame').src;
  $('frame').src = URL.createObjectURL(blob);
  if (old) URL.revokeObjectURL(old);
  await $('frame').decode();
  paint();
}
function at(t) {
  if (!points.length) return position;
  const i = points.findIndex(([time]) => time >= t);
  if (i < 0) return points[points.length-1][1];
  if (!i) return points[0][1];
  const [a,x] = points[i-1], [b,y] = points[i];
  return x + (y-x)*(t-a)/(b-a);
}
$('seek').oninput = () => {
  clearTimeout(timer);
  $('clock').textContent = clock(+$('seek').value);
  position = at(+$('seek').value);
  paint();
  timer = setTimeout(() => loadFrame().catch(notice), 80);
};
function fit(w, h, ratio) {
  const width = Math.min(w, h*ratio), height = width/ratio;
  return [(w-width)/2, (h-height)/2, width, height];
}
function context(canvas) {
  canvas.width = 2*canvas.clientWidth;
  canvas.height = 2*canvas.clientHeight;
  const c = canvas.getContext('2d');
  c.scale(2,2);
  return c;
}
function paint() {
  const image = $('frame'), width = image.naturalWidth, height = image.naturalHeight;
  if (!width || !height) return;
  if (auto && motion) {
    const t = Math.max(0, +$('seek').value - +$('start').value)*motion.rate;
    const list = motion.positions, i = Math.min(Math.floor(t),list.length-1);
    position = 100*(list[i] + ((list[i+1] ?? list[i])-list[i])*(t-i));
  }
  const f = position/100, edge = Math.max(0,Math.min(.49,+$('crop').value/100));
  const usable = width*(1-2*edge);
  const canvas = $('overlay'), c = context(canvas);
  const [x,y,w,h] = fit(canvas.clientWidth, canvas.clientHeight, width/height);
  const px = x+w*(edge+(1-2*edge)*f), py = y+h/2;
  c.fillStyle = '#090c1299';
  c.fillRect(x,y,w*edge,h);
  c.fillRect(x+w*(1-edge),y,w*edge,h);
  c.lineWidth = 1.5;
  c.strokeStyle = '#c5fa72';
  c.setLineDash([5,5]);
  c.beginPath(); c.moveTo(px,y); c.lineTo(px,y+h); c.stroke();
  c.setLineDash([]);
  c.beginPath(); c.arc(px,py,12,0,2*Math.PI); c.fill(); c.stroke();
  c.fillStyle = '#c5fa72'; c.beginPath(); c.arc(px,py,4,0,2*Math.PI); c.fill();
  for (const {canvas: tile, ratio} of cards.values()) {
    const ctx = context(tile);
    const sw = Math.min(usable, height*ratio), sh = sw/ratio;
    const offset = auto ? Math.max(0,Math.min(usable-sw, usable*f-sw/2)) : (usable-sw)*f;
    ctx.drawImage(image, width*edge+offset, (height-sh)/2, sw, sh,
                  ...fit(tile.clientWidth, tile.clientHeight, ratio));
  }
  $('position').value = position;
  $('percent').textContent = Math.round(position) + '%';
}
window.onresize = paint;
function manual(value) {
  auto = false;
  position = value;
  $('focus').value = 'manual';
  if (points.length) addPoint();
  else drawPoints();
  paint();
}
function drag(e) {
  const rect = $('overlay').getBoundingClientRect();
  const [x,,w] = fit(rect.width,rect.height,$('frame').naturalWidth/$('frame').naturalHeight);
  const edge = +$('crop').value/100;
  manual(Math.round(100*Math.max(0,Math.min(1,((e.clientX-rect.left-x)/w-edge)/(1-2*edge)))));
}
$('overlay').onpointerdown = e => { $('overlay').setPointerCapture(e.pointerId); drag(e); };
$('overlay').onpointermove = e => { if ($('overlay').hasPointerCapture(e.pointerId)) drag(e); };
$('position').oninput = () => manual(+$('position').value);
async function updateMotion() {
  const rev = ++motionRevision;
  motion = null;
  if (!auto) return;
  $('points').textContent = 'Following motion…';
  try {
    const params = settings(clip);
    const track = await api('motion', {...params, sites:['tiktok']});
    if (!auto || rev !== motionRevision) return;
    motion = track;
    drawPoints();
    paint();
  } catch(err) { if (rev === motionRevision) notice(err); }
}
$('crop').oninput = paint;
for (const id of ['crop','start','end']) $(id).onchange = updateMotion;
$('focus').onchange = () => {
  auto = $('focus').value === 'auto';
  if ($('focus').value !== 'manual') {
    points = [];
    position = auto ? 50 : +$('focus').value;
  }
  drawPoints();
  updateMotion();
  paint();
};
function drawPoints() {
  $('points').replaceChildren();
  if (auto && motion) $('points').textContent = motion.uncertain
    ? 'Unsure in parts of this clip. Holding position where motion is unclear.'
    : 'Following motion. Scrub to review the crop.';
  points.forEach(([t,x], i) => {
    const chip = label('button', clock(t) + ' · ' + x + '%  ×');
    chip.title = 'Remove focus point';
    chip.onclick = () => { points.splice(i,1); drawPoints(); position=at(+$('seek').value); paint(); };
    $('points').append(chip);
  });
}
function addPoint() {
  auto = false;
  $('focus').value = 'manual';
  const time = +$('seek').value;
  points = points.filter(([t]) => t !== time);
  points.push([time, position]);
  points.sort((a,b) => a[0]-b[0]);
  drawPoints();
}
$('point').onclick = addPoint;
$('all').onclick = () => {
  const checked = selected().length !== cards.size;
  for (const {box} of cards.values()) box.checked = checked;
  refresh();
};
$('preset').onchange = () => {
  const choice = $('preset').value;
  if (!choice.startsWith('saved:')) { speed = choice; return; }
  const p = config.presets[choice.slice(6)];
  speed = p.preset || 'quality';
  $('crop').value = p.crop ?? 8;
  $('size').value = p.max_size ? p.max_size/1e6 : '';
  if (p.fps && ![...$('fps').options].some(o => +o.value===p.fps)) $('fps').add(new Option(p.fps,p.fps));
  $('fps').value = p.fps || 60;
  points = [];
  auto = p.focus === 'auto';
  position = auto ? 50 : parseFloat(p.focus ?? '50');
  $('focus').value = auto ? 'auto' : 'manual';
  const any = [...cards.keys()].some(k => p[k]);
  for (const [k,{box}] of cards) box.checked = p.all_formats || !any || !!p[k];
  drawPoints(); updateMotion(); refresh(); paint();
};
$('attach').onclick = () => $('captions').click();
$('captions').onchange = async () => {
  const file = $('captions').files[0];
  if (!file) return;
  pending++; refresh();
  try {
    const owner = clip;
    const uploaded = await api('caption', {}, file);
    if (owner !== clip) { owner.edit.caption = uploaded; return; }
    caption = uploaded;
    $('attach').textContent = caption.name;
    $('clear').hidden = $('mode').hidden = false;
  } catch(err) { notice(err); }
  finally { pending--; refresh(); }
};
$('clear').onclick = () => {
  caption = null;
  $('captions').value = '';
  $('attach').textContent = '＋  Add SRT or VTT';
  $('clear').hidden = $('mode').hidden = true;
};
function settings(item) {
  const {start, end, points, auto, position, caption, mode} = editFor(item);
  if (!(end > start && end <= item.duration)) throw Error('Trim must end after the start and inside this clip.');
  if (points.some(([t]) => t < start || t > end)) throw Error('Move or remove focus points outside the trim.');
  const saved = $('preset').value.startsWith('saved:') ? $('preset').value.slice(6) : null;
  return {id:item.id, preset:speed, saved, sites:selected(), fps:+$('fps').value, crop:+$('crop').value,
    trim:start || end!==item.duration ? [start,end] : null, size:+$('size').value,
    focus:auto ? 'auto' : position, points:points.map(([t,x])=>[+(t-start).toFixed(6),x]),
    cuts:(item.cuts || []).filter(c => c.accepted).map(c => c.range),
    caption:caption?.id, mode, check:$('check').checked};
}
function report(item, r) {
  const article = document.createElement('article');
  article.append(label('strong', r.scope), label('p', item.name + ' · ' + r.summary));
  for (const message of r.messages.length ? r.messages : ['No issues found in these checks.'])
    article.append(label('p',message));
  const details = document.createElement('details');
  details.append(label('summary', 'Source checked ' + r.date), label('p', r.source));
  article.append(details);
  $('reports').append(article);
  $('result').hidden = false;
}
$('back').onclick = () => $('editor').scrollIntoView();
$('cancel').onclick = async () => {
  cancel = true;
  try { await api('cancel'); } catch(err) { notice(err); }
};
$('export').onclick = async () => {
  active = true; cancel = false;
  $('export').hidden = true; $('busy').hidden = false;
  $('result').hidden = true; $('reports').replaceChildren();
  $('progress').value = 0;
  const errors = [], done = [];
  notice(); status('Preparing export');
  const jobs = clips.map(item => {
    try { return [item, settings(item)]; }
    catch(err) { errors.push(item.name + ' — ' + err.message); return [item,null]; }
  });
  try {
    for (const [i,[item,params]] of jobs.entries()) {
      if (cancel) break;
      if (!params) continue;
      try {
        await api('export', params);
        if (cancel) await api('cancel');
        while (true) {
          const result = await api('status');
          $('progress').value = (i*100+result.percent)/jobs.length;
          status(item.name + ' · ' + result.percent + '%\n' + result.message);
          if (result.status === 'done') {
            result.reports.forEach(r => report(item,r));
            done.push([result.message, ...result.warnings].join('\n')); break;
          }
          if (result.status === 'failed') throw Error(result.message);
          if (result.status === 'cancelled') break;
          await new Promise(resolve => setTimeout(resolve,230));
        }
      } catch(err) { errors.push(item.name + ' — ' + err.message); }
    }
    notice(errors.join('\n'));
    status((cancel ? 'Export cancelled\n' : '') + done.join('\n'));
    if (done.length && !$('result').hidden) $('result').scrollIntoView({block:'end'});
  } finally {
    active = false;
    $('busy').hidden = true; $('export').hidden = false; refresh();
  }
};

// Suggestions and accepted ranges belong to one clip's trimmed timeline.
let auditionId = 0;
function closePreview() {
  auditionId++;
  $('listen').pause();
  $('audition').hidden = true;
  for (const id of ['before','after','listen']) {
    URL.revokeObjectURL($(id).src);
    $(id).removeAttribute('src');
  }
}
function analysisParams() {
  return {id:clip.id, sites:['instagram'], preset:'fast', fps:+$('fps').value, crop:0,
          focus:50, trim:[+$('start').value,+$('end').value]};
}
async function audition([a,b]) {
  closePreview();
  const n = auditionId, params = analysisParams(), [start] = params.trim;
  const blobs = await Promise.all([
    api('frame', {id:clip.id, time:start+Math.max(0,a-.05)}),
    api('frame', {id:clip.id, time:start+b}),
    api('join', {...params, join:[a,b]})
  ]);
  if (n !== auditionId) return;
  ['before','after','listen'].forEach((id,i) => { $(id).src = URL.createObjectURL(blobs[i]); });
  $('audition').hidden = false;
  $('listen').play().catch(() => {}); // Native controls remain available if autoplay is blocked.
}
function drawCuts() {
  closePreview();
  $('cuts').replaceChildren();
  const cuts = clip.cuts || [];
  const seconds = cuts.reduce((sum,c) => sum + (c.accepted ? c.range[1]-c.range[0] : 0), 0);
  $('cutNote').textContent = !clip.cuts ? 'Preview each join. Only accepted cuts affect export.' :
    !cuts.length ? 'No long silences found across all playable tracks.' :
    cuts.length + ' suggested · ' + seconds.toFixed(2) + ' s accepted for removal';
  for (const cut of cuts) {
    const [a,b] = cut.range;
    const offset = +$('start').value;
    const row = label('div','');
    row.className = 'row';
    const preview = label('button','Preview join');
    preview.onclick = () => audition(cut.range).catch(notice);
    const accept = label('button',cut.accepted ? 'Undo cut' : 'Accept cut');
    accept.setAttribute('aria-pressed', String(cut.accepted));
    accept.onclick = () => { cut.accepted = !cut.accepted; drawCuts(); };
    row.append(label('span',clock(offset+a)+' – '+clock(offset+b)),preview,accept);
    $('cuts').append(row);
  }
}
$('scan').onclick = async () => {
  const item = clip, previous = item.cuts, params = analysisParams();
  $('scan').disabled = true;
  $('scan').textContent = 'Listening…';
  try {
    const ranges = await api('tighten',params);
    const edit = editFor(item);
    if (previous !== item.cuts || edit.start !== params.trim[0] || edit.end !== params.trim[1]
        || params.fps !== +$('fps').value) return;
    item.cuts = ranges.map(range => ({range, accepted:previous?.some(c =>
      c.accepted && c.range[0]===range[0] && c.range[1]===range[1]) || false}));
    if (clip === item) drawCuts();
  } catch(err) { notice(err); }
  finally { $('scan').disabled = false; $('scan').textContent = 'Find long silences'; }
};
for (const id of ['start','end','fps','preset']) {
  $(id).addEventListener('input', () => {
    if (id === 'fps' || id === 'preset') clips.forEach(item => { item.cuts = null; });
    else clip.cuts = null;
    drawCuts();
  });
}
