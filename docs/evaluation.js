'use strict';

const byId = id => document.getElementById(id);
const ids = Object.keys(benchmark.queries);
const runs = Object.entries(benchmark.runs);
const cutoff = byId('cutoff');
const question = byId('question');
const reports = runs[0][1].reports;
byId('scope').textContent = `${ids.length} queries · ${reports.length} bilingual chunks.`;
byId('order').textContent = 'Rows: ' + runs.map(([name]) => name).join(' / ');
for (const {k} of reports) cutoff.add(new Option(k, k));

function element(tag, text, className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

// Each column is one button, so changing the selection preserves keyboard focus.
const columns = ids.map((id, i) => {
  const text = `${i + 1}. ${benchmark.queries[id].text}`;
  question.add(new Option(text, id));
  const column = element('button', '');
  column.title = text;
  column.addEventListener('click', () => {
    question.value = id;
    render();
  });
  byId('matrix').append(column);
  return column;
});

function render() {
  const k = Number(cutoff.value);
  const id = question.value;
  const gold = benchmark.queries[id].relevant;
  byId('gold').textContent = `Relevant: ${gold.join(', ')} · Showing top ${k}`;
  byId('averages').replaceChildren();
  byId('details').replaceChildren();
  columns.forEach((column, i) => {
    column.replaceChildren(element('b', i + 1));
    const labels = runs.map(([name, run]) => `${name} recall ${run.reports[k - 1].queries[ids[i]].recall}`);
    column.setAttribute('aria-label', [column.title, ...labels].join(', '));
    column.setAttribute('aria-pressed', ids[i] === id);
  });

  for (const [name, run] of runs) {
    const {summary, queries} = run.reports[k - 1];
    const row = element('tr', '');
    row.append(element('th', name));
    for (const metric of ['recall', 'mrr', 'ndcg']) {
      const cell = element('td', summary[metric].toFixed(3));
      cell.style.setProperty('--score', `${100 * summary[metric]}%`);
      row.append(cell);
    }
    byId('averages').append(row);
    columns.forEach((column, i) => {
      const recall = queries[ids[i]].recall;
      column.append(recall === 1 ? element('span', '✓', 'full') :
        recall === 0 ? element('span', '×', 'miss') : element('span', '½', 'partial'));
    });

    const ranking = run.rankings[id];
    const top = ranking.slice(0, k);
    const {recall, rr, ndcg} = queries[id];
    const article = element('article', '');
    const hits = element('ol', top.length ? '' : 'No results');
    top.forEach(doc => hits.append(element('li', doc + (gold.includes(doc) ? ' ✓' : ''))));
    article.append(element('h3', name), hits,
      element('small', `Recall ${recall.toFixed(3)} · RR ${rr.toFixed(3)} · nDCG ${ndcg.toFixed(3)}`));
    for (const doc of gold.filter(doc => !top.includes(doc))) {
      const rank = ranking.indexOf(doc) + 1;
      article.append(element('div', `Missed ${doc} · ${rank ? `rank ${rank}` : 'not retrieved'}`, 'missed'));
    }
    byId('details').append(article);
  }
}

question.value = 'q-track-mixed';
question.addEventListener('change', render);
cutoff.addEventListener('change', render);
render();
