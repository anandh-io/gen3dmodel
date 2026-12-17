import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

async function request(path, options) {
  const response = await fetch('/api/' + path, options);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const error = new Error(data.error || 'The request failed.');
    error.status = response.status;
    throw error;
  }
  return response.status === 204 ? null : response.json();
}
const clockFormat = new Intl.DateTimeFormat('en-GB', {
  day: '2-digit', month: '2-digit', year: 'numeric',
  hour: '2-digit', minute: '2-digit', hour12: true,
});
const date = value => {
  if (!value || !Number.isFinite(Date.parse(value))) return '—';
  const parts = Object.fromEntries(clockFormat.formatToParts(new Date(value)).map(p => [p.type, p.value]));
  return `${parts.day}-${parts.month}-${parts.year} ${parts.hour}:${parts.minute} ${parts.dayPeriod.toUpperCase()}`;
};
function App() {
  const [admin, setAdmin] = useState(undefined);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    request('me').then(setAdmin).catch(e => { setAdmin(null); if (e.status !== 401) setError(e.message); });
  }, []);
  async function login(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const accessKey = new FormData(form).get('accessKey');
    form.reset();
    setBusy(true);
    setError('');
    try {
      setAdmin(await request('login', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ accessKey }) }));
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  async function logout() {
    try { await request('logout', { method: 'POST' }); setAdmin(null); setError(''); }
    catch (e) { setError(e.message); }
  }
  return <main>
    <header><div><h1>Gen3D Monitor</h1></div>
      {admin && <div className="account"><span>{admin.name}</span><button onClick={logout}>Sign out</button></div>}</header>
    {error && <p className="error" role="alert">{error}</p>}
    {admin === undefined ? <p role="status">Checking session…</p> : !admin ?
      <form className="login panel" onSubmit={login}>
        <h2>Administrator sign-in</h2>
        <label>Access key<input name="accessKey" type="password" autoComplete="off" maxLength={256} required /></label>
        <button className="primary" disabled={busy}>{busy ? 'Checking…' : 'Sign in'}</button>
      </form> :
      <Dashboard unauthorized={()=>setAdmin(null)}/>}
  </main>;
}

