import {Feedback,Inbox} from './feedback';
import {SecurityCenter} from './SecurityCenter';
import {adminApi, getCookie} from './webauthn';
import {Weekly} from './weekly';
import {Game,Planet,TopicIcon,qid} from './game';
import {TopNav,ProfilePage} from './profile';
import {RoadmapPage} from './roadmap';
import {FireModal} from './fire';
import React,{useEffect,useState} from 'react';
import {flushSync} from 'react-dom';
import {
  ArrowLeft, ArrowUpRight, BarChart3, BookMarked, Bookmark, BookOpen, Bot,
  Briefcase, Compass, Flag, Home as HomeIcon, MessageSquare, Search, Settings,
  Swords, Timer, Trophy, User
} from 'lucide-react';
import {FORM,VIDEOS,topics} from './topicsMeta';
import {sanitizeSvg} from './utils/sanitize';
import {AptiAIPanel} from './components/AptiAIPanel';
import {ReportQuestionModal, SkeletonBlock, ToastStack, apiJson} from './components/SharedUI';

const AnalyticsPage = React.lazy(() => import('./pages/AnalyticsPage'));
const BattlePage = React.lazy(() => import('./pages/BattlePage'));
const LeaderboardPage = React.lazy(() => import('./pages/LeaderboardPage'));
const BookmarksPage = React.lazy(() => import('./pages/BookmarksPage'));
const MistakesPage = React.lazy(() => import('./pages/MistakesPage'));
const CompaniesPage = React.lazy(() => import('./pages/CompaniesPage'));
const SettingsPage = React.lazy(() => import('./pages/SettingsPage'));
const VerifyCertificatePage = React.lazy(() => import('./pages/VerifyCertificatePage'));
const AdminDashboard = React.lazy(() => import('./pages/AdminDashboard'));

const reveals=new Map();
function Worked({r}){
 const qId=r.id||qid(r);
 const [record,setRecord]=useState(null);
 const [err,setErr]=useState('');
 useEffect(()=>{
  let live=true;setRecord(null);setErr('');
  if(!reveals.has(qId)){
   const headers={'Content-Type':'application/json'};
   const csrf=getCookie('leet_csrf');if(csrf)headers['X-CSRF-Token']=csrf;
   reveals.set(qId,fetch('/api/learn/'+encodeURIComponent(qId)+'/reveal',{method:'POST',headers}).then(async res=>{
    const data=await res.json().catch(()=>({}));
    if(!res.ok){
     reveals.delete(qId);
     throw Error(typeof data.detail==='string'?data.detail:(res.status===429?'Too many reveals. Please wait a moment.':res.status===403?'Solution reveal is blocked during an active assessment.':'Could not load worked answer.'));
    }
    return data;
   }));
  }
  reveals.get(qId).then(data=>{if(live)setRecord(data)}).catch(e=>{if(live)setErr(e.message||'Could not load worked answer.')});
  return ()=>{live=false};
 },[qId]);
 if(err)return <div className="work working"><p className="warn" role="alert">{err}</p></div>;
 if(!record)return <div className="work working"><p className="sub">Loading worked answer…</p></div>;
 const bookLines=(!record.source_conflict&&Array.isArray(record.book_solution)&&record.book_solution.length)?record.book_solution:null;
 const lines=bookLines||(record.solution?[record.solution]:['Worked solution unavailable for this question.']);
 const ansKey=record.correct_answer;
 const opts=r.options||r.d?.options||{};
 return <div className="work working"><h3>Worked answer</h3>{!!bookLines&&record.book_page&&<small className="sub">Book solution · p. {record.book_page}</small>}{lines.map((line,i)=><p key={i}>{line}</p>)}{ansKey&&<strong>Answer · {ansKey} — {opts[ansKey]||''}</strong>}</div>
}

function Question({r,pick}){
 const text=r.text??r.d?.text??'';
 const options=r.options||r.d?.options||{};
 const hold=r.hold??r.d?.hold??false;
 const chartSvg=r.chart_svg??null;
 return <>{hold&&<p className="warn">Source transcription needs checking. Study only.</p>}{chartSvg&&<Chart svg={chartSvg}/>}<p className="q">{text}</p><div className="answers">{Object.entries(options).sort().map(([k,v])=><button key={k} className="opt" data-action={'pick:'+k} aria-pressed={pick===k}><b>{k}</b> <span>{v}</span></button>)}</div></>
}

function Chart({svg}){return <div className="chart" dangerouslySetInnerHTML={{__html:sanitizeSvg(svg)}}/>}
function Button({children,cmd,cls='btn'}){return <button className={cls} data-action={cmd}>{children}</button>}
function Back({topics:toTopics=false}){return <Button cls="back" cmd={toTopics?'go:learn':'go:home'}><ArrowLeft size={16} strokeWidth={1.75}/> {toTopics?'All topics':'Home'}</Button>}

