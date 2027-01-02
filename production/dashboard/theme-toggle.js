(function(){
  try{var t=localStorage.getItem("retainai_theme")||(document.cookie.match(/retainai_theme=(dark|light)/)||[])[1];
  if(t==="dark")document.documentElement.setAttribute("data-theme","dark");}catch(e){}
  function add(){
    var hb=document.getElementById("themeToggleBtn");
    if(document.getElementById("globalThemeBtn"))return;
    if(hb){var auth=document.querySelector(".login-screen");if(!auth||auth.offsetParent===null)return;}
    var b=document.createElement("button");b.id="globalThemeBtn";b.type="button";
    b.setAttribute("aria-label","Toggle theme");
    b.style.cssText="position:fixed;top:14px;right:14px;z-index:10000;background:transparent;border:0;cursor:pointer;color:inherit;padding:8px";
    function icon(){var d=document.documentElement.getAttribute("data-theme")==="dark";
      b.innerHTML='<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">'+(d?'<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>':'<path d="M21 12.8A9 9 0 1111.2 3 7 7 0 0021 12.8z"/>')+'</svg>';}
    icon();
    b.onclick=function(){var d=document.documentElement.getAttribute("data-theme")==="dark";
      if(d)document.documentElement.removeAttribute("data-theme");else document.documentElement.setAttribute("data-theme","dark");
      try{localStorage.setItem("retainai_theme",d?"light":"dark");document.cookie="retainai_theme="+(d?"light":"dark")+";path=/;max-age=31536000;SameSite=Lax";}catch(e){}
      icon();};
    document.body.appendChild(b);
    // dark palette for landing/auth pages
    var st=document.createElement("style");
    st.textContent="html[data-theme=dark] body{background:#000!important;color:#fff!important}html[data-theme=dark] section,html[data-theme=dark] header,html[data-theme=dark] footer,html[data-theme=dark] .card{background:#0A0A0A!important;color:#fff!important}html[data-theme=dark] p{color:#A3A3A3!important}html[data-theme=dark] a{color:#fff!important}";
    document.head.appendChild(st);
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",add);else add();
})();
