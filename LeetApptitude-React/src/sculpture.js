import * as T from 'three';
import {RoundedBoxGeometry} from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';

function studio(){
 const sky=document.createElement('canvas');
 sky.width=1024;sky.height=512;
 const ctx=sky.getContext('2d');
 const fill=ctx.createLinearGradient(0,0,0,512);
 ['#bbeeff','#ffffff','#fdf4ff','#59617d','#c1e6ff','#fff0db','#7e90ba'].forEach((c,i)=>fill.addColorStop(i/6,c));
 ctx.fillStyle=fill;ctx.fillRect(0,0,1024,512);
 for(const x of [15,220,640,900]){
  ctx.fillStyle='white';ctx.fillRect(x,45,105,220);ctx.fillRect(x+120,45,10,195);
 }
 const map=new T.CanvasTexture(sky);
 map.mapping=T.EquirectangularReflectionMapping;
 map.colorSpace=T.SRGBColorSpace;
 return map;
}
const palette=['#51cbba','#9682ec','#ff9674','#68abf5'];
function model(kind){
 const group=new T.Group();
 const ink='#202b4c',pearl='#fffaff',gold='#ffbd55';
 const color=palette[kind];
 function put(geometry,tint,x=0,y=0,z=0){
  const material=new T.MeshPhysicalMaterial({color:tint,metalness:.34,roughness:.21,clearcoat:1,iridescence:.32});
  const mesh=new T.Mesh(geometry,material);
  mesh.position.set(x,y,z);group.add(mesh);return mesh;
 }
 const box=(x,y,z,w,h,d,c)=>put(new RoundedBoxGeometry(w,h,d,4,.09),c,x,y,z);
 const ball=(x,y,z,r,c)=>put(new T.SphereGeometry(r,36,24),c,x,y,z);
 const ring=(r,t,c,x,y,z)=>put(new T.TorusGeometry(r,t,24,90),c,x,y,z);
 if(kind===0){
  for(let i=0;i<3;i++){
   const y=i*.52-.55;
   const cover=[ink,color,'#89ede2'][i];
   const book=new T.Group();
   group.add(book);
   book.add(box(0,0,0,2.08,.32,1.64,pearl),box(-1.04,0,0,.18,.48,1.78,cover));
   for(const side of [-1,1])book.add(box(0,.19*side,0,2.27,.105,1.81,cover));
   book.position.y=y;book.rotation.y=[.16,-.22,.04][i]
  }
  box(.46,.47,.88,.26,.055,.56,gold);
  group.rotation.set(.44,-.57,-.1);
 }else if(kind===1){
  put(new T.CylinderGeometry(1.22,1.22,.35,90),color).rotation.x=Math.PI/2;
  ring(1.11,.11,color,0,0,.19);ring(.84,.025,ink,0,0,.19);
  put(new T.CircleGeometry(1.06,90),pearl,0,0,.18);
  for(let i=0;i<12;i++){
   const a=i*Math.PI/6;
   box(.93*Math.sin(a),.93*Math.cos(a),.21,.045,.11,.04,ink).rotation.z=-a
  }
  for(const sign of [-1,1]){
   const needle=put(new T.ConeGeometry(.22,.83,4),sign>0?color:ink,sign*.23,sign*.34,.31);
   needle.rotation.z=-.6+(sign<0?Math.PI:0)
  }
  ball(0,0,.42,.14,gold);ring(.2,.07,color,0,1.35,0);group.rotation.set(-.44,.55,-.12)
 }else if(kind===2){
  put(new T.CylinderGeometry(1.07,1.07,.42,90),color,0,-.12,0).rotation.x=Math.PI/2;
  ring(1,.12,color,0,-.12,.21);put(new T.CircleGeometry(.96,90),pearl,0,-.12,.22);
  for(let i=0;i<12;i++){
   const a=i*Math.PI/6;
   box(.79*Math.sin(a),.79*Math.cos(a)-.12,.24,.05,.15,.04,ink).rotation.z=-a
  }
  box(0,.2,.29,.085,.68,.09,ink);box(.21,-.23,.29,.55,.09,.07,ink).rotation.z=-.5;
  ball(0,-.12,.34,.115,color);box(0,1,0,.16,.23,.16,ink);box(0,1.19,0,.55,.24,.36,color);
  group.rotation.set(-.18,-.57,.24)
 }else if(kind===3){
  for(const side of [-1,1])ring(.4,.106,gold,side*.8,.51,0);
  put(new T.LatheGeometry([[0,-.48],[.32,-.39],[.57,-.14],[.79,.34],[.86,.99],[.77,.99],[.68,.39],[.4,0],[0,-.15]].map(p=>new T.Vector2(...p)),72),gold);
  ring(.815,.067,gold,0,.99,0).rotation.x=Math.PI/2;
  box(0,-.63,0,.25,.55,.25,gold);box(0,-.98,0,1,.22,.76,color);box(0,-1.16,0,1.2,.22,.95,ink);
  group.rotation.set(.24,.35,-.14)
 }else{
  const knot=put(new T.TorusKnotGeometry(.79,.252,230,36,2,3),'#a6c9ff');
  knot.material.iridescence=1;knot.material.metalness=.68;
  knot.rotation.set(.43,-.4,.32);
  ball(-1,.88,0,.18,'#ffb28f');ball(1,-.93,.2,.16,'#6bd7d9');
  ball(1.27,.65,0,.09,'#a285ef')
 }
 return group
}
export function createStudio(){
 const renderer=new T.WebGLRenderer({alpha:true,antialias:true});
 const scene=new T.Scene(),camera=new T.OrthographicCamera(-1.75,1.75,1.75,-1.75,.1,30);
 camera.position.z=7;
 scene.environment=studio();
 const light=new T.DirectionalLight(0xffffff,2.15);light.position.set(-4,7,4);scene.add(light);
 const models=[0,1,2,3,4].map(model);
 const pivot=new T.Group();scene.add(pivot);
 return (kind,size,x=0,y=0)=>{
  if(renderer.domElement.width!==size)renderer.setSize(size,size);
  pivot.clear();pivot.add(models[kind]);pivot.rotation.set(y,x,0);
  renderer.render(scene,camera);
  return renderer.domElement;
 }
}