function Home({user}){
 const g=React.useContext(Game);
 const [rec,setRec]=useState(null);
 const [ach,setAch]=useState([]);
 useEffect(()=>{
  apiJson('recommendations').then(setRec).catch(()=>{});
  apiJson('achievements').then(r=>setAch((r.items||[]).filter(x=>x.unlocked).slice(0,3))).catch(()=>{});
 },[]);
 const firstName=(user.name||'').trim().split(/\s+/)[0]||user.email.split('@')[0];
 const learnSolved=g?.learn_solved||[];
 const totalSolved=learnSolved.length;
 const totalEligible=(g?.totals||[]).reduce((s,n)=>s+n,0);
 const overallPct=totalEligible?(totalSolved && totalSolved*100<totalEligible?'<1':Math.round((totalSolved/totalEligible)*100)):0;
 const countsByTopic={};
 for(const id of learnSolved){const c=Number(id.split('-')[0]);countsByTopic[c]=(countsByTopic[c]||0)+1;}
 const startedTopics=Object.keys(countsByTopic).length;
 const completedTopics=topics.filter((_,c)=>(g?.totals?.[c]||0)>0&&(countsByTopic[c]||0)>=g.totals[c]).length;
 const fireStreak=g?.fire_streak??0;

 // Weekly Challenge countdown to next Sunday 7:00 PM IST
 const nowIst=new Date(Date.now()+5.5*3600*1000);
 const daysToSun=(7-nowIst.getUTCDay())%7;
 const nextSun=new Date(nowIst);
 nextSun.setUTCDate(nowIst.getUTCDate()+daysToSun);
 nextSun.setUTCHours(19,0,0,0);
 if(nowIst>nextSun)nextSun.setUTCDate(nextSun.getUTCDate()+7);
 const diffH=Math.max(0,Math.floor((nextSun-nowIst)/3600000));
 const countdownText=diffH<24?`${diffH}h until Sunday 7 PM IST`:`${Math.floor(diffH/24)}d ${diffH%24}h until Sunday 7 PM IST`;

 const cards=[
  {name:'Learn',desc:'Lessons, formulas, videos and worked solutions.',path:'learn',cls:'tile-learn',Icon:BookOpen,meta:`${startedTopics} / ${topics.length} topics started`},
  {name:'Live Battle',desc:'Compete 1 vs 1 in real time with synchronized timers.',path:'battle',cls:'tile-roadmap',Icon:Swords,meta:'Create · Join · Quick Match'},
  {name:'Mock Test',desc:'Choose your topics, difficulty and pace.',path:'mock',cls:'tile-mock',Icon:Timer,meta:'Easy · Medium · Hard'},
  {name:'Weekly Challenge',desc:'Solve 25 questions and join the Sunday rankings.',path:'weekly',cls:'tile-weekly',Icon:Trophy,meta:countdownText},
 ];

 return (
  <>
   <section className="home-hero">
    <div className="home-greeting">
     <small>Learning overview</small>
     <h1>Welcome back,<br/>{firstName}</h1>
     <p>Continue your aptitude journey, one problem at a time.</p>
    </div>

    <div className="iridescent-stack">
     <div className="iridescent-card">
      <div className="iridescent-top">
       <span className="iridescent-label">Learning Completion</span>
       <span className="sub num">{totalSolved} / {totalEligible||'…'} solved</span>
      </div>
      <div className="iridescent-big num">{overallPct}%</div>
      <progress className="thin-bar" style={{marginTop:12}} max={totalEligible||1} value={totalSolved}/>
      <div className="iridescent-metrics">
       <div><span>Questions solved</span><strong className="num">{totalSolved}</strong></div>
       <div><span>Topics completed</span><strong className="num">{completedTopics} / {topics.length}</strong></div>
       <div><span>Daily streak</span><strong className="num">🔥 {fireStreak}d</strong></div>
      </div>
     </div>
    </div>
   </section>

   <section className="home-grid">
    {cards.map(({name,desc,path,cls,Icon,meta},index)=>(
     <button className={`home-tile ${cls}`} key={path} data-action={`go:${path}`}>
      <div className="tile-head">
       <span className="object" data-kind={index} aria-hidden="true"><img src={`/art${index}.webp`} alt=""/></span>
       <span className="arrow-circle" aria-hidden="true"><ArrowUpRight size={16} strokeWidth={2}/></span>
      </div>
      <div className="tile-body">
       <h2>{name}</h2>
       <p>{desc}</p>
       <div className="tile-meta num">{meta}</div>
      </div>
     </button>
    ))}
   </section>

   {(rec?.recommended_topic||ach.length>0)&&(
    <section className="u-grid-2" style={{marginTop:16}}>
     {rec?.recommended_topic&&(
      <div className="sheet" style={{margin:0}}>
       <small className="sub">Recommended Next Topic · {rec.suitable_difficulty}</small>
       <h3 style={{margin:'4px 0 6px'}}>{rec.recommended_topic.name}</h3>
       <p className="sub" style={{margin:'0 0 10px'}}>{rec.reason}</p>
       <button type="button" className="btn primary" data-action={`go:learn/${rec.recommended_topic.id}/0`}>
        Continue Learning <ArrowUpRight size={15}/>
       </button>
      </div>
     )}
     {ach.length>0&&(
      <div className="sheet" style={{margin:0}}>
       <small className="sub">Recent Achievements</small>
       <h3 style={{margin:'4px 0 8px'}}>Unlocked Badges</h3>
       <div className="row" style={{flexWrap:'wrap',gap:6}}>
        {ach.map(b=><span key={b.code} className="u-pill primary">{b.title}</span>)}
       </div>
       <button type="button" className="btn" style={{marginTop:12}} data-action="go:profile">
        View All Badges & Heatmap
       </button>
      </div>
     )}
    </section>
   )}

   <footer className="home-footer">
    <Button cmd="go:feedback"><MessageSquare size={16} strokeWidth={1.75}/> Feedback</Button>
   </footer>
  </>
 );
}

