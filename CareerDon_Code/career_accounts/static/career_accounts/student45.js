(()=>{
const by=id=>document.getElementById(id+'45'),form=by('editor')
if(!form)return
const data=JSON.parse(by('data').textContent),cards=[...by('cards').children],q=by('search'),domain=by('domain'),only=by('only')
const val=k=>form.elements.namedItem(k).value
const norm=s=>(s.toLowerCase().match(/[a-z0-9]+(?:\+\+|#)?/g)||[]).join(' ')
const selected=c=>c.querySelector('select').value||c.querySelector('input').checked
let limit=12
function summary(){
 by('total').textContent=cards.filter(c=>c.querySelector('select').value).length+' skills with experience · '+cards.filter(c=>c.querySelector('input').checked).length+' learning goals'
}
function draw(){
 const term=norm(q.value),topics=data.branches[val('branch')]?.[val('stage')]||[]
 const preferred=Object.values(data.domains).filter(d=>d.topics.some(t=>topics.includes(t)))
 const suggested=new Set(preferred.flatMap(d=>d.skills))
 const match=s=>term&&(' '+norm(s)+' ').includes(' '+term+' ')
 const related=new Set(Object.values(data.domains).filter(d=>match(d.name)).flatMap(d=>d.skills))
 const targets=new Map()
 for(const [r,s,kind,l] of data.targets){
  if(String(r)===val('role'))targets.set(s,[kind,l])
  if(match(data.roles[r]))related.add(s)
 }
 by('why').textContent=preferred.length?'Suggested fields — '+preferred.map(d=>d.name).join(', '):'Choose any skill or career to get started.'
 const results=[]
 for(const c of cards){
  const id=Number(c.dataset.key),[name,aliases]=data.skills[id],labels=[name,...aliases.split('|')].map(norm)
  const exact=term&&labels.includes(term),hit=labels.some(match),target=targets.get(id)
  c.hidden=true
  if(only.checked&&!selected(c)||domain.value&&!data.domains[domain.value].skills.includes(id))continue
  if(q.value.trim()&&!exact&&!hit&&!related.has(id))continue
  c.querySelector('small').textContent=target?target[0]+' · Aim for '+data.levels[target[1]]:suggested.has(id)?'Related to your branch':''
  results.push([c,(exact?100:hit?50:0)+(target?target[0]==='core'?20:10:0)+(suggested.has(id)?2:0)+(selected(c)?1:0)])
 }
 results.sort((a,b)=>b[1]-a[1])
 results.slice(0,limit).forEach(([c],i)=>{c.hidden=false;c.style.order=i})
 by('count').textContent=results.length?'Showing '+Math.min(limit,results.length)+' of '+results.length+' skills':'No matches. Clear filters or try a different skill.'
 by('more').hidden=results.length<=limit
 summary()
}
function reset(){limit=12;draw()}
q.oninput=reset
q.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();reset()}}
domain.onchange=only.onchange=reset
for(const k of ['branch','stage','role'])form.elements.namedItem(k).onchange=reset
by('cards').onchange=summary
by('more').onclick=()=>{limit+=12;draw()}
document.querySelectorAll('.chips45 button').forEach(b=>b.onclick=()=>{
 q.value=b.textContent==='Clear filters'?'':b.textContent
 domain.value='';only.checked=false;reset()
})
draw()
})()
