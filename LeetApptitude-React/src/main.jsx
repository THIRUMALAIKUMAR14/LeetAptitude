import React,{useState,useEffect} from 'react';
import {createRoot} from 'react-dom/client';
import {Eye,EyeOff,Fingerprint} from 'lucide-react';
import {animatePortal} from './portal';
import {getCookie,isWebAuthnSupported,loginPasskeyFlow} from './webauthn';
import {
 auth,
 googleProvider,
 createUserWithEmailAndPassword,
 sendEmailVerification,
 sendPasswordResetEmail,
 signInWithEmailAndPassword,
 signInWithPopup,
 signOut,
 updateProfile,
} from './firebase';
import './style.css';
import './crystal.css';
import './ultimate.css';
import './prism.css';
import { FloatingMathLayer, apiJson, applyTheme } from './components/SharedUI';

const ADMIN_EMAIL='thirumalaikumarc.9489@gmail.com';
const AdminMfaEnroll=React.lazy(()=>import('./adminMfa').then(m=>({default:m.AdminMfaEnroll})));
const AdminMfaVerify=React.lazy(()=>import('./adminMfa').then(m=>({default:m.AdminMfaVerify})));

class ErrorBoundary extends React.Component{
 constructor(props){
  super(props);
  this.state={hasError:false,message:''};
 }
 static getDerivedStateFromError(error){
  return {hasError:true,message:error?.message||'Unexpected application error.'};
 }
 componentDidCatch(error){
  console.error('LeetApptitude UI error:',error);
 }
 render(){
  if(this.state.hasError){
   return (
    <main className="auth-shell">
     <div className="sheet auth-card">
      <h2>Something went wrong</h2>
      <p className="sub">{this.state.message}</p>
      <button type="button" className="btn primary auth-submit" onClick={()=>location.replace('/')}>
       Reload LeetApptitude
      </button>
     </div>
    </main>
   );
  }
  return this.props.children;
 }
}

async function api(path,body){
 const headers=body?{'Content-Type':'application/json'}:{};
 if(body){
  const csrf=getCookie('leet_csrf');
  if(csrf)headers['X-CSRF-Token']=csrf;
 }
 const response=await fetch('/api/'+path,body?{method:'POST',headers,body:JSON.stringify(body)}:{});
 const text=await response.text();
 let data=null;
 try{data=text?JSON.parse(text):{}}catch{data=null}
 if(!response.ok){
  const msg=typeof data?.detail==='string'?data.detail:(text&&text.length<200?text:`Request failed (HTTP ${response.status}).`);
  throw Error(msg);
 }
 return data??{};
}

function friendlyFirebaseError(err){
 const code=err?.code||'';
 if(code==='auth/email-already-in-use')return 'An account with this email already exists.';
 if(code==='auth/invalid-email')return 'Enter a valid email address.';
 if(code==='auth/weak-password')return 'Password must be at least 8 characters.';
 if(code==='auth/wrong-password'||code==='auth/invalid-credential'||code==='auth/user-not-found')return 'Email or password is incorrect.';
 if(code==='auth/too-many-requests')return 'Too many attempts. Please wait a moment and try again.';
 if(code==='auth/popup-closed-by-user')return 'Google sign-in was cancelled.';
 if(code==='auth/popup-blocked')return 'Pop-up was blocked by your browser. Please allow pop-ups and try again.';
 return err?.message||'Authentication failed. Please try again.';
}

function GoogleIcon(){
 return (
  <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
   <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/>
   <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/>
   <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/>
   <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/>
  </svg>
 );
}

function PasswordField({label,name,autoComplete,minLength,value,onChange,show,onToggle}){
 return (
  <label>
   {label}
   <div className="pw-wrap">
    <input
     className="field"
     type={show?'text':'password'}
     name={name}
     minLength={minLength}
     maxLength={256}
     autoComplete={autoComplete}
     value={value}
     onChange={onChange}
     required
    />
    <button
     type="button"
     className="pw-eye"
     aria-label={show?`Hide ${label.toLowerCase()}`:`Show ${label.toLowerCase()}`}
     aria-pressed={show}
     onClick={onToggle}
    >
     {show?<EyeOff size={18} strokeWidth={1.75}/>:<Eye size={18} strokeWidth={1.75}/>}
    </button>
   </div>
  </label>
 );
}

