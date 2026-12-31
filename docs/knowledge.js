'use strict';

(() => {
  const $ = id => document.getElementById(id);
  const element = (tag, text) => {
    const item = document.createElement(tag);
    if (text !== undefined) item.textContent = text;
    return item;
  };
  let local = false;
  let busy = true;
  let passages = collection.docs.slice();
  let recent = [];
  let pending = null;

  async function api(path, options = {}) {
    const response = await fetch('/api/' + path, {
      ...options, cache: 'no-store', redirect: 'error', mode: 'same-origin'
    });
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw new Error(typeof body?.detail === 'string' ? body.detail : `Local server error (${response.status}).`);
    }
    if (response.status !== 204) return response.json();
  }

  async function detectServer() {
    if (!['http:', 'https:'].includes(location.protocol) ||
        !['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)) return false;
    try {
      return (await api('info')).service === 'ragforge';
    } catch {
      return false;
    }
  }

  function setBusy(state) {
    busy = state;
    for (const control of document.querySelectorAll('main button, main input')) control.disabled = state;
  }

  function demoDocuments() {
    const files = new Map();
    for (const {source} of passages) files.set(source, (files.get(source) || 0) + 1);
    return Array.from(files, ([name, chunks]) => ({id: name, name, chunks}));
  }

  async function demoImport(file) {
    const files = demoDocuments();
    if (files.some(doc => doc.name.toLowerCase() === file.name.toLowerCase())) {
      throw new Error('That name is already in use. Rename the file and try again.');
    }
    if (files.length >= 50) throw new Error('Remove a document first. This tab holds up to 50.');
    let text;
    try {
      text = new TextDecoder('utf-8', {fatal: true}).decode(await file.arrayBuffer());
    } catch {
      throw new Error('Could not read the file as UTF-8 text.');
    }
    if (text.includes('\0') || !counts(text).size) throw new Error('Choose text with searchable English or Chinese terms.');
    if (text.length + passages.reduce((n, p) => n + p.text.length, 0) > 100000) {
      throw new Error('This tab holds 100,000 characters. Remove a document or choose a smaller file.');
    }
    // Keep original line numbers, including when a long line spans several passages.
    const chunks = [];
    text.split(/\r\n?|\n/).forEach((line, i) => {
      if (!line.trim()) return;
      for (const part of line.match(/.{1,900}/gsu)) {
        const last = chunks.at(-1);
        if (last && last.text.length + part.length < 900) {
          last.text += '\n'.repeat(i + 1 - last.end_line) + part;
          last.end_line = i + 1;
        } else {
          chunks.push({source: file.name, id: `${file.name}#${chunks.length + 1}`,
            start_line: i + 1, end_line: i + 1, text: part});
        }
      }
    });
    passages.push(...chunks);
  }

  function demoAsk(query) {
    const hits = search(passages, query, 0.5).slice(0, 3);
    const terms = counts(query);
    const extracts = hits.map(({text}, i) => {
      let best = '', score = -1;
      for (let line of text.split('\n')) {
        line = line.trim();
        const overlap = [...counts(line).keys()].filter(token => terms.has(token)).length;
        const value = overlap * 2 + Number(!line.startsWith('#'));
        if (value > score) { best = line; score = value; }
      }
      return `[${i + 1}] ${best}`;
    });
    return {hits, answer: extracts.join('\n\n') || 'No matching passages.'};
  }

  function showResult({answer, hits}) {
    $('answer').replaceChildren();
    $('evidence').replaceChildren();
    $('hit-count').textContent = hits.length;
    if (!hits.length) {
      $('answer').textContent = answer;
      $('evidence').append(element('p', 'Try a different keyword or import a document that covers this topic.'));
    }
    const extracts = answer.split('\n\n');
    hits.forEach((hit, i) => {
      const marker = `[${i + 1}]`;
      const card = element('article');
      card.id = `hit-${i + 1}`;
      card.tabIndex = -1;
      const heading = element('h3');
      heading.append(element('b', marker), hit.source,
        element('small', `Lines ${hit.start_line}–${hit.end_line} · ${hit.score.toFixed(5)}`));
      card.append(heading, element('p', hit.text));
      $('evidence').append(card);
      const quote = element('p');
      const citation = element('a', marker);
      citation.href = '#' + card.id;
      citation.setAttribute('aria-label', `Source ${i + 1}: ${hit.source}`);
      quote.append(citation, ' ', extracts[i].replace(/^\[\d+\] /, ''));
      $('answer').append(quote);
    });
    $('result').hidden = false;
  }

  function shortcut(query) {
    const button = element('button', query);
    button.onclick = () => {
      $('query').value = query;
      $('title').scrollIntoView({block: 'nearest'});
      ask();
    };
    return button;
  }

  async function ask() {
    const query = $('query').value.trim();
    if (busy) return;
    if (!query) {
      $('error').textContent = 'Enter a question or keyword.';
      $('query').focus();
      return;
    }
    setBusy(true);
    $('result').hidden = true;
    $('error').textContent = '';
    try {
      const result = local ? await api('ask', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({query, k: 3})
      }) : demoAsk(query);
      showResult(result);
      recent = [query, ...recent.filter(q => q !== query)].slice(0, 12);
      $('history').replaceChildren(...recent.map(shortcut));
      $('history').firstChild.setAttribute('aria-current', 'true');
    } catch (error) {
      $('error').textContent = `Search failed. ${error.message}`;
    } finally {
      setBusy(false);
    }
  }

  async function refreshDocuments() {
    const documents = local ? await api('documents') : demoDocuments();
    $('total').textContent = documents.length;
    $('documents').replaceChildren();
    if (!documents.length) $('documents').append(element('li', 'Import a document to start searching.'));
    for (const doc of documents) {
      const item = element('li');
      const description = element('div', doc.name);
      description.append(element('small', `${doc.chunks} ${doc.chunks === 1 ? 'passage' : 'passages'}`));
      const remove = element('button');
      remove.className = 'delete';
      remove.title = `Delete ${doc.name}`;
      remove.setAttribute('aria-label', remove.title);
      remove.innerHTML = '<svg width="17" height="17" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.8" aria-hidden="true"><path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/></svg>';
      remove.onclick = () => promptChange('Delete', doc);
      item.append(description, remove);
      $('documents').append(item);
    }
  }

  function promptChange(action, item) {
    pending = {action, item};
    $('action').textContent = `${action} “${item.name}”?`;
    $('confirm').textContent = action;
    $('confirm').classList.toggle('delete-action', action === 'Delete');
    $('detail').textContent = local
      ? action === 'Delete' ? 'This permanently removes the document from the local database. The original file is unchanged.'
        : 'Send this file to your local RAGForge server and save its extracted text in the database.'
      : 'This change only affects this tab until reload. Nothing is uploaded or changed on disk.';
    $('confirm-dialog').showModal();
  }

  async function applyChange() {
    const {action, item} = pending;
    pending = null;
    $('confirm-dialog').close();
    setBusy(true);
    $('notice').textContent = action === 'Import' ? 'Importing…' : 'Deleting…';
    try {
      if (action === 'Import') {
        if (local) {
          const body = new FormData();
          body.append('file', item);
          await api('documents', {method: 'POST', body});
        } else await demoImport(item);
      } else if (local) {
        await api('documents/' + encodeURIComponent(item.id), {method: 'DELETE'});
      } else {
        passages = passages.filter(p => p.source !== item.name);
      }
      $('result').hidden = true;
      $('documents').replaceChildren();
      $('total').textContent = '';
      $('notice').textContent = `${action === 'Import' ? 'Imported' : 'Deleted'} ${item.name}.`;
      await refreshDocuments();
    } catch (error) {
      $('notice').textContent = error.message;
      return;
    } finally {
      setBusy(false);
    }
    if ($('query').value.trim()) await ask();
  }

  $('question').onsubmit = event => { event.preventDefault(); ask(); };
  $('import').onclick = () => $('file').click();
  $('file').onchange = () => {
    const file = $('file').files[0];
    $('file').value = '';
    if (!file) return;
    const extensions = $('file').accept.split(',');
    if (!extensions.some(ext => file.name.toLowerCase().endsWith(ext)) ||
        !file.size || file.size > (local ? 2 * 1024 * 1024 : 400000)) {
      $('notice').textContent = `Choose a nonempty ${extensions.join(', ')} file up to ${local ? '2 MiB' : '400 KB'}.`;
      return;
    }
    promptChange('Import', file);
  };
  $('confirm').onclick = applyChange;
  // The close event is queued and can arrive after a new file is selected.
  // Release the old selection synchronously; never clear a subsequent import.
  $('cancel').onclick = () => { pending = null; $('confirm-dialog').close(); };
  $('confirm-dialog').oncancel = () => { pending = null; };

  async function init() {
    local = await detectServer();
    $('mode').textContent = local ? 'Local server' : 'Browser demo';
    if (local) $('file').accept += ',.docx,.pdf';
    $('limits').textContent = local
      ? 'Saved on your local server. TXT, MD, DOCX or text PDF · 2 MiB per file.'
      : 'This tab only. Reload to reset. No uploads. UTF-8 TXT or MD · 100,000 characters total.';
    try {
      await refreshDocuments();
    } catch (error) {
      $('notice').textContent = `Unable to load documents. ${error.message} Reload to retry.`;
      return;
    }
    $('examples').append(...['return shipping', 'invoice PDF', '退货后如何退款？'].map(shortcut));
    setBusy(false);
    await ask();
    $('mode').dataset.mode = local ? 'local' : 'demo';
  }
  init();
})();
