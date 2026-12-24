export function animatePortal(){
 const motion=matchMedia('(prefers-reduced-motion: reduce)');
 const root=document.documentElement;
 let active,studio,draw;
 function clear(){
  if(!active)return;
  active.style.removeProperty('--rx');
  active.style.removeProperty('--ry');
  active.querySelector('.object canvas')?.remove();
  active=null;
 }
 async function rotate(card,x,y){
  const art=card.querySelector('.object');
  if(!art)return;
  try{
   studio??=import('./sculpture').then(module=>module.createStudio());
   draw??=await studio;
   if(active!==card)return;
   let canvas=art.querySelector('canvas');
   if(!canvas){
    canvas=document.createElement('canvas');
    canvas.width=canvas.height=420;
    art.append(canvas);
   }
   const ctx=canvas.getContext('2d');
   ctx.clearRect(0,0,420,420);
   ctx.drawImage(draw(Number(art.dataset.kind),420,x*.42,y*.26),0,0);
  }catch{art.querySelector('canvas')?.remove()}
 }
 let frame;
 document.addEventListener('pointermove',e=>{
  if(motion.matches||root.classList.contains('reduced-motion')||e.pointerType==='touch')return clear();
  cancelAnimationFrame(frame);
  frame=requestAnimationFrame(()=>{
   root.style.setProperty('--pan',(e.clientX/innerWidth-.5)*32+'px');
   const card=e.target.closest('.home-tile,.iridescent-card,.topic,.profile-stat-box,.auth-editorial,.u-stat-card');
   if(card!==active)clear();
   if(!card)return;
   active=card;
   const rect=card.getBoundingClientRect();
   const x=(e.clientX-rect.left)/rect.width-.5;
   const y=(e.clientY-rect.top)/rect.height-.5;
   card.style.setProperty('--shine',((x+.5)*100)+'%');
   card.style.setProperty('--rx',-y*8+'deg');
   card.style.setProperty('--ry',x*10+'deg');
   rotate(card,x,y);
  });
 });
 document.addEventListener('pointerleave',clear);
}