function Auth({onLogin}){
 const [signup,setSignup]=useState(false);
 const [message,notify]=useState('');
 const [isGood,setIsGood]=useState(false);
 const [busy,setBusy]=useState(false);
 const [linkState,setLinkState]=useState(null);
 const [verifyPending,setVerifyPending]=useState(null);
 const [cooldown,setCooldown]=useState(0);
 const [showPw,setShowPw]=useState(false);
 const [showConfirm,setShowConfirm]=useState(false);
 const [mfaChallenge,setMfaChallenge]=useState(null);
 const [mfaEnroll,setMfaEnroll]=useState(()=>location.hash==='#admin-enroll'?{email:ADMIN_EMAIL,password:''}:null);
 const [form,setForm]=useState({name:'',email:'',password:'',confirm_password:''});
 const [linkPassword,setLinkPassword]=useState('');

 useEffect(()=>{
  if(cooldown<=0)return;
  const t=setTimeout(()=>setCooldown(c=>Math.max(0,c-1)),1000);
  return ()=>clearTimeout(t);
 },[cooldown]);

 function setStatus(msg,good=false){
  notify(msg);
  setIsGood(good);
 }

 function updateField(key){
  return e=>setForm(prev=>({...prev,[key]:e.target.value}));
 }

 async function exchangeToken(user,fallbackName=''){
  const idToken=await user.getIdToken(true);
  const res=await api('auth/firebase',{id_token:idToken,name:fallbackName||user.displayName||''});
  if(res.link_required){
   setLinkState(res);
   setLinkPassword('');
  }else{
   onLogin(res);
  }
 }

 async function handleGoogleSignIn(){
  setBusy(true);setStatus('');
  try{
   const result=await signInWithPopup(auth,googleProvider);
   await exchangeToken(result.user);
  }catch(error){
   setStatus(friendlyFirebaseError(error));
  }finally{
   setBusy(false);
  }
 }

 async function handleForgotPassword(){
  const email=form.email.trim().toLowerCase();
  if(!email){
   setStatus('Enter your email address above first.');
   return;
  }
  if(email===ADMIN_EMAIL){
   setStatus('Administrator passwords are managed via setup_admin.py or Security Center.');
   return;
  }
  setBusy(true);setStatus('');
  try{
   await sendPasswordResetEmail(auth,email);
   setStatus('Password reset email sent. Check your inbox.',true);
  }catch(error){
   setStatus(friendlyFirebaseError(error));
  }finally{
   setBusy(false);
  }
 }

 async function handleResendVerification(){
  if(cooldown>0||busy||!auth.currentUser)return;
  setBusy(true);setStatus('');
  try{
   await sendEmailVerification(auth.currentUser);
   setCooldown(30);
   setStatus('Verification email resent. Check your inbox.',true);
  }catch(error){
   setStatus(friendlyFirebaseError(error));
  }finally{
   setBusy(false);
  }
 }

 async function handleCheckVerified(){
  if(busy||!auth.currentUser)return;
  setBusy(true);setStatus('');
  try{
   await auth.currentUser.reload();
   if(!auth.currentUser.emailVerified){
    setStatus('Email is not verified yet. Open the verification link in your inbox, then click Continue.');
    return;
   }
   await exchangeToken(auth.currentUser,verifyPending?.name||'');
  }catch(error){
   setStatus(friendlyFirebaseError(error));
  }finally{
   setBusy(false);
  }
 }

 async function submit(e){
  e.preventDefault();setBusy(true);setStatus('');
  const email=form.email.trim().toLowerCase();
  try{
   if(linkState){
    onLogin(await api('auth/firebase/link',{link_token:linkState.link_token,password:linkPassword}));
    return;
   }
   if(!signup){
    if(email===ADMIN_EMAIL){
     const res=await api('login',{email,password:form.password});
     if(res.mfa_enrollment_required){
      setMfaEnroll({email,password:form.password});
      return;
     }
     if(res.mfa_required){
      setMfaChallenge(res);
      return;
     }
     onLogin(res);
     return;
    }
    try{
     const cred=await signInWithEmailAndPassword(auth,email,form.password);
     if(!cred.user.emailVerified){
      setVerifyPending({email,name:cred.user.displayName||''});
      setStatus('Please verify your email address before logging in.');
      return;
     }
     await exchangeToken(cred.user);
    }catch(fbErr){
     const code=fbErr?.code||'';
     if(code==='auth/user-not-found'||code==='auth/invalid-credential'){
      try{
       onLogin(await api('login',{email,password:form.password}));
       return;
      }catch{
       throw fbErr;
      }
     }
     throw fbErr;
    }
   }else{
    const name=form.name.trim().replace(/\s+/g,' ');
    if(!name)throw Error('Enter your full name.');
    if(email===ADMIN_EMAIL)throw Error('This account is reserved for the administrator.');
    if(form.password.length<8)throw Error('Password must be at least 8 characters.');
    if(form.password!==form.confirm_password)throw Error('Passwords do not match.');

    const cred=await createUserWithEmailAndPassword(auth,email,form.password);
    await updateProfile(cred.user,{displayName:name});
    await sendEmailVerification(cred.user);
    setVerifyPending({email,name});
    setCooldown(30);
    setStatus('Verification link sent to your email.',true);
   }
  }catch(error){
   setStatus(friendlyFirebaseError(error));
  }finally{
   setBusy(false);
  }
 }

 function switchMode(nextSignup){
  setSignup(nextSignup);
  setLinkState(null);
  setVerifyPending(null);
  setShowPw(false);
  setShowConfirm(false);
  setStatus('');
 }

 if(mfaEnroll){
  return (
   <main className="auth-shell">
    <section className="auth-editorial">
     <div className="object" data-kind="4" aria-hidden="true"><img src="/art4.webp" alt=""/></div>
     <h1>Administrator <br/>Security Setup.</h1>
     <p>Bind Google Authenticator to protect your administrator account with mandatory two-factor authentication.</p>
    </section>
    <React.Suspense fallback={<div className="sheet auth-card">Loading security setup…</div>}>
     <AdminMfaEnroll
      email={mfaEnroll.email}
      initialPassword={mfaEnroll.password}
      onSuccess={onLogin}
      onBack={()=>{setMfaEnroll(null);if(location.hash==='#admin-enroll')history.replaceState(null,'','/');}}
     />
    </React.Suspense>
   </main>
  );
 }

 if(mfaChallenge){
  return (
   <main className="auth-shell">
    <section className="auth-editorial">
     <div className="object" data-kind="4" aria-hidden="true"><img src="/art4.webp" alt=""/></div>
     <h1>Verify your <br/>identity.</h1>
     <p>Two-factor authentication protects the LeetApptitude administrator dashboard.</p>
    </section>
    <React.Suspense fallback={<div className="sheet auth-card">Loading verification…</div>}>
     <AdminMfaVerify
      challenge={mfaChallenge}
      onSuccess={onLogin}
      onBack={()=>{setMfaChallenge(null);setForm(p=>({...p,password:''}));}}
     />
    </React.Suspense>
   </main>
  );
 }

 return (
  <main className="auth-shell">
   <section className="auth-editorial">
    <div className="object" data-kind="4" aria-hidden="true"><img src="/art4.webp" alt=""/></div>
    <h1>Find your rhythm <br/>with numbers.</h1>
    <p>Explore 39 aptitude topics with worked answers, timed tests and a weekly challenge.</p>
   </section>

   <form className="sheet auth-card" onSubmit={submit}>
    {linkState?(
     <>
      <h2>Link your account</h2>
      <p className="sub">An account already exists for <strong>{linkState.email}</strong>. Enter your existing password to link it and keep all your progress.</p>
      <PasswordField
       label="Password"
       name="link_password"
       autoComplete="current-password"
       minLength={1}
       value={linkPassword}
       onChange={e=>setLinkPassword(e.target.value)}
       show={showPw}
       onToggle={()=>setShowPw(s=>!s)}
      />
      <p role="status" className={isGood?'good':'warn'}>{message}</p>
      <button className="btn primary auth-submit" disabled={busy}>Link Account</button>
      <button className="btn auth-submit" style={{marginTop:8}} type="button" disabled={busy} onClick={()=>{setLinkState(null);setLinkPassword('');setStatus('')}}>Cancel</button>
     </>
    ):verifyPending?(
     <>
      <h2>Verify your email</h2>
      <p className="sub">We sent a verification link to <strong>{verifyPending.email}</strong>. Click the link in your inbox, then continue.</p>
      <p role="status" className={isGood?'good':'warn'}>{message}</p>
      <button className="btn primary auth-submit" type="button" disabled={busy} onClick={handleCheckVerified}>
       {busy?'Checking…':'I have verified my email — Continue'}
      </button>
      <div className="row space">
       <button className="btn" type="button" disabled={busy||cooldown>0} onClick={handleResendVerification}>
        {cooldown>0?`Resend (${cooldown}s)`:'Resend verification email'}
       </button>
       <button className="btn" type="button" disabled={busy} onClick={()=>{signOut(auth).catch(()=>{});switchMode(false)}}>
        Back to login
       </button>
      </div>
     </>
    ):(
     <>
      <h2>{signup?'Create your account':'Welcome back!'}</h2>

      <div className="google-wrap">
       <button type="button" className="btn google-btn" disabled={busy} onClick={handleGoogleSignIn}>
        <GoogleIcon/>
        <span>Continue with Google</span>
       </button>
      </div>

      <div className="auth-divider" aria-hidden="true"><span>OR</span></div>

      {signup&&(
       <label>
        Full Name
        <input className="field" type="text" name="name" maxLength={100} autoComplete="name" value={form.name} onChange={updateField('name')} required/>
       </label>
      )}
      <label>
       Email Address
       <input className="field" type="email" name="email" autoComplete="email" value={form.email} onChange={updateField('email')} required/>
      </label>
      <PasswordField
       label="Password"
       name="password"
       autoComplete={signup?'new-password':'current-password'}
       minLength={signup?8:1}
       value={form.password}
       onChange={updateField('password')}
       show={showPw}
       onToggle={()=>setShowPw(s=>!s)}
      />
      {signup&&(
       <PasswordField
        label="Confirm Password"
        name="confirm_password"
        autoComplete="new-password"
        minLength={8}
        value={form.confirm_password}
        onChange={updateField('confirm_password')}
        show={showConfirm}
        onToggle={()=>setShowConfirm(s=>!s)}
       />
      )}

      {!signup&&(
       <div className="auth-forgot">
        <button type="button" className="crumb" disabled={busy} onClick={handleForgotPassword}>
         Forgot Password?
        </button>
       </div>
      )}

      <p role="status" className={isGood?'good':'warn'}>{message}</p>
      <button className="btn primary auth-submit" disabled={busy}>
       {busy?'Please wait…':signup?'Create Account':'Login'}
      </button>

      {!signup&&form.email.trim().toLowerCase()===ADMIN_EMAIL&&isWebAuthnSupported()&&(
       <button
        type="button"
        className="btn auth-submit"
        style={{marginTop:10}}
        disabled={busy}
        onClick={async()=>{
         setBusy(true);setStatus('');
         try{onLogin(await loginPasskeyFlow(ADMIN_EMAIL))}
         catch(err){setStatus(err?.message||'Passkey sign-in failed.')}
         finally{setBusy(false)}
        }}
       >
        <Fingerprint size={17} strokeWidth={1.75}/>
        <span>Sign in with Passkey</span>
       </button>
      )}

      <p className="auth-switch">
       {signup?'Already have an account? ':'Don\'t have an account? '}
       <button className="crumb" disabled={busy} type="button" onClick={()=>switchMode(!signup)}>
        {signup?'Login':'Create Account'}
       </button>
      </p>
     </>
    )}
   </form>
  </main>
 );
}

