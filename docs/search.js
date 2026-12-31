// Browser companion for the default lexical Python configuration on the example corpus.
function counts(text) {
  const terms = new Map();
  const add = t => terms.set(t, (terms.get(t) || 0) + 1);
  for (const [word, han] of text.normalize('NFKC').toLowerCase().matchAll(/([\u3400-\u4dbf\u4e00-\u9fff]+)|[a-z0-9]+/g)) {
    if (!han) add(word);
    else for (let i=0; i<word.length; i++) {
      add(word[i]);
      if (i) add(word.slice(i-1,i+1));
    }
  }
  return terms;
}

function search(corpus, query, weight) {
  const sum = a => a.reduce((x,y)=>x+y,0);
  const norm = m => Math.sqrt(sum([...m.values()].map(x=>x*x)));
  const q = counts(query);
  const docs = corpus.map(doc=>({...doc,terms:counts(doc.text),bm25:0,cosine:0,rank:{},parts:{}}));
  const average = sum(docs.map(d=>sum([...d.terms.values()])))/docs.length;
  for (const token of [...q.keys()].sort()) {
    const hits = docs.filter(d=>d.terms.has(token));
    const idf = Math.log1p((docs.length-hits.length+0.5)/(hits.length+0.5));
    for (const d of hits) {
      const tf=d.terms.get(token), len=sum([...d.terms.values()]);
      d.bm25 += idf*tf*2.2/(tf+1.2*(0.25+0.75*len/average));
      d.cosine += tf*q.get(token);
    }
  }
  for(const d of docs) if(d.cosine) d.cosine /= norm(q)*norm(d.terms);
  const by = key => (a,b) => b[key]-a[key] || (a.id<b.id?-1:a.id>b.id?1:0);
  for (const key of ['bm25','cosine']) {
    docs.sort(by(key)).forEach((d,i)=>{
      d.rank[key] = d[key]>0 ? i+1 : null;
      d.parts[key] = d[key]>0 ? (key==='bm25'?weight:1-weight)/(61+i) : 0;
    });
  }
  for (const d of docs) d.score = d.parts.bm25+d.parts.cosine;
  return docs.filter(d=>d.score>0).sort(by('score'));
}
if(typeof module!=='undefined') module.exports=search;
