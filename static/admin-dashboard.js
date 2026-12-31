(function(){
  const root=document.documentElement;
  const lang=root.lang==='he'?'he':'en';
  const shell=document.getElementById('admin-shell');
  const sidebar=document.getElementById('admin-sidebar');
  const menuToggle=document.getElementById('admin-menu-toggle');

  // 1. Dark Mode (persisted for admin convenience)
  const THEME_KEY='yeshiva-admin-theme';
  const themeBtn=document.getElementById('theme-toggle-btn');
  function applyTheme(mode){
    if(mode==='dark'){
      root.setAttribute('data-theme','dark');
    }else{
      root.removeAttribute('data-theme');
    }
    if(themeBtn){
      const lightLabel=themeBtn.dataset.lightLabel||'Light mode';
      const darkLabel=themeBtn.dataset.darkLabel||'Dark mode';
      themeBtn.textContent=mode==='dark'?lightLabel:darkLabel;
      themeBtn.setAttribute('aria-pressed',mode==='dark'?'true':'false');
    }
  }
  try{
    const saved=window.localStorage.getItem(THEME_KEY);
    if(saved==='dark'||saved==='light')applyTheme(saved);
  }catch(_err){}
  if(themeBtn){
    themeBtn.addEventListener('click',()=>{
      const next=root.getAttribute('data-theme')==='dark'?'light':'dark';
      applyTheme(next);
      try{window.localStorage.setItem(THEME_KEY,next);}catch(_err){}
    });
  }

  // 2. Sidebar Tab View Navigation
  let activateViewFn=null;
  if(shell){
    const panels=Array.from(shell.querySelectorAll('[data-view-panel]'));
    const links=Array.from(shell.querySelectorAll('[data-view-link]'));
    const hashToView={
      '#overview':'summary',
      '#insights':'summary',
      '#kitchen-exceptions':'summary',
      '#dish-ratings':'summary',
      '#recent-feedback':'summary',
      '#survey-history':'summary',
      '#survey-control':'survey',
      '#participation-tracker':'survey',
      '#menu-templates':'survey',
      '#today-pins':'survey',
      '#suggestions':'catalog',
      '#dish-catalog':'catalog',
      '#qr-share':'share',
      '#user-management':'settings',
      '#security':'settings'
    };

    function availableView(requested){
      if(requested&&panels.some(p=>p.dataset.viewPanel===requested))return requested;
      return panels[0]?panels[0].dataset.viewPanel:null;
    }

    function activateView(viewName,targetHash){
      const resolved=availableView(viewName);
      if(!resolved)return;
      panels.forEach(p=>p.classList.toggle('is-active',p.dataset.viewPanel===resolved));
      links.forEach(link=>{
        const isMatch=link.dataset.viewLink===resolved&&(link.getAttribute('href')!=='#recent-feedback'||targetHash==='#recent-feedback');
        link.classList.toggle('is-current',isMatch);
      });
      const navLinks=Array.from(shell.querySelectorAll('.admin-shortcuts [data-view-link]'));
      if(!navLinks.some(l=>l.classList.contains('is-current'))){
        const primary=navLinks.find(l=>l.dataset.viewLink===resolved);
        if(primary)primary.classList.add('is-current');
      }
      if(sidebar&&menuToggle){
        sidebar.classList.remove('is-drawer-open');
        menuToggle.setAttribute('aria-expanded','false');
      }
      if(targetHash){
        const targetEl=document.querySelector(targetHash);
        if(targetEl)targetEl.scrollIntoView({behavior:'smooth',block:'start'});
      }
    }
    activateViewFn=activateView;

    shell.classList.add('is-tabbed');
    const initialHash=window.location.hash;
    activateView(hashToView[initialHash]||null,initialHash);

    links.forEach(link=>{
      link.addEventListener('click',event=>{
        const view=link.dataset.viewLink;
        const href=link.getAttribute('href')||'';
        if(!view)return;
        event.preventDefault();
        if(href.startsWith('#')&&window.history&&window.history.replaceState){
          window.history.replaceState(null,'',href);
        }
        activateView(view,href.startsWith('#')?href:'');
      });
    });

    window.addEventListener('hashchange',()=>{
      const h=window.location.hash;
      if(hashToView[h])activateView(hashToView[h],h);
    });
  }

  if(menuToggle&&sidebar){
    menuToggle.addEventListener('click',()=>{
      const open=sidebar.classList.toggle('is-drawer-open');
      menuToggle.setAttribute('aria-expanded',open?'true':'false');
    });
  }

  // 3. Universal Copy-to-Clipboard Handler (WhatsApp summary, direct link, non-voter reminder)
  async function copyString(text,fallbackEl){
    if(navigator.clipboard&&navigator.clipboard.writeText){
      await navigator.clipboard.writeText(text);
      return true;
    }
    if(fallbackEl){
      const wasHidden=fallbackEl.hidden;
      fallbackEl.hidden=false;
      fallbackEl.select();
      document.execCommand('copy');
      fallbackEl.hidden=wasHidden;
      return true;
    }
    const tmp=document.createElement('textarea');
    tmp.value=text;
    tmp.setAttribute('readonly','');
    tmp.style.position='fixed';
    tmp.style.opacity='0';
    document.body.appendChild(tmp);
    tmp.select();
    document.execCommand('copy');
    document.body.removeChild(tmp);
    return true;
  }

  document.querySelectorAll('[data-copy-target],[data-copy-text]').forEach(btn=>{
    const original=btn.textContent;
    const doneText=btn.dataset.copiedLabel||(lang==='he'?'הועתק':'Copied');
    btn.addEventListener('click',async()=>{
      const targetId=btn.dataset.copyTarget;
      const targetEl=targetId?document.getElementById(targetId):null;
      const text=targetEl?(targetEl.value||targetEl.textContent||''):(btn.dataset.copyText||'');
      if(!text)return;
      try{
        await copyString(text,targetEl);
        btn.textContent=doneText;
        setTimeout(()=>{btn.textContent=original;},2200);
      }catch(_err){
        if(targetEl){
          targetEl.hidden=false;
          if(targetEl.select)targetEl.select();
        }
      }
    });
  });

  // 4. Live Countdown Timer until Survey Auto-Lock
  const countdownEls=Array.from(document.querySelectorAll('[data-countdown-until]'));
  if(countdownEls.length){
    function formatRemaining(ms){
      if(ms<=0)return lang==='he'?'הסקר נסגר':'Survey closed';
      const totalSec=Math.floor(ms/1000);
      const hrs=Math.floor(totalSec/3600);
      const mins=Math.floor((totalSec%3600)/60);
      const secs=totalSec%60;
      const pad=n=>String(n).padStart(2,'0');
      if(hrs>0){
        return lang==='he'
          ?('נסגר בעוד '+pad(hrs)+':'+pad(mins)+' שעות')
          :('Closes in '+pad(hrs)+':'+pad(mins)+'h');
      }
      return lang==='he'
        ?('נסגר בעוד '+pad(mins)+':'+pad(secs)+' דק׳')
        :('Closes in '+pad(mins)+':'+pad(secs));
    }
    let reloaded=false;
    function tickCountdowns(){
      const now=Date.now();
      countdownEls.forEach(el=>{
        const iso=el.dataset.countdownUntil;
        if(!iso)return;
        const target=Date.parse(iso);
        if(Number.isNaN(target))return;
        const diff=target-now;
        el.textContent=formatRemaining(diff);
        if(diff<=0&&!reloaded&&el.dataset.countdownAutoReload==='1'){
          reloaded=true;
          setTimeout(()=>window.location.reload(),1500);
        }
      });
    }
    tickCountdowns();
    window.setInterval(tickCountdowns,1000);
  }

  // 5. Live Polling while an active survey round is open (updates vote counters every 20s)
  const liveBadge=document.getElementById('live-status-badge');
  if(liveBadge&&liveBadge.dataset.liveUrl&&liveBadge.dataset.roundState==='open'){
    const liveUrl=liveBadge.dataset.liveUrl;
    const voteEls=document.querySelectorAll('[data-live-round-votes]');
    const totalEls=document.querySelectorAll('[data-live-total-feedback]');
    const pendingEls=document.querySelectorAll('[data-live-pending-count]');
    let lastVotes=Number(liveBadge.dataset.initialVotes||'0');
    async function pollLive(){
      if(document.hidden)return;
      try{
        const res=await fetch(liveUrl,{credentials:'same-origin',headers:{'Accept':'application/json'}});
        if(!res.ok)return;
        const data=await res.json();
        voteEls.forEach(el=>{el.textContent=String(data.active_round_votes);});
        totalEls.forEach(el=>{el.textContent=String(data.total_feedback);});
        pendingEls.forEach(el=>{el.textContent=String(data.pending_count);});
        if(data.active_round_votes!==lastVotes){
          lastVotes=data.active_round_votes;
          liveBadge.classList.add('is-updated');
          liveBadge.textContent=lang==='he'
            ?('עודכן חי · '+data.active_round_votes+' הצבעות (רענן לטבלאות)')
            :('Live update · '+data.active_round_votes+' votes (refresh for tables)');
        }
      }catch(_err){}
    }
    window.setInterval(pollLive,20000);
  }

  // 6. Desktop Keyboard Shortcuts ('/' to search/filter, Ctrl+Enter to submit active form, Esc to close menu)
  document.addEventListener('keydown',event=>{
    const tag=(event.target&&event.target.tagName||'').toLowerCase();
    const isTyping=tag==='input'||tag==='textarea'||tag==='select'||(event.target&&event.target.isContentEditable);

    if(event.key==='/'&&!isTyping&&!event.ctrlKey&&!event.metaKey&&!event.altKey){
      const filterEl=document.getElementById('admin-filter-dish')||document.getElementById('survey-label');
      if(filterEl){
        event.preventDefault();
        if(activateViewFn&&filterEl.id==='admin-filter-dish'){
          activateViewFn('summary','#recent-feedback');
        }
        filterEl.focus();
      }
      return;
    }

    if((event.ctrlKey||event.metaKey)&&event.key==='Enter'){
      const form=event.target&&event.target.closest?event.target.closest('form'):null;
      if(form){
        event.preventDefault();
        if(typeof form.requestSubmit==='function')form.requestSubmit();
        else form.submit();
      }
      return;
    }

    if(event.key==='Escape'&&sidebar&&menuToggle&&sidebar.classList.contains('is-drawer-open')){
      sidebar.classList.remove('is-drawer-open');
      menuToggle.setAttribute('aria-expanded','false');
    }
  });

  const printReport=document.getElementById('print-report');
  if(printReport){
    printReport.addEventListener('click',()=>window.print());
  }
})();
