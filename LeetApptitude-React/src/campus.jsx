import {Feedback,Inbox} from './feedback';
import {SecurityCenter} from './SecurityCenter';
import {adminApi} from './webauthn';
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
import {BOOK,CHARTS,FORM,VIDEOS,topics} from './bank';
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

const solutions=new Map();
function Worked({r}){
 const [record,setRecord]=useState(null);
 useEffect(()=>{let live=true;setRecord(null);
 if(!solutions.has(r.c))solutions.set(r.c,fetch('/api/solutions/'+r.c).then(res=>{if(!res.ok)throw Error();return res.json()}).catch(e=>{solutions.delete(r.c);throw e}));
 solutions.get(r.c).then(data=>{if(live)setRecord(data[r.s+'-'+r.n])}).catch(()=>{});
 return ()=>{live=false}},[r]);
 const source=record&&!r.d.sourceConflict&&record[1].length;
 const lines=source?record[1]:[r.d.solution];
 return <div className="work working"><h3>Worked answer</h3>{!!source&&<small className="sub">Book solution · p. {record[0]}</small>}{lines.map((line,i)=><p key={i}>{line}</p>)}<strong>Answer · {r.key} — {r.d.options[r.key]}</strong></div>
}

function Question({r,pick}){
 return <>{r.d.hold&&<p className="warn">Source transcription needs checking. Study only.</p>}{r.d.context&&<Chart r={r}/>}<p className="q">{r.d.text}</p><div className="answers">{Object.entries(r.d.options).sort().map(([k,v])=><button key={k} className="opt" data-action={'pick:'+k} aria-pressed={pick===k}><b>{k}</b> <span>{v}</span></button>)}</div></>
}

function Chart({r}){return <div className="chart" dangerouslySetInnerHTML={{__html:CHARTS[r.d.context]}}/>}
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

function Learn({c,i,items,pick,shown,learnStatus,learnBusy,onBookmark,onReport,onAskAI}){
 const r=items[i],t=topics[c],v=VIDEOS[c],scoreable=!r.d.sourceConflict&&!r.d.hold,id=qid(r);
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
     <b>{label(r)}</b>
     <label className="row" style={{gap:8}}>
      <span className="sub">Jump to</span>
      <select className="field" style={{width:'auto'}} id="jump" defaultValue={i}>{items.map((q,j)=><option key={j} value={j}>Set {q.s+1} · Q{q.n}</option>)}</select>
     </label>
    </div>
    <Question r={r} pick={pick}/>
    <div className="row" style={{flexWrap:'wrap',gap:8}}>
     {scoreable&&<button className="btn primary" disabled={!pick||learnBusy} data-action="learn-submit">Submit answer</button>}
     {!shown&&<Button cmd="reveal">Show worked answer</Button>}
     <button type="button" className="btn" onClick={()=>onBookmark(id)}><Bookmark size={15}/> Bookmark</button>
     <button type="button" className="btn" onClick={()=>onAskAI(id,pick)}><Bot size={15}/> AptiAI</button>
     <button type="button" className="btn" onClick={()=>onReport(id)}><Flag size={15}/> Report</button>
    </div>
    {learnStatus&&<p role="status" className={learnStatus.ok?'good':'warn'} style={{marginTop:10}}>{learnStatus.text}</p>}
    {shown&&<Worked r={r}/>}
    <div className="row space">
     {i>0&&<Button cmd={'go:learn/'+c+'/'+(i-1)}>← Previous</Button>}
     {i+1<items.length&&<Button cmd={'go:learn/'+c+'/'+(i+1)}>Next →</Button>}
    </div>
   </section>
  </>
 );
}

