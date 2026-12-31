(function(){
  const shell=document.getElementById('admin-shell');
  const sidebar=document.getElementById('admin-sidebar');
  const menuToggle=document.getElementById('admin-menu-toggle');

  if(shell){
    const panels=Array.from(shell.querySelectorAll('[data-view-panel]'));
    const links=Array.from(shell.querySelectorAll('[data-view-link]'));
    const hashToView={
      '#overview':'summary',
      '#insights':'summary',
      '#dish-ratings':'summary',
      '#recent-feedback':'summary',
      '#survey-history':'summary',
      '#survey-control':'survey',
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
      // Ensure at least the primary sidebar link for the view is highlighted.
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

  const copyBtn=document.getElementById('copy-whatsapp-btn');
  const source=document.getElementById('whatsapp-summary-text');
  if(copyBtn&&source){
    const original=copyBtn.textContent;
    const doneText=copyBtn.dataset.copiedLabel||'Copied!';
    copyBtn.addEventListener('click',async()=>{
      const text=source.value||'';
      try{
        if(navigator.clipboard&&navigator.clipboard.writeText){
          await navigator.clipboard.writeText(text);
        }else{
          source.hidden=false;
          source.select();
          document.execCommand('copy');
          source.hidden=true;
        }
        copyBtn.textContent=doneText;
        setTimeout(()=>{copyBtn.textContent=original;},2200);
      }catch(_err){
        source.hidden=false;
        source.select();
      }
    });
  }

  const printReport=document.getElementById('print-report');
  if(printReport){
    printReport.addEventListener('click',()=>window.print());
  }
})();
