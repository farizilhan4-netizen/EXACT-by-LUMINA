const $ = id => document.getElementById(id);
const MAIN = {java: 'com/exact/exam/Main.java', cpp: 'main.cpp', python: 'main.py'};
const EXT = {java: ['java'], cpp: ['cpp', 'h', 'hpp'], python: ['py']};
const LABEL = {java: 'Java', cpp: 'C++', python: 'Python'};
const source = $('source'), paint = $('paint'), gutter = $('gutter');
let language = $('language').value;
let drafts = structuredClone(CONFIG.starters);
try { Object.assign(drafts, JSON.parse(localStorage.getItem(CONFIG.key)) || {}); } catch (e) {}
let current, attached = {};

const files = () => drafts[language];
const save = () => { try { localStorage.setItem(CONFIG.key, JSON.stringify(drafts)); } catch (e) {} };
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function fileButton(path, label) {
  const b = el('button', label, path === current ? 'on' : '');
  b.type = 'button';
  b.onclick = () => open(path);
  return b;
}
function drawTree() {
  const groups = {};
  Object.keys(files()).sort().forEach(path => {
    const cut = path.lastIndexOf('/');
    (groups[path.slice(0, Math.max(cut, 0))] ||= []).push(path);
  });
  $('tree').replaceChildren(el('div', '▾ src'));
  for (const [folder, paths] of Object.entries(groups)) {
    if (folder) $('tree').append(el('div', '\u00a0\u00a0▾ ' + folder.replaceAll('/', '.')));
    paths.forEach((path, i) => {
      const row = el('div', '\u00a0\u00a0\u00a0\u00a0' + (i === paths.length - 1 ? '└─ ' : '├─ '));
      row.append(fileButton(path, path.split('/').pop()));
      $('tree').append(row);
    });
  }
  $('tabs').replaceChildren(...Object.keys(files()).map(p => fileButton(p, p.split('/').pop())));
}
function highlight() {
  const words = language === 'python'
    ? 'def|return|if|elif|else|for|while|in|import|from|class|print|try|except|raise|not|and|or|None|True|False'
    : 'package|import|public|private|static|void|class|int|long|double|boolean|char|return|new|if|else|for|while|include|using|namespace|auto|const';
  const comment = language === 'python' ? '#.*' : '\\/\\/.*';
  const pattern = new RegExp('(' + comment + ')|("(?:\\\\.|[^"\\\\\\n])*"|\'(?:\\\\.|[^\'\\\\\\n])*\')|\\b(' + words + ')\\b', 'g');
  const text = source.value + '\n';
  const out = [];
  let last = 0;
  for (const m of text.matchAll(pattern)) {
    out.push(text.slice(last, m.index), el('span', m[0], m[1] ? 'cm' : m[2] ? 'st' : 'kw'));
    last = m.index + m[0].length;
  }
  out.push(text.slice(last));
  paint.replaceChildren(...out);
  gutter.textContent = source.value.split('\n').map((_, i) => i + 1).join('\n');
  sync();
}
function sync() {
  paint.scrollTop = gutter.scrollTop = source.scrollTop;
  paint.scrollLeft = source.scrollLeft;
}
function open(path) {
  current = path;
  source.value = files()[path];
  drawTree();
  highlight();
}
function openFirst() { open(MAIN[language] in files() ? MAIN[language] : Object.keys(files())[0]); }

source.addEventListener('input', () => { files()[current] = source.value; save(); highlight(); });
source.addEventListener('scroll', sync);
source.addEventListener('keydown', e => {
  if (e.key === 'Tab' && !e.shiftKey) {
    e.preventDefault();
    source.setRangeText('    ', source.selectionStart, source.selectionEnd, 'end');
    source.dispatchEvent(new Event('input'));
  }
});
$('language').onchange = e => {
  language = e.target.value;
  $('statlang').textContent = LABEL[language];
  $('newpackage').disabled = language !== 'java';
  openFirst();
};
$('newpackage').disabled = language !== 'java';

function addFile(path, text) {
  if (path in files()) return alert('That file already exists.');
  files()[path] = text;
  save();
  open(path);
}
$('newpackage').onclick = () => {
  const name = prompt('Package name', 'com.exact.util');
  if (!name) return;
  if (!/^[A-Za-z_]\w*(\.[A-Za-z_]\w*)*$/.test(name)) return alert('Use letters, digits and dots.');
  addFile(name.replaceAll('.', '/') + '/Helper.java', 'package ' + name + ';\n\npublic class Helper {\n}\n');
};
$('newclass').onclick = () => {
  const name = prompt('Class name', 'Node');
  if (!name) return;
  if (!/^[A-Za-z_]\w*$/.test(name)) return alert('Use letters and digits only.');
  if (language === 'java') {
    const folder = current.includes('/') ? current.slice(0, current.lastIndexOf('/')) : '';
    const head = folder ? 'package ' + folder.replaceAll('/', '.') + ';\n\n' : '';
    addFile((folder ? folder + '/' : '') + name + '.java', head + 'public class ' + name + ' {\n}\n');
  } else if (language === 'cpp') addFile(name + '.h', '#pragma once\n\nclass ' + name + ' {\n};\n');
  else addFile(name + '.py', 'class ' + name + ':\n    pass\n');
};