function label(r){return topics[r.c][0]+' · Set '+(r.s+1)+' · Q'+r.n}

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
 const wrong=[],stats=new Map();
 s.items.forEach((r,i)=>{const tally=stats.get(r.c)||[0,0];tally[1]++;if(s.answers[i]!==r.key){wrong.push(i);tally[0]++}stats.set(r.c,tally)});
 const score=s.items.length-wrong.length,rate=score/s.items.length,pct=Math.round(rate*100);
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
      <div className="iridescent-big num">{score} / {s.items.length}</div>
      <p style={{maxWidth:520}}>{message}</p>
     </div>
    </div>

    <div className="space">
     {[...stats].sort((a,b)=>b[1][0]-a[1][0]).map(([c,[errors,n]])=>(
      <p key={c}><b>{topics[c][0]}</b> · <span className="num">{n-errors}/{n} correct</span>{errors>0&&<><br/><span className="sub">Revision tip · {FORM[c].at(-1)}</span></>}</p>
     ))}
    </div>
   </section>

   {wrong.length>0&&(
    <section className="sheet">
     <h2>Review {wrong.length} missed question{wrong.length===1?'':'s'}</h2>
     {wrong.map((i,j)=>{const r=s.items[i];return (
      <details key={i} open={j===0}>
       <summary>Question {i+1} · {topics[r.c][0]}</summary>
       <p>{r.d.text}</p>
       {r.d.context&&<Chart r={r}/>}
       <p className="sub">Your choice · {s.answers[i]||'Unanswered'} — {r.d.options[s.answers[i]]}</p>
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
  const [,a,b]=route().split('/'),r=chapters[+a]?.[+b];
  if(!r||!learnPick||learnBusy)return;
  learnBusy=true;learnStatus=null;render();
  try{
   const res=await fetch('/api/learn/solve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:qid(r),answer:learnPick})});
   const data=await res.json();
   if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'Could not check answer.');
   if(game)game={...game,learn_solved:data.learn_solved};
   learnStatus=data.correct?{ok:true,text:'Correct! Recorded in your Learn progress.'}:{ok:false,text:'Incorrect. Try again or view the worked answer.'};
  }catch(e){learnStatus={ok:false,text:e.message||'Could not submit answer.'};}
  finally{learnBusy=false;render();}
 }

 async function refresh(){
  const res=await fetch('/api/game');if(!res.ok)throw Error();
  const state=await res.json();state.counts={};
  for(const id of state.solved){const c=id.split('-')[0];state.counts[c]=(state.counts[c]||0)+1}
  state.totals=chapters.map(items=>items.filter(r=>!r.d.sourceConflict&&!r.d.hold).length);
  game=state;render()
 }

 const pending=new Set();
 async function sync(id){
  if(pending.has(id))return;
  const body=localStorage.getItem(outbox+id);if(!body)return;
  pending.add(id);
  try{
   const res=await fetch('/api/game/run',{method:'POST',headers:{'Content-Type':'application/json'},body});
   if(!res.ok)throw Error();
   const receipt=await res.json();if(session?.id===id)session.receipt=receipt;
   localStorage.removeItem(outbox+id);await refresh()
  }catch{if(session?.id===id)session.saveError=true;render()}
  finally{pending.delete(id)}
 }

 function submit(){
  session.finished=true;
  const body={id:session.id,level,mode:'mock',topics:session.topics,ids:session.items.map(qid),answers:session.answers};
  localStorage.setItem(outbox+session.id,JSON.stringify(body));sync(session.id)
 }

 function makeId(){return '10000000-1000-4000-8000-100000000000'.replace(/[018]/g,c=>(c^crypto.getRandomValues(new Uint8Array(1))[0]&15>>c/4).toString(16))}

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
  else if(mode==='weekly')page=<Weekly lookup={lookup}/>;
  else if(mode==='battle')page=<BattlePage user={user} onNotify={ui.notify}/>;
  else if(mode==='leaderboard')page=<LeaderboardPage/>;
  else if(mode==='companies')page=<CompaniesPage onNotify={ui.notify}/>;
  else if(mode==='analytics')page=<AnalyticsPage onNotify={ui.notify}/>;
  else if(mode==='bookmarks')page=<BookmarksPage onNotify={ui.notify} onAskAI={ui.openAI}/>;
  else if(mode==='mistakes')page=<MistakesPage onNotify={ui.notify} onAskAI={ui.openAI}/>;
  else if(mode==='settings')page=<SettingsPage onNotify={ui.notify}/>;
  else if(['mock','learn'].includes(mode)&&a===undefined){
   if(chooser!==mode){chosen.clear();chooser=mode}page=<Browse key={mode} mode={mode} chosen={chosen} level={level}/>;
  }else if(mode==='learn'&&chapters[+a]?.[+b])page=<Learn key={a+'/'+b} c={+a} i={+b} items={chapters[+a]} pick={learnPick} shown={shown} learnStatus={learnStatus} learnBusy={learnBusy} onBookmark={bookmarkQ} onReport={ui.openReport} onAskAI={ui.openAI}/>;
  else if(a==='session'&&mode===session?.mode)page=session.finished?<Results s={session}/>:<Attempt s={session}/>;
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
     {onHome&&fireOpen&&<FireModal lookup={lookup} onSolvedChange={updateFire} onClose={closeFire}/>}
    </Game.Provider>
   ),
  }));
  capacity();
 }

 const chapters=BOOK.map((ch,c)=>ch.sets.flatMap((set,s)=>set.questions.filter(q=>q.at(-1).text).map(q=>({c,s,n:q[0],key:q[2],d:q.at(-1)}))));
 const lookup=new Map(chapters.flat().map(r=>[qid(r),r]));
 chapters.forEach(items=>{const k=Math.round(items.length*.6);items.forEach((r,i)=>r.practice=Math.round((i+1)*k/items.length)>Math.round(i*k/items.length))});
 let session=null,learnPick="",chosen=new Set(),chooser="",shown=false,learnStatus=null,learnBusy=false;
 function route(){return location.hash.slice(1)||"home"}
 function go(path){if(route()===path)render();else location.hash=path}
 function available(mode){return mode==="mock"?[...chosen].flatMap(c=>tiers[c][level]):[]}
 function capacity(){const el=document.getElementById("available");if(el)el.textContent=available(route()).length+" questions available";}
 function start(mode){
  let items=available(mode),n=Number(document.getElementById("count").value);
  if(!Number.isInteger(n)||n<1||n>items.length){document.getElementById("notice").textContent="Select topics and choose a question count within the available total.";return}
  for(let i=0;i<n;i++){const j=i+Math.floor(Math.random()*(items.length-i));[items[i],items[j]]=[items[j],items[i]]}items=items.slice(0,n);
  session={id:makeId(),topics:[...chosen],mode:'mock',items,answers:Array(n).fill(""),i:0,finished:false,deadline:level!=="easy"?Date.now()+items.reduce((s,r)=>s+duration(r),0)*1000:null};persistMock();go("mock/session");
 }

 document.addEventListener("click",e=>{
  const action=e.target.closest("[data-action]")?.dataset.action;if(!action)return;
  const [cmd,val]=action.split(":");
  if(cmd==="sync"){sync(session.id);return}
  if(cmd==="go"){go(val);return}
  if(cmd==="start"){start(route());return}
  if(cmd==="reveal"){shown=true;render();return}
  if(cmd==="learn-submit"){submitLearn();return}
  if(cmd==="pick"){
   if(route().startsWith("learn/")){learnPick=val;learnStatus=null;}else session.answers[session.i]=val;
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
 window.addEventListener("hashchange",()=>{shown=false;learnPick="";learnStatus=null;learnBusy=false;render();window.scrollTo(0,0)});
 let level="easy", lockedHash=false;
 const saveKey="leetapptitude.mock.v2."+user.id;
 const activeMock=()=>session?.mode==="mock"&&!session.finished;
 function persistMock(){
  try{if(activeMock())localStorage.setItem(saveKey,JSON.stringify({id:session.id,topics:session.topics,ids:session.items.map(r=>[r.c,r.s,r.n]),answers:session.answers,i:session.i,level,deadline:session.deadline}));else localStorage.removeItem(saveKey)}catch{}
 }
 function resumeMock(){
  try{
   const raw=JSON.parse(localStorage.getItem(saveKey)||"null");if(!raw)return;
   const items=raw.ids.map(([c,s,n])=>chapters[c].find(r=>r.s===s&&r.n===n));
   if(!items.length||items.some(r=>!r)||!Array.isArray(raw.answers)||raw.answers.length!==items.length)throw Error();
   level=raw.level;session={id:raw.id||makeId(),topics:raw.topics||[...new Set(items.map(r=>r.c))],mode:"mock",items,answers:raw.answers,i:Math.min(items.length-1,Math.max(0,raw.i)),deadline:raw.deadline,finished:false};location.hash="mock/session";expire();
  }catch{try{localStorage.removeItem(saveKey)}catch{}}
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
  const topic=r.c>=35?1.45:[3,4,8,9,23,24,29,30].includes(r.c)?1.25:1;
  const size=Math.min(1.35,1+r.d.text.length/1500);
  return Math.round((level==="medium"?115:65)*topic*size);
 }
 function difficulty(r){
  const text=r.d.text.toLowerCase(),symbols=(text.match(/\d+(?:\.\d+)?|[%√²³]/g)||[]).length;
  return Math.min(500,text.length)/40+symbols*.45+(r.d.context?5:0)+(/successiv|at least|at most|statements|combined|respectively|difference between|mixture|replaced/.test(text)?4:0)+Math.min(450,r.d.solution.length)/90;
 }
 const tiers=chapters.map(group=>{
  const sorted=group.filter(r=>!r.practice&&!r.d.sourceConflict&&!r.d.hold).sort((a,b)=>difficulty(a)-difficulty(b)||a.n-b.n);
  return Object.fromEntries(["easy","medium","hard"].map((name,i)=>[name,sorted.slice(Math.floor(sorted.length*i/3),i===2?sorted.length:Math.floor(sorted.length*(i+1)/3))]));
 });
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