const todayRange = () => {
 const today = new Date().toISOString().slice(0, 10);
 return { from: today, to: today };
};
const relative = (value, now) => {
 const seconds = (Date.parse(value)-now)/1000;
 if (!Number.isFinite(seconds)) return '—';
 const fmt = new Intl.RelativeTimeFormat(undefined,{numeric:'auto'});
 for (const [unit,size] of [['day',86400],['hour',3600],['minute',60]])
   if (Math.abs(seconds)>=size) return fmt.format(Math.trunc(seconds/size),unit);
 return 'Just now';
};
function Pager({page,setPage,data}) {
 return <div className="pager"><button disabled={page===1||!data} onClick={()=>setPage(page-1)}>Previous</button>
 <span>Page {page}</span><button disabled={!data?.hasMore} onClick={()=>setPage(page+1)}>Next</button></div>;
}
function minutesSeconds(value) {
 const seconds=Math.max(0,Math.round(Number(value)||0));
 return Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0');
}
function SceneDetail({scene,close}) {
 const ref=React.useRef(null);
 useEffect(()=>{ref.current.showModal()},[]);
 const slices=Object.entries(scene.metadata?.editor?.slices || {}).sort(([a],[b])=>Number(a)-Number(b));
 const totalSeconds=slices.reduce((sum,[,slice])=>sum+(Number(slice?.duration_seconds)||0),0);
 const totalVisits=slices.reduce((sum,[,slice])=>sum+(Number(slice?.visits)||0),0);
 return <dialog className="panel scene-dialog" ref={ref} onClose={close}>
  <header><div><h2>{scene.patient_id || 'Scene details'}</h2><small>{scene._id}</small></div>
  <form method="dialog"><button>Close</button></form></header>
  <dl><dt>Team</dt><dd>{scene.team_name || '—'}</dd><dt>Last synced by</dt><dd>{scene.last_synced_by || '—'}</dd>
  <dt>Last sync</dt><dd>{date(scene.synced_at)}</dd><dt>Updates recorded</dt><dd>{scene.sync_count ?? '—'}</dd></dl>
  <h3>Slice timing · all operators</h3>
  <div className="slice-totals">
   <div><small>Total slices</small><strong>{slices.length}</strong></div>
   <div><small>Total time</small><strong>{totalSeconds.toFixed(1)} s ({minutesSeconds(totalSeconds)})</strong></div>
   <div><small>Total visits</small><strong>{totalVisits}</strong></div>
  </div>
  {slices.length ? <div className="table-wrap"><table><thead><tr><th>Slice</th><th>Duration (s)</th><th>Visits</th></tr></thead><tbody>
  {slices.map(([i,s])=><tr key={i}><td>{Number(i)+1}</td><td>{Number(s?.duration_seconds||0).toFixed(1)} ({minutesSeconds(s?.duration_seconds)})</td><td>{s?.visits||0}</td></tr>)}
  </tbody></table></div> : <p>No slice timing recorded.</p>}
 </dialog>;
}
function OperatorDetail({operator,back,unauthorized}) {
 const [filter,setFilter]=useState(todayRange);
 const [draft,setDraft]=useState(filter);
 const [pages,setPages]=useState({sessions:1,scenes:1});
 const [data,setData]=useState({});
 const [errors,setErrors]=useState({});
 const [scene,setScene]=useState(null);
 const [refresh,setRefresh]=useState(0);
 useEffect(()=>{
  const controller=new AbortController();
  setData({});setErrors({});
  for(const view of ['sessions','scenes']){
   const params=new URLSearchParams({name:operator.name,team:operator.team,...filter,page:pages[view]});
   request('activity/'+view+'?'+params,{signal:controller.signal}).then(result=>setData(prev=>({...prev,[view]:result}))).catch(e=>{
    if(e.name==='AbortError')return;
    if(e.status===401)unauthorized();
    else setErrors(prev=>({...prev,[view]:e.message}));
   });
  }
  return ()=>controller.abort();
 },[operator,filter,pages,refresh]);
 function apply(e){e.preventDefault();setPages({sessions:1,scenes:1});setFilter({...draft});}
 return <>
  <button onClick={back}>← Operators</button>
  <div className="detail-heading"><h2>{operator.name}</h2><p>{operator.team}</p></div>
  <form className="panel toolbar date-filter" onSubmit={apply}>
   <label>From <input type="date" required value={draft.from} max={draft.to||undefined} onChange={e=>setDraft({...draft,from:e.target.value})}/></label>
   <label>To <input type="date" required value={draft.to} min={draft.from||undefined} onChange={e=>setDraft({...draft,to:e.target.value})}/></label>
   <button className="primary">Apply dates</button>
   <button type="button" onClick={()=>{const today=todayRange();setDraft(today);setFilter(today);setPages({sessions:1,scenes:1});}}>Today</button>
   <button type="button" onClick={()=>setRefresh(n=>n+1)}>Refresh</button>

  </form>
  {['sessions','scenes'].map(view=><section className="panel table-panel" key={view}>
   <h2>{view==='sessions'?'Sessions':'Activity'}</h2>
   {errors[view] ? <p role="alert" className="error">{errors[view]}</p> : !data[view] ? <p role="status">Loading…</p> : !data[view].rows.length ? <p>No records found.</p> :
   <div className="table-wrap"><table><thead><tr>{(view==='sessions'?['Login','Logout','Status']:['Scene','Last updated','Last sync','Details']).map(c=><th key={c}>{c}</th>)}</tr></thead>
   <tbody>{data[view].rows.map((r,i)=>view==='sessions'?
   <tr key={i}><td>{date(r.started)}</td><td>{date(r.ended)}</td><td>{r.ended?(r.estimated?'Estimated logout':'Closed'):'No logout recorded'}</td></tr>:
   <tr key={r._id}><td>{r.patient_id||'Unnamed scene'}</td><td>{date(r.metadata?.updated_at)}</td><td>{date(r.synced_at)}</td>
   <td><button onClick={()=>setScene({...r,team_name:operator.team})}>View details</button></td></tr>)}</tbody></table></div>}
   <Pager page={pages[view]} data={data[view]} setPage={page=>setPages({...pages,[view]:page})}/>
  </section>)}
  {scene&&<SceneDetail scene={scene} close={()=>setScene(null)}/>}
 </>;
}
function Dashboard({unauthorized}) {
 const [operators,setOperators]=useState(null);
 const [selected,setSelected]=useState(null);
 const [error,setError]=useState('');
 const [refresh,setRefresh]=useState(0);
 const [now,setNow]=useState(Date.now());
 useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),30000);return ()=>clearInterval(timer)},[]);
 useEffect(()=>{
  if(selected)return;
  const controller=new AbortController();
  setError('');
  request('operators',{signal:controller.signal}).then(setOperators).catch(e=>{
   if(e.name==='AbortError')return;
   if(e.status===401)unauthorized();
   else setError(e.message);
  });
  return ()=>controller.abort();
 },[refresh,selected]);
 if(selected)return <OperatorDetail operator={selected} back={()=>setSelected(null)} unauthorized={unauthorized}/>;
 return <section className="panel"><div className="toolbar"><h2>Operators</h2><button onClick={()=>setRefresh(n=>n+1)}>Refresh</button></div>
 {error?<p className="error" role="alert">{error}</p>:!operators?<p role="status">Loading operators…</p>:!operators.length?<p>No operators found.</p>:
 <div className="table-wrap"><table><thead><tr><th>Operator</th><th>Team</th><th>Status</th><th>Last updated</th><th>Recent sync</th></tr></thead>
 <tbody>{operators.map(o=><tr key={JSON.stringify([o.name,o.team])}>
 <td><button className="operator-link" onClick={()=>setSelected(o)}>{o.name}</button></td><td>{o.team}</td>
 <td><span className={'badge'+(o.active?' active':'')}>{o.active?'Active':'Inactive'}</span></td>
 <td title={date(o.latestUpdate)}>{relative(o.latestUpdate,now)}</td>
 <td title={date(o.latestSync)}>{relative(o.latestSync,now)}</td></tr>)}</tbody></table></div>}
 </section>;
}

createRoot(document.getElementById('root')).render(<App />);