const Campus=React.lazy(()=>import('./campus'));
function App(){
 const [user,setUser]=useState(undefined);
 useEffect(()=>{
  animatePortal();
  api('me').then(u=>{
   setUser(u);
   apiJson('preferences').then(p=>applyTheme(p.theme,p.reduced_motion)).catch(()=>{});
  }).catch(()=>setUser(null));
 },[]);
 return (
  <>
   <div id="portal" aria-hidden="true"/>
   <FloatingMathLayer/>
   {user===undefined?(
    <main className="auth-shell">
     <div className="sheet auth-card" style={{margin:'auto'}}>
      <p className="sub" style={{textAlign:'center',margin:0}}>Loading LeetApptitude…</p>
     </div>
    </main>
   ):user?(
    <React.Suspense fallback={<main><div className="sheet">Loading topics…</div></main>}>
     <Campus user={user} logout={async()=>{await signOut(auth).catch(()=>{});await api('logout',{});location.replace('/')}}/>
    </React.Suspense>
   ):(
    <>
     <header className="site-header">
      <div className="top-nav">
       <div className="brand-link">
        <span className="logo-mark" aria-hidden="true">∑</span>
        <span className="brand-name">LeetApptitude</span>
       </div>
      </div>
     </header>
     <Auth onLogin={setUser}/>
    </>
   )}
  </>
 );
}
createRoot(document.getElementById('root')).render(
 <ErrorBoundary>
  <App/>
 </ErrorBoundary>
);
