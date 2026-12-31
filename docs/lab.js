const $ = id => document.getElementById(id);
const node = (tag,text) => {
  const el=document.createElement(tag);
  if (text!==undefined) el.textContent=text;
  return el;
};
function render() {
  const weight=Number($('weight').value);
  const rows=search(collection.docs,$('query').value,weight/100);
  $('bm').value=weight+'%'; $('cos').value=100-weight+'%';
  $('count').textContent=`${rows.length} of ${collection.docs.length} chunks`;
  for(const button of $('examples').children) button.setAttribute('aria-pressed', String(button.textContent===$('query').value));
  const opened=[...document.querySelectorAll('details[open]')].map(e=>e.dataset.id);
  $('results').replaceChildren();
  if(!rows.length) $('results').append(node('p','No matching tokens. Try a different spelling or one of the example queries.'));
  rows.forEach((row,i)=>{
    const item=node('details'), summary=node('summary'), bar=node('div');
    item.dataset.id=row.id;
    item.open=opened.includes(row.id)||i===0;
    bar.className='bar';
    for (const key of ['bm25','cosine']) {
      const section=node('i');
      section.style.width=(row.parts[key]/rows[0].score*100)+'%';
      bar.append(section);
    }
    summary.append(node('small',`0${i+1}`),node('b',row.source),node('span',row.score.toFixed(6)),bar);
    const cite=node('a',`Source lines ${row.start_line}–${row.end_line} ↗`);
    cite.href=`https://github.com/jusyind-afk/ragforge/blob/main/examples/corpus/${encodeURIComponent(row.source)}#L${row.start_line}-L${row.end_line}`;
    item.append(summary,node('p',row.text),node('code',`BM25 #${row.rank.bm25} · ${row.parts.bm25.toFixed(6)} + cosine #${row.rank.cosine} · ${row.parts.cosine.toFixed(6)}`),node('br'),cite);
    $('results').append(item);
  });
}
function choose(query) {
  $('query').value=query;
  $('results').replaceChildren();
  render();
}
for (const query of collection.queries) {
  const choice=node('button',query);
  choice.onclick=()=>choose(query);
  $('examples').append(choice);
}
$('reset').onclick=()=>{ $('weight').value=65; choose(collection.queries[0]); };
$('weight').oninput=render;
$('query').oninput=render;
choose(collection.queries[0]);