function Learn({c,i,items,qData,qLoading,qError,pick,shown,learnStatus,learnBusy,onBookmark,onReport,onAskAI}){
 const meta=items[i],t=topics[c],v=VIDEOS[c];
 const scoreable=meta?!meta.source_conflict&&!meta.hold:false;
 const id=meta?.id||'';
 return (
  <>
   <Back topics/>
   <h1 className="row" style={{gap:12}}><TopicIcon c={c}/><span>{t[0]}</span></h1>
   <section className="sheet">
    <details className="lesson" open>
     <summary>Lesson, formulas and video</summary>
     <h3 className="space">Understand the concept</h3>
     <p>{t[1]}</p>
     <h3>Formula notebook</h3>
     <ul>{FORM[c].map(f=><li key={f}>{f}</li>)}</ul>
     <h3>Video reference</h3>
     <a href={'https://www.youtube.com/watch?v='+v[1]} target="_blank" rel="noopener">{v[0]} <ArrowUpRight size={15} strokeWidth={1.75}/></a>
     <div className="lab space">
      <h3>Try an example</h3>
      <p>{t[7]}</p>
      {[0,1].map(j=><label key={j}>{t[2+j]} <output id={'lv'+j} className="num">{t[4+j]}</output><input type="range" data-slider={j} min="1" max={c===27?(j?59:11):2*t[4+j]+5} defaultValue={t[4+j]}/></label>)}
      <output id="labAnswer" className="num" style={{fontWeight:700}}>Result · {Number(t[6](t[4],t[5]).toFixed(2))}</output>
     </div>
    </details>
   </section>

   <section className="sheet">
    <div className="row spread">
     <b>{meta?label(meta):t[0]}</b>
     <label className="row" style={{gap:8}}>
      <span className="sub">Jump to</span>
      <select className="field" style={{width:'auto'}} id="jump" defaultValue={i}>{items.map((q,j)=><option key={q.id} value={j}>Set {q.set_index+1} · Q{q.q_num}</option>)}</select>
     </label>
    </div>
    {qLoading&&<p className="sub" style={{margin:'14px 0'}}>Loading question…</p>}
    {qError&&<p className="warn" role="alert" style={{margin:'14px 0'}}>{qError}</p>}
    {!qLoading&&!qError&&qData&&<Question r={qData} pick={pick}/>}
    <div className="row" style={{flexWrap:'wrap',gap:8}}>
     {scoreable&&<button className="btn primary" disabled={!pick||learnBusy||!qData} data-action="learn-submit">Submit answer</button>}
     {!shown&&qData&&<Button cmd="reveal">Show worked answer</Button>}
     {id&&<button type="button" className="btn" onClick={()=>onBookmark(id)}><Bookmark size={15}/> Bookmark</button>}
     {id&&<button type="button" className="btn" onClick={()=>onAskAI(id,pick)}><Bot size={15}/> AptiAI</button>}
     {id&&<button type="button" className="btn" onClick={()=>onReport(id)}><Flag size={15}/> Report</button>}
    </div>
    {learnStatus&&<p role="status" className={learnStatus.ok?'good':'warn'} style={{marginTop:10}}>{learnStatus.text}</p>}
    {shown&&qData&&<Worked r={qData}/>}
    <div className="row space">
     {i>0&&<Button cmd={'go:learn/'+c+'/'+(i-1)}>← Previous</Button>}
     {i+1<items.length&&<Button cmd={'go:learn/'+c+'/'+(i+1)}>Next →</Button>}
    </div>
   </section>
  </>
 );
}

function label(r){
 const tid=r.topic_id??r.c;
 const si=r.set_index??r.s??0;
 const qn=r.q_num??r.n??0;
 return (topics[tid]?.[0]||r.topic_name||'')+' · Set '+(si+1)+' · Q'+qn;
}

function Browse({mode,chosen,level}){
 const learn=mode==='learn';
 return (
  <>
   <Back/>
   <h1>{learn?'Learn':'Mock Test'}</h1>
   <section className="sheet">
    <h2>{learn?'Choose a topic':'Select topics'}</h2>
    <div className="search-wrap">
     <Search size={17} strokeWidth={1.75} aria-hidden="true"/>
     <input className="field" type="search" id="search" aria-label="Search topics" placeholder="Find a topic"/>
    </div>
    <div className="grid">
     {topics.map(([name],i)=>learn?(
      <button key={i} className="topic" data-label={name.toLowerCase()} data-action={'go:learn/'+i+'/0'}>
       <Planet c={i}/>
      </button>
     ):(
      <label key={i} className="check" data-label={name.toLowerCase()}>
       <input type="checkbox" data-topic={i} defaultChecked={chosen.has(i)}/>
       <span>{name}</span>
      </label>
     ))}
    </div>
    {!learn&&(
     <div className="space">
      <div className="levels">
       {['easy','medium','hard'].map(l=><button className="btn" key={l} data-level={l} aria-pressed={level===l}>{l.toUpperCase()}</button>)}
      </div>
      <p className="sub">{level==='easy'?'Untimed fundamentals.':level==='medium'?'Timed practice with extra thinking time.':'More complex questions with a shorter time allowance.'}</p>
      <label className="row" style={{gap:10}}>
       <span>Question count</span>
       <input className="field" style={{width:110}} id="count" type="number" min="1" defaultValue="1"/>
      </label>
      <p id="available" className="sub num"/>
      <Button cmd="start" cls="btn primary">Start mock test</Button>
      <p className="warn" role="status" id="notice"/>
     </div>
    )}
   </section>
  </>
 );
}

function Attempt({s}){
 const {items,answers,i}=s,count=answers.filter(Boolean).length,r=items[i];
 return (
  <>
   <Back/>
   <h1>Mock Test</h1>
   <section className="sheet">
    <div className="row spread">
     <b>{label(r)}</b>
     {s.deadline&&<b id="clock">Timing…</b>}
     <span className="sub num">Question {i+1} of {items.length}</span>
    </div>
    <progress className="thin-bar" style={{margin:'12px 0 6px'}} value={count} max={items.length}/>
    <p className="sub num" style={{margin:0}}>{count} answered</p>
    <Question r={r} pick={answers[i]}/>
    <div className="row">
     {i>0&&<Button cmd="prev">← Previous</Button>}
     {i<items.length-1?<Button cls="btn primary" cmd="next">Next →</Button>:<Button cls="btn primary" cmd="finish">Finish and review</Button>}
    </div>
    <p id="notice" role="status" className="warn"/>
   </section>
  </>
 );
}