const closeUpload = () => { $('upload').hidden = true; attached = {}; listAttached(); };
$('openupload').onclick = () => { $('uploadmsg').hidden = true; $('upload').hidden = false; };
$('cancel').onclick = closeUpload;
function warn(text) { $('uploadmsg').textContent = text; $('uploadmsg').hidden = false; }
function listAttached() {
  const names = Object.keys(attached);
  $('usefiles').disabled = !names.length;
  $('attached').replaceChildren(...(names.length ? names.map(name => {
    const row = el('div', name + ' • ' + (attached[name].length / 1024).toFixed(1) + ' KB • Ready ', 'card row between');
    const remove = el('button', 'Remove', 'linkbtn red');
    remove.type = 'button';
    remove.onclick = () => { delete attached[name]; listAttached(); };
    row.append(remove);
    return row;
  }) : [el('p', 'No files attached.', 'muted')]));
}
async function attach(list) {
  for (const file of list) {
    const ext = file.name.split('.').pop().toLowerCase();
    if (!EXT[language].includes(ext)) { warn(file.name + ' does not match ' + LABEL[language] + '.'); continue; }
    if (file.size > 50000) { warn(file.name + ' is too large.'); continue; }
    attached[file.name] = await file.text();
  }
  listAttached();
}
$('picker').onchange = e => { attach(e.target.files); e.target.value = ''; };
$('drop').ondragover = e => e.preventDefault();
$('drop').ondrop = e => { e.preventDefault(); attach(e.dataTransfer.files); };
$('usefiles').onclick = () => {
  const project = {...files()};
  for (const [name, text] of Object.entries(attached)) {
    const packageName = /^\s*package\s+([\w.]+)\s*;/m.exec(text);
    const path = language === 'java' && packageName ? packageName[1].replaceAll('.', '/') + '/' + name : name;
    // An uploaded main file replaces the starter file.
    if (/static\s+void\s+main|int\s+main\s*\(/.test(text) || name === 'main.py') delete project[MAIN[language]];
    project[path] = text;
  }
  drafts[language] = project;
  save();
  closeUpload();
  openFirst();
  submit();
};

function payload() {
  const data = new FormData($('submitform'));
  data.set('language', language);
  data.set('files', JSON.stringify(files()));
  return data;
}
function submit() {
  const form = $('submitform');
  form.language.value = language;
  form.files.value = JSON.stringify(files());
  $('evaluating').hidden = false;
  $('statstate').textContent = 'Evaluating submission';
  $('submitbtn').disabled = true;
  form.submit();
}
$('submitbtn').onclick = () => { if (confirm('Submit this solution for marking?')) submit(); };
$('runbtn').onclick = async () => {
  $('runbtn').disabled = true;
  $('output').textContent = 'Running sample tests...';
  try {
    const response = await fetch(CONFIG.run, {method: 'POST', body: payload()});
    if (!response.ok) throw new Error(response.status);
    const result = await response.json();
    $('output').replaceChildren(el('div', 'SAMPLE OUTPUT', 'muted'));
    if (result.error) $('output').append(el('pre', result.error, 'red'));
    for (const r of result.rows || [])
      $('output').append(el('div', 'Input: ' + r.input + '   Expected: ' + r.expected + '   Your output: ' + r.output.trim() + '   [' + r.verdict + ']', r.verdict === 'Passed' ? 'green' : 'red'));
  } catch (e) {
    $('output').textContent = 'Could not run the tests. Reload the page and try again.';
  }
  $('runbtn').disabled = false;
};

const deadline = Date.now() + CONFIG.left * 1000;
function tick() {
  const s = Math.max(0, Math.round((deadline - Date.now()) / 1000));
  const text = [s / 3600, s % 3600 / 60, s % 60].map(n => String(Math.floor(n)).padStart(2, '0')).join(':');
  $('timer').textContent = 'Time left ' + text;
  $('stattime').textContent = text;
  if (!s) { $('submitbtn').disabled = $('runbtn').disabled = true; $('statstate').textContent = 'Time is up'; }
}
tick();
setInterval(tick, 1000);
openFirst();
