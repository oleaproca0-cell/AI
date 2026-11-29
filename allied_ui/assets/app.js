'use strict';
const $ = id => document.getElementById(id);
let conversations = [], active = null, busy = false, menuId = null, dialogAction = null;
let selectedId = localStorage.getItem('allied.selected');
let pendingQuestion = '', failedQuestion = '';
const icon = name => {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', '#i-' + name); svg.append(use); svg.setAttribute('aria-hidden', 'true');
  return svg;
};
const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
};
function showError(message) { $('error').textContent = message; $('error').hidden = !message; }
function toast(message) {
  $('toast').textContent = message; $('toast').hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => $('toast').hidden = true, 2800);
}
async function api(path, method = 'GET', data) {
  const options = {method, headers: {}, credentials: 'same-origin'};
  if (data !== undefined) {options.headers['Content-Type'] = 'application/json'; options.body = JSON.stringify(data);}
  let response;
  try {response = await fetch('/ui-api' + path, options);}
  catch {throw new Error('Cannot reach the interface server. Check that gradio_app.py is running.');}
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'The request could not be completed. Please try again.');
  return body;
}
function select(data) {
  active = data; selectedId = data ? data.id : null;
  if (selectedId) localStorage.setItem('allied.selected', selectedId);
  else localStorage.removeItem('allied.selected');
  $('chat-title').textContent = data ? data.title : 'New conversation';
  $('clear-chat').disabled = busy || !data || !data.messages.length;
  renderHistory(); renderMessages();
}
function groupOf(date) {
  const d = new Date(date), today = new Date(), yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return 'TODAY';
  if (d.toDateString() === yesterday.toDateString()) return 'YESTERDAY';
  return 'EARLIER';
}
function renderHistory() {
  const root = $('history'); root.replaceChildren();
  const query = $('search').value.trim().toLowerCase();
  const matches = conversations.filter(c => c.title.toLowerCase().includes(query));
  if (!matches.length) {root.append(el('p', 'muted', query ? 'No matching conversations.' : 'Your conversations will appear here. Start a new chat to begin.')); return;}
  for (const group of ['TODAY', 'YESTERDAY', 'EARLIER']) {
    const rows = matches.filter(c => groupOf(c.updated_at) === group);
    if (!rows.length) continue;
    const section = el('section', 'history-group'); section.append(el('h3', 'group-label', group));
    for (const chat of rows) {
      const row = el('div', 'history-row' + (active?.id === chat.id ? ' active' : ''));
      const button = el('button', 'history-select'); button.title = chat.title; button.disabled = busy;
      if (active?.id === chat.id) button.setAttribute('aria-current', 'true');
      button.append(icon('chat'), el('span', '', chat.title));
      button.onclick = () => openChat(chat.id);
      const more = el('button', 'history-more', '···'); more.disabled = busy;
      more.setAttribute('aria-label', 'Options for ' + chat.title); more.setAttribute('aria-haspopup', 'true');
      more.onclick = event => openMenu(event, chat.id);
      row.append(button, more); section.append(row);
    }
    root.append(section);
  }
}
async function refreshList() {conversations = await api('/conversations'); renderHistory();}
async function openChat(id) {
  if (busy) return;
  setBusy(true);
  try {
    showError(''); closeMenu(); select(await api('/conversations/' + id));
    document.querySelector('.sidebar').classList.remove('open'); $('mobile-history').setAttribute('aria-expanded', 'false');
  } catch (error) {showError(error.message);}
  finally {setBusy(false); renderMessages();}
}
async function newChat() {
  if (busy) return;
  try {
    showError(''); closeMenu();
    if (active && active.messages.length === 0) {$('question').focus(); return;}
    setBusy(true);
    const data = await api('/conversations', 'POST');
    await refreshList(); select(data); $('question').value = ''; resizeInput();
    document.querySelector('.sidebar').classList.remove('open');
  } catch (error) {showError(error.message);}
  finally {setBusy(false); $('question').focus();}
}
// Safe Markdown subset: never interpret model output as HTML.
function inline(node, text) {
  const regex = /(\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\(https?:\/\/[^\s)]+\))/g;
  let cursor = 0;
  for (const match of text.matchAll(regex)) {
    node.append(document.createTextNode(text.slice(cursor, match.index)));
    const token = match[0];
    if (token.startsWith('**')) node.append(el('strong', '', token.slice(2, -2)));
    else if (token.startsWith('`')) node.append(el('code', '', token.slice(1, -1)));
    else {
      const parts = token.match(/^\[([^\]]+)\]\((.+)\)$/);
      const a = el('a', '', parts[1]); a.href = parts[2]; a.target = '_blank'; a.rel = 'noopener noreferrer'; node.append(a);
    }
    cursor = match.index + token.length;
  }
  node.append(document.createTextNode(text.slice(cursor)));
}
function markdown(text) {
  const root = el('div', 'markdown'), lines = text.replace(/\r/g, '').split('\n');
  const cells = line => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(v => v.trim());
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {i++; continue;}
    if (line.startsWith('```')) {
      const code = []; i++;
      while (i < lines.length && !lines[i].startsWith('```')) code.push(lines[i++]);
      i++; const pre = el('pre'); pre.append(el('code', '', code.join('\n'))); root.append(pre); continue;
    }
    if (i+1 < lines.length && line.includes('|') && /^\s*\|?\s*:?-{3,}/.test(lines[i+1])) {
      const table = el('table'), head = el('thead'), tr = el('tr');
      for (const value of cells(line)) {const th = el('th'); inline(th, value); tr.append(th);}
      head.append(tr); table.append(head); i += 2; const body = el('tbody');
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) {
        const row = el('tr'); for (const value of cells(lines[i++])) {const td = el('td'); inline(td, value); row.append(td);} body.append(row);
      }
      table.append(body); const wrap = el('div', 'table-wrap'); wrap.append(table); root.append(wrap); continue;
    }
    if (/^#{1,6}\s/.test(line)) {const h = el('h3'); inline(h, line.replace(/^#{1,6}\s+/, '')); root.append(h); i++; continue;}
    if (/^\s*([-*]|\d+\.)\s+/.test(line)) {
      const list = el(/^\s*\d/.test(line) ? 'ol' : 'ul');
      while (i < lines.length && /^\s*([-*]|\d+\.)\s+/.test(lines[i])) {
        const item = el('li'); inline(item, lines[i++].replace(/^\s*([-*]|\d+\.)\s+/, '')); list.append(item);
      }
      root.append(list); continue;
    }
    const p = el('p'); inline(p, line); i++;
    while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|```|\s*([-*]|\d+\.)\s)/.test(lines[i]) && !lines[i].includes('|')) {
      p.append(el('br')); inline(p, lines[i++]);
    }
    root.append(p);
  }
  return root;
}
function userMessage(content) {
  const row = el('article', 'user-message'); row.append(el('div', 'speaker', 'YOU'), el('div', 'user-bubble', content)); return row;
}
function assistantMessage(content, isLast, pending = false) {
  const row = el('article', 'assistant-message' + (pending ? ' pending' : ''));
  const main = el('div', 'answer-main'); main.append(el('h3', 'assistant-name', 'ALLIED ASSISTANT'), markdown(content));
  if (!pending) {
    const actions = el('div', 'message-actions'), copy = el('button'); copy.append(icon('copy'), document.createTextNode('Copy'));
    copy.onclick = async () => {try {await navigator.clipboard.writeText(content); toast('Answer copied.');} catch {toast('Copy unavailable. Select the answer and press Ctrl+C.');}};
    actions.append(copy);
    if (isLast) {const retry = el('button'); retry.disabled = busy; retry.append(icon('retry'), document.createTextNode('Retry')); retry.onclick = () => send(true); actions.append(retry);}
    main.append(actions);
  }
  row.append(el('div', 'avatar', 'AT'), main); return row;
}
function renderMessages() {
  const root = $('messages'); root.replaceChildren();
  const messages = active?.messages || [];
  if (!messages.length && !pendingQuestion) {
    const empty = el('div', 'empty-state');
    empty.append(el('span', 'empty-label', 'ALLIED TESTING / KNOWLEDGE ASSISTANT'), el('h3', '', 'What would you like to know?'), el('p', '', 'Ask about the company, its expertise or its services. Your saved conversations are available in the sidebar.'));
    const starter = el('button', '', 'When was Allied Testing founded? ↗'); starter.onclick = () => suggest('When was Allied Testing founded?'); empty.append(starter); root.append(empty);
  }
  messages.forEach((m, i) => root.append(m.role === 'user' ? userMessage(m.content) : assistantMessage(m.content, i === messages.length-1)));
  if (pendingQuestion) root.append(userMessage(pendingQuestion));
  if (busy && $('generation-status').textContent) root.append(assistantMessage('Preparing your answer. This can take a little while…', false, true));
  requestAnimationFrame(() => root.scrollTop = root.scrollHeight);
}
function setBusy(value) {
  busy = value;
  $('send').disabled = value; $('new-chat').disabled = value; $('question').disabled = value;
  $('clear-chat').disabled = value || !active?.messages.length;
  document.querySelectorAll('[data-question]').forEach(b => b.disabled = value);
  renderHistory();
  document.querySelectorAll('.message-actions button').forEach(b => b.disabled = value);
  $('messages').setAttribute('aria-busy', String(value));
}
async function send(retry = false) {
  if (busy) return;
  const question = $('question').value.trim();
  if (!retry && !question) {$('question').focus(); return;}
  showError(''); closeMenu(); setBusy(true);
  const before = active;
  try {
    if (!active) {active = await api('/conversations', 'POST'); selectedId = active.id; localStorage.setItem('allied.selected', active.id);}
    failedQuestion = question;
    if (!retry) {pendingQuestion = question; $('question').value = ''; resizeInput();}
    $('generation-status').textContent = 'Generating answer…';
    renderMessages();
    const result = await api('/conversations/' + active.id + '/messages', 'POST', {question, retry});
    pendingQuestion = ''; failedQuestion = ''; $('generation-status').textContent = '';
    select(result); await refreshList();
  } catch (error) {
    pendingQuestion = '';
    if (!retry && failedQuestion) {$('question').value = failedQuestion; resizeInput();}
    showError(error.message);
    // The server may have completed a request before a browser network interruption.
    // Reload saved state so a retry does not silently duplicate that turn.
    if (active) {
      try {
        const latest = await api('/conversations/' + active.id);
        if (!retry && latest.messages.at(-2)?.content === failedQuestion && latest.revision > (before?.revision || 0)) {$('question').value = ''; resizeInput();}
        active = latest;
      } catch { /* Keep the last visible conversation on connection failure. */ }
    }
  } finally {
    $('generation-status').textContent = ''; pendingQuestion = ''; setBusy(false); renderMessages(); $('question').focus();
  }
}
function suggest(question) {if (busy) return; $('question').value = question; resizeInput(); $('question').focus(); document.querySelector('.sidebar').classList.remove('open');}
function resizeInput() {$('question').style.height = 'auto'; $('question').style.height = Math.min(132, $('question').scrollHeight) + 'px';}
function closeMenu() {$('context-menu').hidden = true; menuId = null;}
function openMenu(event, id) {
  event.stopPropagation(); if (busy) return;
  menuId = id; const menu = $('context-menu'), rect = event.currentTarget.getBoundingClientRect();
  menu.hidden = false; menu.style.left = Math.min(innerWidth - 160, rect.right - 70) + 'px'; menu.style.top = Math.min(innerHeight - 125, rect.bottom + 4) + 'px';
  $('rename-chat').focus();
}
function showModal(action, id) {
  const chat = conversations.find(c => c.id === id); if (!chat || busy) return;
  dialogAction = {action, id}; closeMenu();
  const rename = action === 'rename';
  $('modal-title').textContent = rename ? 'Rename conversation' : action === 'delete' ? 'Delete conversation?' : 'Clear messages?';
  $('modal-description').textContent = rename ? 'Choose a name that is easy to find.' : action === 'delete' ? 'This will permanently delete this conversation and its messages.' : 'This will remove all messages from this conversation.';
  $('rename-label').hidden = !rename; $('rename-input').hidden = !rename; $('rename-input').required = rename; $('rename-input').value = chat.title;
  $('modal-confirm').textContent = rename ? 'Save' : action === 'delete' ? 'Delete' : 'Clear';
  $('modal').showModal(); if (rename) {$('rename-input').focus(); $('rename-input').select();} else $('modal-cancel').focus();
}
async function confirmModal(event) {
  event.preventDefault(); if (!dialogAction || busy) return;
  const {action, id} = dialogAction;
  const title = $('rename-input').value.trim(); if (action === 'rename' && !title) {$('rename-input').focus(); return;}
  $('modal').close(); setBusy(true); showError('');
  try {
    if (action === 'rename') {const data = await api('/conversations/' + id, 'PATCH', {title}); if (active?.id === id) select(data);}
    if (action === 'clear') select(await api('/conversations/' + id + '/clear', 'POST'));
    if (action === 'delete') {await api('/conversations/' + id, 'DELETE'); if (active?.id === id) select(null);}
    await refreshList();
    if (!active && conversations.length) select(await api('/conversations/' + conversations[0].id));
  } catch (error) {showError(error.message);}
  finally {setBusy(false); renderMessages();}
}
$('new-chat').onclick = newChat;
$('search').oninput = renderHistory;
$('composer').onsubmit = event => {event.preventDefault(); send(false);};
$('question').oninput = resizeInput;
$('question').onkeydown = event => {if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {event.preventDefault(); send(false);}};
document.querySelectorAll('[data-question]').forEach(b => b.onclick = () => suggest(b.dataset.question));
$('clear-chat').onclick = () => active && showModal('clear', active.id);
$('rename-chat').onclick = () => showModal('rename', menuId);
$('delete-chat').onclick = () => showModal('delete', menuId);
$('modal-form').onsubmit = confirmModal;
$('modal-cancel').onclick = () => $('modal').close();
$('mobile-history').onclick = () => {const visible = document.querySelector('.sidebar').classList.toggle('open'); $('mobile-history').setAttribute('aria-expanded', String(visible));};
document.addEventListener('click', event => {if (!$('context-menu').contains(event.target)) closeMenu();});
document.addEventListener('keydown', event => {if (event.key === 'Escape') {closeMenu(); document.querySelector('.sidebar').classList.remove('open');}});
window.addEventListener('resize', closeMenu);
$('history').addEventListener('scroll', closeMenu);
(async function init() {
  setBusy(true);
  try {
    // Sequential requests establish the browser cookie before fetching history.
    const config = await api('/config'); $('demo-badge').hidden = !config.demo;
    await refreshList();
    const found = conversations.find(c => c.id === selectedId) || conversations[0];
    select(found ? await api('/conversations/' + found.id) : null);
  } catch (error) {showError(error.message); $('history').replaceChildren(el('p', 'muted', 'History is unavailable. Reload after starting the server.'));}
  finally {setBusy(false); renderMessages();}
})();