function Results({s}){
 const reviewMap=new Map((s.receipt?.review||[]).map(x=>[x.id,x]));
 const wrong=[],stats=new Map();
 s.items.forEach((r,i)=>{
  const tid=r.topic_id??r.c;
  const tally=stats.get(tid)||[0,0];
  tally[1]++;
  const rev=reviewMap.get(r.id);
  const ok=rev?Boolean(rev.correct):false;
  if(s.receipt&&!ok){wrong.push(i);tally[0]++;}
  stats.set(tid,tally);
 });
 const score=s.receipt?.score??0,rate=s.items.length?score/s.items.length:0,pct=Math.round(rate*100);
 const circ=2*Math.PI*48,offset=circ*(1-rate);
 const message=rate===1?'Every answer correct. Try another topic mix to check your range.':rate>=.7?'You have a strong base. Work through the missed questions to turn it into consistency.':score?'You already have some methods working. Pick one missed topic below and build from there.':'Start with the first worked answer below. Solve it again on your own, then try the next one.';

 return (
  <>
   <Back/>
   <h1>Mock test result</h1>
   <section className="sheet">
    {s.timedOut&&<p className="warn">Time is up. Your recorded answers have been scored.</p>}
    <div aria-live="polite">
     {s.receipt?(
      <div className="reward">
       <span>{s.receipt.previous===null?'First score for this setup':score>s.receipt.previous?'New personal best!':score===s.receipt.previous?'Personal best matched':'Keep practising'} · Best {Math.max(s.receipt.previous??0,score)}/{s.items.length}{s.receipt.previous!==null&&' · Previous best '+s.receipt.previous+'/'+s.items.length}</span>
      </div>
     ):(
      <p className="sub">{s.saveError?'Progress pending.':'Saving progress…'} {s.saveError&&<Button cmd="sync">Retry</Button>}</p>
     )}
    </div>

    <div className="result-hero">
     <div className="score-ring" aria-hidden="true">
      <svg width="120" height="120" viewBox="0 0 120 120">
       <circle cx="60" cy="60" r="48" fill="none" stroke="rgba(23,23,23,0.08)" strokeWidth="10"/>
       <circle cx="60" cy="60" r="48" fill="none" stroke="#111111" strokeWidth="10" strokeLinecap="round" strokeDasharray={circ} strokeDashoffset={offset}/>
      </svg>
      <span className="score-ring-val num">{pct}%</span>
     </div>
     <div>
      <div className="iridescent-big num">{s.receipt?`${score} / ${s.items.length}`:`… / ${s.items.length}`}</div>
      <p style={{maxWidth:520}}>{s.receipt?message:'Scoring your answers securely on the server…'}</p>
     </div>
    </div>

    <div className="space">
     {[...stats].sort((a,b)=>b[1][0]-a[1][0]).map(([c,[errors,n]])=>(
      <p key={c}><b>{topics[c][0]}</b> · <span className="num">{s.receipt?`${n-errors}/${n} correct`:`${n} questions`}</span>{errors>0&&<><br/><span className="sub">Revision tip · {FORM[c].at(-1)}</span></>}</p>
     ))}
    </div>
   </section>

   {s.receipt&&wrong.length>0&&(
    <section className="sheet">
     <h2>Review {wrong.length} missed question{wrong.length===1?'':'s'}</h2>
     {wrong.map((i,j)=>{const r=s.items[i];const tid=r.topic_id??r.c;const opts=r.options||r.d?.options||{};return (
      <details key={r.id||i} open={j===0}>
       <summary>Question {i+1} · {topics[tid][0]}</summary>
       <p>{r.text??r.d?.text??''}</p>
       {r.chart_svg&&<Chart svg={r.chart_svg}/>}
       <p className="sub">Your choice · {s.answers[i]||'Unanswered'} — {opts[s.answers[i]]||''}</p>
       <Worked r={r}/>
      </details>
     )})}
    </section>
   )}
   <Button cls="btn primary" cmd="go:mock">Choose topics again</Button>
  </>
 );
}

function AdminSessionGuard({initialExpiresAt,logout}){
 const [expiresAt,setExpiresAt]=useState(initialExpiresAt||Math.floor(Date.now()/1000)+900);
 const [remaining,setRemaining]=useState(900);
 const lastActivityRef=React.useRef(Date.now());
 const lastKeepaliveRef=React.useRef(Date.now());

 useEffect(()=>{
  const markActive=()=>{lastActivityRef.current=Date.now()};
  const events=['mousedown','keydown','touchstart','scroll'];
  events.forEach(ev=>window.addEventListener(ev,markActive,{passive:true}));

  const tick=setInterval(()=>{
   const nowSec=Math.floor(Date.now()/1000);
   const rem=Math.max(0,expiresAt-nowSec);
   setRemaining(rem);
   if(rem<=0){
    clearInterval(tick);
    logout();
    return;
   }
   const idleMs=Date.now()-lastActivityRef.current;
   const sinceKeepaliveMs=Date.now()-lastKeepaliveRef.current;
   if(rem>60&&idleMs<90000&&sinceKeepaliveMs>120000){
    lastKeepaliveRef.current=Date.now();
    adminApi('admin/security/keepalive',{method:'POST',body:{}})
     .then(res=>{if(res.expires_at)setExpiresAt(res.expires_at)})
     .catch(err=>{if(err?.status===401)logout()});
   }
  },1000);

  const poll=setInterval(()=>{
   adminApi('admin/security/session-status')
    .then(res=>{if(res.expires_at)setExpiresAt(res.expires_at)})
    .catch(err=>{if(err?.status===401)logout()});
  },20000);

  return ()=>{
   events.forEach(ev=>window.removeEventListener(ev,markActive));
   clearInterval(tick);
   clearInterval(poll);
  };
 },[expiresAt,logout]);

 async function staySignedIn(){
  try{
   const res=await adminApi('admin/security/keepalive',{method:'POST',body:{}});
   if(res.expires_at)setExpiresAt(res.expires_at);
   lastActivityRef.current=Date.now();
   lastKeepaliveRef.current=Date.now();
  }catch{
   logout();
  }
 }

 if(remaining>60)return null;
 return (
  <div className="sec-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="sec-timeout-title">
   <div className="sheet sec-modal">
    <h2 id="sec-timeout-title">Session Expiring Soon</h2>
    <p className="sub">
     For your security, your administrator session will automatically expire due to inactivity in{' '}
     <strong className="num">{remaining}s</strong>.
    </p>
    <div className="row" style={{gap:10,justifyContent:'flex-end',marginTop:16}}>
     <button type="button" className="btn" onClick={logout}>Log out</button>
     <button type="button" className="btn primary" onClick={staySignedIn}>Stay Signed In</button>
    </div>
   </div>
  </div>
 );
}

