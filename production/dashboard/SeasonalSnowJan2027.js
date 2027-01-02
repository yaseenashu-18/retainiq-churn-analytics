// SeasonalSnowJan2027 - isolated temporary module, delete file + marker lines to remove
(function(){
  const FORCE_PREVIEW=false;
  const START=new Date("2027-01-01T00:00:00+05:30").getTime();
  const END=new Date("2027-02-01T00:00:00+05:30").getTime();
  function active(){const n=Date.now();return FORCE_PREVIEW||(n>=START&&n<END);}
  if(!active())return;
  if(window.matchMedia&&matchMedia("(prefers-reduced-motion: reduce)").matches)return;
  const canvas=document.createElement("canvas");
  canvas.setAttribute("aria-hidden","true");
  canvas.style.cssText="position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:9999;user-select:none";
  document.body.appendChild(canvas);
  const st=document.createElement("style");st.textContent=`
  /* frozen border */
  .topbar{position:relative;box-shadow:inset 0 -1px 0 rgba(210,235,255,.4)!important;overflow:hidden}
  .topbar::after,.sidebar::before,.modal::before,.confirm-card::before,.dialog::before,[class*=modal]::before,[class*=confirm]::before{content:"";position:absolute;inset:0;pointer-events:none;opacity:.75;background:
   repeating-linear-gradient(24deg,transparent 0 34px,rgba(220,240,255,.16) 34px 35px,transparent 35px 72px),
   repeating-linear-gradient(-38deg,transparent 0 28px,rgba(220,240,255,.13) 28px 29px,transparent 29px 64px),
   repeating-linear-gradient(71deg,transparent 0 46px,rgba(220,240,255,.10) 46px 47px,transparent 47px 96px),
   radial-gradient(circle at 100% 0,rgba(225,245,255,.34),transparent 42%),
   radial-gradient(circle at 0 100%,rgba(225,245,255,.26),transparent 40%);
   -webkit-mask-image:linear-gradient(to bottom,black,transparent 78%);mask-image:linear-gradient(to bottom,black,transparent 78%)}
  .sidebar,.modal,.confirm-card,.dialog,[class*=modal],[class*=confirm]{position:relative;overflow:hidden;box-shadow:inset -1px 0 0 rgba(210,235,255,.4)!important}
  .sidebar::before{-webkit-mask-image:radial-gradient(circle at 100% 0,black,transparent 55%),radial-gradient(circle at 0 100%,black,transparent 50%);mask-image:radial-gradient(circle at 100% 0,black,transparent 55%),radial-gradient(circle at 0 100%,black,transparent 50%)}
    /* white outline confirm */
  .modal,.confirm-card,.dialog,[class*=modal],[class*=confirm]{border:1.5px solid rgba(255,255,255,.85)!important;box-shadow:0 0 0 1px rgba(255,255,255,.25),0 18px 50px -20px rgba(210,235,255,.5)!important}
    /* confirm frost visible */
  .confirm-card{position:relative;overflow:hidden}
  .confirm-card::before{opacity:.9!important;-webkit-mask-image:radial-gradient(circle at 100% 0,black,transparent 60%),radial-gradient(circle at 0 100%,black,transparent 55%)!important;mask-image:radial-gradient(circle at 100% 0,black,transparent 60%),radial-gradient(circle at 0 100%,black,transparent 55%)!important}
  `;document.head.appendChild(st);
  const ctx=canvas.getContext("2d");
  let W=innerWidth,H=innerHeight,flakes=[],raf=0,last=performance.now(),t=0;
  function count(){const a=W*H;return Math.max(25,Math.min(140,Math.round(a/16000)));}
  function make(seed){
    const r=Math.random();let layer=r<0.55?0:r<0.9?1:2;
    return{x:Math.random()*W,y:seed?Math.random()*H:-10-Math.random()*30,
      rad:layer===0?0.7+Math.random()*0.7:layer===1?1.5+Math.random()*1.5:3.2+Math.random()*2.3,
      speed:layer===0?14+Math.random()*14:layer===1?26+Math.random()*24:42+Math.random()*30,
      alpha:layer===0?0.35+Math.random()*0.3:layer===1?0.55+Math.random()*0.35:0.4+Math.random()*0.35,
      phase:Math.random()*6.28,amp:6+Math.random()*18,freq:0.4+Math.random()*0.9,
      crystal:Math.random()<0.25,rot:Math.random()*6.28,rotSpeed:(Math.random()-0.5)*0.8,layer};
  }
  function resize(){
    W=innerWidth;H=innerHeight;
    const dpr=Math.min(devicePixelRatio||1,2);
    canvas.width=W*dpr;canvas.height=H*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);
    const target=count();
    while(flakes.length<target)flakes.push(make(true));
    if(flakes.length>target)flakes.length=target;
  }
  function drawCrystal(f,dark){
    ctx.save();ctx.translate(f.x,f.y);ctx.rotate(f.rot);
    ctx.strokeStyle=dark?`rgba(255,255,255,${f.alpha})`:`rgba(148,178,214,${f.alpha})`;
    ctx.lineWidth=0.8;ctx.shadowBlur=4;ctx.shadowColor='rgba(190,225,255,0.65)';
    for(let i=0;i<6;i++){ctx.rotate(Math.PI/3);ctx.beginPath();ctx.moveTo(0,0);ctx.lineTo(0,-f.rad*2.2);ctx.moveTo(0,-f.rad*1.2);ctx.lineTo(-f.rad*0.6,-f.rad*1.8);ctx.moveTo(0,-f.rad*1.2);ctx.lineTo(f.rad*0.6,-f.rad*1.8);ctx.stroke();}
    ctx.restore();
  }
  function frame(now){
    if(!active()){cleanup();return;}
    const dt=Math.min((now-last)/1000,0.05);last=now;t+=dt;
    const wind=Math.sin(t*0.25)*10+Math.sin(t*0.07)*14;
    const dark=document.documentElement.getAttribute("data-theme")==="dark";
    ctx.clearRect(0,0,W,H);
    for(const f of flakes){
      f.y+=f.speed*dt;
      f.x+=(wind*(0.4+f.layer*0.3)+Math.sin(t*f.freq+f.phase)*f.amp)*dt;
      f.rot+=f.rotSpeed*dt;
      if(f.y>H+12||f.x<-20||f.x>W+20)Object.assign(f,make(false));
      if(f.crystal)drawCrystal(f,dark);
      else{
        if(!dark){ctx.beginPath();ctx.arc(f.x,f.y,f.rad*1.8,0,6.29);ctx.fillStyle=`rgba(148,178,214,${f.alpha*0.35})`;ctx.fill();}
        ctx.beginPath();ctx.arc(f.x,f.y,f.rad,0,6.29);
        ctx.fillStyle=`rgba(255,255,255,${f.alpha})`;ctx.fill();
      }
    }
    raf=requestAnimationFrame(frame);
  }
  function cleanup(){
    cancelAnimationFrame(raf);removeEventListener("resize",resize);
    document.removeEventListener("visibilitychange",vis);
    ctx.clearRect(0,0,W,H);canvas.remove();flakes=[];
  }
  function vis(){
    if(document.hidden)cancelAnimationFrame(raf);
    else if(active()){last=performance.now();raf=requestAnimationFrame(frame);}
    else cleanup();
  }
  addEventListener("resize",resize);
  document.addEventListener("visibilitychange",vis);
  resize();raf=requestAnimationFrame(frame);
  setInterval(()=>{if(!active())cleanup();},60000);
})();