const STUDENT_NAV = [
 {group:'Practice & Learn',items:[
  ['home','Home',HomeIcon],
  ['learn','Learn',BookOpen],
  ['roadmap','Roadmap',Compass],
  ['mock','Mock Test',Timer],
 ]},
 {group:'Compete & Rank',items:[
  ['weekly','Weekly Challenge',Trophy],
  ['battle','Live Battle',Swords],
  ['leaderboard','Leaderboard',Trophy],
 ]},
 {group:'Career & Insights',items:[
  ['companies','Company Prep',Briefcase],
  ['analytics','Analytics',BarChart3],
  ['bookmarks','Bookmarks',Bookmark],
  ['mistakes','Mistake Notebook',BookMarked],
 ]},
 {group:'Account',items:[
  ['profile','Profile',User],
  ['feedback','Feedback',MessageSquare],
  ['settings','Settings',Settings],
 ]},
];

export default function Campus({user,logout}){
 const [view,setView]=useState({nav:null,page:null,activeMock:false});
 const [sidebarOpen,setSidebarOpen]=useState(false);
 const [toasts,setToasts]=useState([]);
 const [aiState,setAiState]=useState({open:false,questionId:'',selectedAnswer:''});
 const [reportQid,setReportQid]=useState('');

 function notify(message,kind='good'){
  const id=Date.now()+Math.random();
  setToasts(prev=>[...prev,{id,message,kind}]);
  setTimeout(()=>setToasts(prev=>prev.filter(t=>t.id!==id)),4200);
 }

 useEffect(()=>{
  const appEl=document.getElementById('app');
  if(!appEl)return;
  initialize(appEl,user,logout,setView,{
   notify,
   openAI:(questionId,selectedAnswer='')=>setAiState({open:true,questionId,selectedAnswer}),
   openReport:(qidStr)=>setReportQid(qidStr),
   closeSidebar:()=>setSidebarOpen(false),
   toggleSidebar:()=>setSidebarOpen(o=>!o),
  });
 },[]);

 const curRoute=location.hash.slice(1).split('/')[0]||'home';
 return (
  <>
   {view.nav}
   <div className="u-shell">
    {!user.admin&&!view.activeMock&&(
     <aside className={`u-sidebar ${sidebarOpen?'open':''}`} aria-label="Feature navigation">
      {STUDENT_NAV.map(grp=>(
       <React.Fragment key={grp.group}>
        <div className="u-nav-group">{grp.group}</div>
        {grp.items.map(([key,label,Icon])=>(
         <button
          key={key}
          type="button"
          className={`u-nav-item ${curRoute===key?'active':''}`}
          data-action={`go:${key}`}
          onClick={()=>setSidebarOpen(false)}
         >
          <Icon size={16} strokeWidth={1.85}/>
          <span>{label}</span>
         </button>
        ))}
       </React.Fragment>
      ))}
     </aside>
    )}
    <main id="app" className="u-main" data-route={user.admin?'admin':curRoute}>
     <React.Suspense fallback={<SkeletonBlock rows={4}/>}>
      {view.page}
     </React.Suspense>
    </main>
   </div>
   {user.admin&&<AdminSessionGuard initialExpiresAt={user.session_expires_at} logout={logout}/>}
   <ToastStack toasts={toasts} onDismiss={id=>setToasts(prev=>prev.filter(t=>t.id!==id))}/>
   <ReportQuestionModal questionId={reportQid} open={Boolean(reportQid)} onClose={()=>setReportQid('')} onNotify={notify}/>
   <AptiAIPanel questionId={aiState.questionId} selectedAnswer={aiState.selectedAnswer} open={aiState.open} onClose={()=>setAiState(s=>({...s,open:false}))}/>
  </>
 );
}

function initialize(app,user,logout,setView,ui){
 let game=null,fireOpen=false,weeklyData=null,weeklyLoading=false,weeklyError='',adminThreadId=null,notifRefresh=0;
 const outbox='leet.game.'+user.id+'.';

 function openThread(item){
  if(user.admin){
   if(item&&typeof item==='object'&&item.kind==='security'){
    go('security');
    return;
   }
   adminThreadId=typeof item==='object'?item.feedback_id:item;
   if(route()==='security')go('home');
   else render();
   return;
  }
  const fid=typeof item==='object'?item.feedback_id:item;
  go('feedback/'+fid);
 }

 async function bookmarkQ(questionId){
  try{
   await apiJson('bookmarks',{method:'POST',body:{question_id:questionId}});
   ui.notify('Question saved to Bookmarks.','good');
  }catch(e){ui.notify(e.message||'Could not save bookmark.','err');}
 }

 async function loadWeekly(){
  if(weeklyLoading)return;
  weeklyLoading=true;weeklyError='';render();
  try{
   const res=await fetch('/api/weekly');
   if(!res.ok)throw Error('Could not load weekly progress.');
   weeklyData=await res.json();
  }catch(e){weeklyError=e.message||'Could not load weekly progress.';}
  finally{weeklyLoading=false;render();}
 }

 function openFire(){fireOpen=true;render();}
 function closeFire(){if(fireOpen){fireOpen=false;render();}}
 function updateFire(fire_solved,fire_streak){
  if(game){game={...game,fire_solved,fire_streak};render();}
 }

 async function submitLearn(){
  const [,a,b]=route().split('/');
  const meta=topicLists.get(+a)?.[+b];
  if(!meta||!learnPick||learnBusy)return;
  learnBusy=true;learnStatus=null;render();
  try{
   const headers={'Content-Type':'application/json'};
   const csrf=getCookie('leet_csrf');if(csrf)headers['X-CSRF-Token']=csrf;
   const res=await fetch('/api/learn/solve',{method:'POST',headers,body:JSON.stringify({id:meta.id,answer:learnPick})});
   const data=await res.json();
   if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'Could not check answer.');
   if(game)game={...game,learn_solved:data.learn_solved};
   learnStatus=data.correct?{ok:true,text:'Correct! Recorded in your Learn progress.'}:{ok:false,text:'Incorrect. Try again or view the worked answer.'};
  }catch(e){learnStatus={ok:false,text:e.message||'Could not submit answer.'};}
  finally{learnBusy=false;render();}
 }

 async function refresh(){
  const [gameRes,topicsRes]=await Promise.all([fetch('/api/game'),fetch('/api/topics')]);
  if(!gameRes.ok)throw Error();
  const state=await gameRes.json();state.counts={};
  for(const id of state.solved){const c=id.split('-')[0];state.counts[c]=(state.counts[c]||0)+1}
  if(topicsRes.ok){
   const td=await topicsRes.json();
   state.totals=(td.items||[]).map(t=>t.eligible_count||0);
  }else{
   state.totals=topics.map(()=>0);
  }
  game=state;render()
 }

 const pending=new Set();
 async function sync(id){
  if(pending.has(id))return;
  const body=localStorage.getItem(outbox+id);if(!body)return;
  pending.add(id);
  try{
   const headers={'Content-Type':'application/json'};
   const csrf=getCookie('leet_csrf');if(csrf)headers['X-CSRF-Token']=csrf;
   const res=await fetch('/api/game/run',{method:'POST',headers,body});
   if(!res.ok)throw Error();
   const receipt=await res.json();if(session?.id===id){session.receipt=receipt;session.saveError=false;}
   localStorage.removeItem(outbox+id);await refresh()
  }catch{if(session?.id===id)session.saveError=true;render()}
  finally{pending.delete(id)}
 }

 function submit(){
  if(!session||session.finished)return;
  session.finished=true;
  const sid=session.id;
  if(session.serverAuthoritative){
   const headers={'Content-Type':'application/json'};
   const csrf=getCookie('leet_csrf');if(csrf)headers['X-CSRF-Token']=csrf;
   fetch('/api/mock/'+encodeURIComponent(sid)+'/submit',{method:'POST',headers})
    .then(async res=>{
     const data=await res.json().catch(()=>({}));
     if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'Could not submit mock test.');
     return data;
    })
    .then(receipt=>{
     if(session?.id===sid){
      session.receipt=receipt;
      session.saveError=false;
      // Align local answers array with authoritative server receipt
      if(Array.isArray(receipt.review)){
       session.answers=receipt.review.map(x=>x.selected_answer||'');
      }
     }
     refresh().catch(()=>{});
     render();
    })
    .catch(()=>{
     if(session?.id===sid)session.saveError=true;
     render();
    });
   return;
  }
  const body={id:sid,level,mode:'mock',topics:session.topics,ids:session.items.map(r=>r.id),answers:session.answers};
  localStorage.setItem(outbox+sid,JSON.stringify(body));sync(sid)
 }

 function saveServerAnswer(qId,answer){
  if(!session?.serverAuthoritative||!session.id||!qId||!answer)return;
  const sid=session.id;
  const headers={'Content-Type':'application/json'};
  const csrf=getCookie('leet_csrf');if(csrf)headers['X-CSRF-Token']=csrf;
  fetch('/api/mock/'+encodeURIComponent(sid)+'/answer',{
   method:'POST',
   headers,
   body:JSON.stringify({question_id:qId,answer}),
  }).then(async res=>{
   if(res.status===409){
    submit();
    render();
    return;
   }
   if(res.ok){
    const d=await res.json().catch(()=>null);
    if(d&&d.remaining_seconds!==null&&d.remaining_seconds!==undefined&&session?.id===sid){
     session.deadline=Date.now()+d.remaining_seconds*1000;
    }
   }
  }).catch(()=>{});
 }

 function makeId(){return '10000000-1000-4000-8000-100000000000'.replace(/[018]/g,c=>(c^crypto.getRandomValues(new Uint8Array(1))[0]&15>>c/4).toString(16))}

 const topicLists=new Map();
 const topicListPending=new Set();
 const questionCache=new Map();
 const questionPending=new Set();
 let currentQError='';

 function ensureTopicList(c){
  if(topicLists.has(c)||topicListPending.has(c))return;
  topicListPending.add(c);
  fetch('/api/topics/'+c+'/questions?limit=500').then(async res=>{
   if(!res.ok)throw Error('Could not load topic questions.');
   return res.json();
  }).then(data=>{
   topicLists.set(c,data.items||[]);
  }).catch(()=>{
   topicLists.set(c,[]);
  }).finally(()=>{
   topicListPending.delete(c);
   render();
  });
 }

 function ensureQuestion(qId){
  if(!qId||questionCache.has(qId)||questionPending.has(qId))return;
  questionPending.add(qId);
  currentQError='';
  fetch('/api/questions/'+encodeURIComponent(qId)).then(async res=>{
   const data=await res.json().catch(()=>({}));
   if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'Could not load question.');
   return data;
  }).then(data=>{
   questionCache.set(qId,data);
   currentQError='';
  }).catch(e=>{
   currentQError=e.message||'Could not load question.';
  }).finally(()=>{
   questionPending.delete(qId);
   render();
  });
 }

 function render(){
  const rawRoute=route().split('?')[0];
  const [mode,a,b]=rawRoute.split('/');let page;
  if(mode==='verify-certificate'&&a){
   page=<VerifyCertificatePage certId={a}/>;
  }else if(user.admin){
   if(mode==='security'){
    page=<SecurityCenter onBackToInbox={()=>go('home')} onSessionExpired={logout} onLogout={logout}/>;
   }else{
    page=<AdminDashboard user={user} activeFeedbackId={adminThreadId} onNotify={ui.notify}/>;
   }
  }
  else if(mode==='feedback')page=<Feedback selectedThreadId={a} onSubmitted={()=>{notifRefresh+=1;render()}}/>;
  else if(mode==='home')page=<Home user={user}/>;
  else if(mode==='profile'){
   if(!weeklyData&&!weeklyLoading&&!weeklyError)queueMicrotask(loadWeekly);
   page=<ProfilePage user={user} weekly={weeklyData} weeklyLoading={weeklyLoading} weeklyError={weeklyError} onRetryWeekly={loadWeekly} onNotify={ui.notify}/>;
  }
  else if(mode==='roadmap')page=<RoadmapPage/>;
  else if(mode==='weekly')page=<Weekly/>;
  else if(mode==='battle')page=<BattlePage user={user} onNotify={ui.notify}/>;
  else if(mode==='leaderboard')page=<LeaderboardPage/>;
  else if(mode==='companies')page=<CompaniesPage onNotify={ui.notify}/>;
  else if(mode==='analytics')page=<AnalyticsPage onNotify={ui.notify}/>;
  else if(mode==='bookmarks')page=<BookmarksPage onNotify={ui.notify} onAskAI={ui.openAI}/>;
  else if(mode==='mistakes')page=<MistakesPage onNotify={ui.notify} onAskAI={ui.openAI}/>;
  else if(mode==='settings')page=<SettingsPage onNotify={ui.notify}/>;
  else if(['mock','learn'].includes(mode)&&a===undefined){
   if(chooser!==mode){chosen.clear();chooser=mode}page=<Browse key={mode} mode={mode} chosen={chosen} level={level}/>;
  }else if(mode==='learn'&&a!==undefined&&b!==undefined&&topics[+a]){
   const c=+a,idx=Math.max(0,+b||0);
   ensureTopicList(c);
   const items=topicLists.get(c)||[];
   const meta=items[idx]||null;
   if(meta)ensureQuestion(meta.id);
   const qData=meta?questionCache.get(meta.id)||null:null;
   const qLoading=!topicLists.has(c)||(meta&&!qData&&!currentQError);
   page=<Learn key={a+'/'+b} c={c} i={idx} items={items} qData={qData} qLoading={qLoading} qError={currentQError} pick={learnPick} shown={shown} learnStatus={learnStatus} learnBusy={learnBusy} onBookmark={bookmarkQ} onReport={ui.openReport} onAskAI={ui.openAI}/>;
  }else if(a==='session'&&mode===session?.mode)page=session.finished?<Results s={session}/>:<Attempt s={session}/>;
  else{if(location.hash!=='#home')history.replaceState(null,'','#home');page=<Home user={user}/>;}

  const onHome=!user.admin&&rawRoute==='home';
  if(!onHome)fireOpen=false;

  flushSync(()=>setView({
   activeMock:activeMock(),
   nav:(
    <Game.Provider value={game}>
     <TopNav onToggleSidebar={user.admin?undefined:ui.toggleSidebar} user={user} fireOpen={fireOpen} onOpenFire={openFire} onSelectThread={openThread} notifRefresh={notifRefresh} logout={logout} activeMock={activeMock()}/>
    </Game.Provider>
   ),
   page:(
    <Game.Provider value={game}>
     {page}
     {onHome&&fireOpen&&<FireModal onSolvedChange={updateFire} onClose={closeFire}/>}
    </Game.Provider>
   ),
  }));
  capacity();
 }

 let session=null,learnPick="",chosen=new Set(),chooser="",shown=false,learnStatus=null,learnBusy=false,mockStartBusy=false;
 let lastAvailKey='',lastAvailCount=null;
 function route(){return location.hash.slice(1)||"home"}
 function go(path){if(route()===path)render();else location.hash=path}
 function capacity(){
  const el=document.getElementById("available");
  if(!el||route()!=='mock')return;
  const list=[...chosen].sort((x,y)=>x-y);
  if(!list.length){el.textContent="0 questions available";lastAvailKey='';lastAvailCount=0;return;}
  const key=list.join(',')+'|'+level;
  if(key===lastAvailKey&&lastAvailCount!==null){el.textContent=lastAvailCount+" questions available";return;}
  lastAvailKey=key;
  el.textContent="Checking availability…";
  fetch('/api/mock/availability?topics='+encodeURIComponent(list.join(','))+'&level='+encodeURIComponent(level))
   .then(r=>r.ok?r.json():{available:0})
   .then(d=>{
    if(lastAvailKey!==key)return;
    lastAvailCount=d.available??0;
    const node=document.getElementById("available");
    if(node)node.textContent=lastAvailCount+" questions available";
   }).catch(()=>{
    if(lastAvailKey===key){
     const node=document.getElementById("available");
     if(node)node.textContent="Could not check availability.";
    }
   });
 }
 async function start(mode){
  if(mode!=='mock'||mockStartBusy)return;
  const list=[...chosen].sort((x,y)=>x-y);
  const n=Number(document.getElementById("count").value);
  const notice=document.getElementById("notice");
  if(!list.length||!Number.isInteger(n)||n<1){
   if(notice)notice.textContent="Select topics and choose a valid question count.";
   return;
  }
  mockStartBusy=true;
  if(notice)notice.textContent="Preparing mock test…";
  try{
   const headers={'Content-Type':'application/json'};
   const csrf=getCookie('leet_csrf');if(csrf)headers['X-CSRF-Token']=csrf;
   const res=await fetch('/api/mock/start',{method:'POST',headers,body:JSON.stringify({topics:list,level,count:n})});
   const data=await res.json().catch(()=>({}));
   if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'Could not start mock test.');
   const items=data.questions||[];
   if(!items.length)throw Error('No questions available for this selection.');
   session={
    id:data.session_id,
    lock_id:data.lock_id,
    serverAuthoritative:true,
    topics:list,
    mode:'mock',
    items,
    answers:items.map(q=>data.answers?.[q.id]||""),
    i:0,
    finished:false,
    deadline:data.remaining_seconds!==null&&data.remaining_seconds!==undefined?Date.now()+data.remaining_seconds*1000:null,
   };
   persistMock();
   go("mock/session");
  }catch(e){
   const nEl=document.getElementById("notice");
   if(nEl)nEl.textContent=e.message||'Could not start mock test.';
  }finally{
   mockStartBusy=false;
  }
 }

 document.addEventListener("click",e=>{
  const action=e.target.closest("[data-action]")?.dataset.action;if(!action)return;
  const [cmd,val]=action.split(":");
  if(cmd==="sync"){if(session?.serverAuthoritative)submit();else sync(session.id);return}
  if(cmd==="go"){go(val);return}
  if(cmd==="start"){start(route());return}
  if(cmd==="reveal"){shown=true;render();return}
  if(cmd==="learn-submit"){submitLearn();return}
  if(cmd==="pick"){
   if(route().startsWith("learn/")){learnPick=val;learnStatus=null;}
   else if(session){
    session.answers[session.i]=val;
    const qObj=session.items[session.i];
    if(qObj?.id)saveServerAnswer(qObj.id,val);
   }
   render();return
  }
  if(cmd==="next"||cmd==="prev"){session.i+=cmd==="next"?1:-1;render();return}
  if(cmd==="finish"){
   const missing=session.answers.indexOf("");if(missing!==-1){session.i=missing;render();document.getElementById("notice").textContent="Answer this question to complete your attempt.";return}
   submit();render();window.scrollTo(0,0)
  }
 });
 app.addEventListener("change",e=>{if(e.target.dataset.topic!==undefined){const c=Number(e.target.dataset.topic);if(e.target.checked)chosen.add(c);else chosen.delete(c);capacity()}else if(e.target.id==="jump")go("learn/"+route().split("/")[1]+"/"+e.target.value)});
 app.addEventListener("input",e=>{if(e.target.id==="search"){const needle=e.target.value.toLowerCase();app.querySelectorAll("[data-label]").forEach(el=>el.style.display=el.dataset.label.includes(needle)?"":"none")}if(e.target.dataset.slider!==undefined){const t=topics[+route().split("/")[1]],values=Array.from(app.querySelectorAll("[data-slider]"),el=>+el.value);values.forEach((v,i)=>document.getElementById("lv"+i).textContent=v);document.getElementById("labAnswer").textContent="Result · "+Number(t[6](...values).toFixed(2))}});
 window.addEventListener("hashchange",()=>{shown=false;learnPick="";learnStatus=null;learnBusy=false;currentQError='';render();window.scrollTo(0,0)});
 let level="easy", lockedHash=false;
 const saveKey="leetapptitude.mock.v2."+user.id;
 const activeMock=()=>session?.mode==="mock"&&!session.finished;
 function persistMock(){
  try{if(activeMock())localStorage.setItem(saveKey,JSON.stringify({id:session.id,lock_id:session.lock_id||null,topics:session.topics,items:session.items,answers:session.answers,i:session.i,level,deadline:session.deadline}));else localStorage.removeItem(saveKey)}catch{}
 }
 async function resumeMock(){
  try{
   const res=await fetch('/api/mock/active');
   if(res.ok){
    const data=await res.json();
    if(data.active&&data.session){
     const s=data.session;
     level=s.level||'easy';
     session={
      id:s.session_id,
      lock_id:s.lock_id,
      serverAuthoritative:true,
      topics:s.topics||[],
      mode:'mock',
      items:s.questions||[],
      answers:(s.questions||[]).map(q=>s.answers?.[q.id]||""),
      i:0,
      finished:false,
      deadline:s.remaining_seconds!==null&&s.remaining_seconds!==undefined?Date.now()+s.remaining_seconds*1000:null,
     };
     persistMock();
     location.hash="mock/session";
     expire();
     render();
     return;
    }
   }
  }catch{}
  try{localStorage.removeItem(saveKey)}catch{}
 }
 function expire(){
  if(activeMock()&&session.deadline&&Date.now()>=session.deadline){submit();session.timedOut=true;persistMock();render();return true}return false;
 }
 function tick(){
  if(expire()||!activeMock()||!session.deadline)return;
  const seconds=Math.max(0,Math.ceil((session.deadline-Date.now())/1000)),clock=document.getElementById("clock");
  if(clock)clock.textContent=Math.floor(seconds/60)+":"+String(seconds%60).padStart(2,"0");
 }
 function duration(r){
  const tid=r.topic_id??r.c??0;
  const txt=r.text??r.d?.text??'';
  const topic=tid>=35?1.45:[3,4,8,9,23,24,29,30].includes(tid)?1.25:1;
  const size=Math.min(1.35,1+txt.length/1500);
  return Math.round((level==="medium"?115:65)*topic*size);
 }
 function warnExit(){
  const msg=document.getElementById("notice");if(msg){msg.textContent="Please complete and submit your mock test before exiting.";msg.scrollIntoView?.({block:"nearest"})}
 }
 const oldGo=go;
 go=function(path){if(activeMock()&&path!=="mock/session"){warnExit();return}oldGo(path)};
 const oldRender=render;
 render=function(){
  if(activeMock()&&route()!=="mock/session"){history.replaceState(null,"","#mock/session");lockedHash=true}
  oldRender();
  if(lockedHash){lockedHash=false;warnExit()}
 };
 window.addEventListener("beforeunload",event=>{if(activeMock()){persistMock();event.preventDefault();event.returnValue=""}});
 document.addEventListener("visibilitychange",()=>{if(!document.hidden)tick()});
 window.addEventListener("pageshow",tick);
 app.addEventListener("click",event=>{
  if(expire()){event.stopImmediatePropagation();return}
  const b=event.target.closest("[data-level]");
  if(b){level=b.dataset.level;render();event.stopImmediatePropagation()}
 },true);
 app.addEventListener("click",()=>{if(activeMock())persistMock();else if(session?.finished&&session.mode==="mock")persistMock()});
 setInterval(tick,500);
 queueMicrotask(()=>{resumeMock();render();refresh().catch(()=>{});for(const k of Object.keys(localStorage))if(k.startsWith(outbox))sync(k.slice(outbox.length))})
}
