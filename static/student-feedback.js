(function(){
  const form=document.getElementById('student-feedback-form');
  if(!form)return;
  const list=document.getElementById('dish-list');
  const search=document.getElementById('dish-search');
  const count=document.getElementById('selected-dish-count');
  const dock=document.getElementById('submit-dock');
  const dockSummary=document.getElementById('dock-live-summary');
  const emptyMsg=document.getElementById('empty-search-msg');
  const panel=document.getElementById('dish-panel');
  const submit=document.getElementById('submit-feedback');
  const groupTabs=Array.from(document.querySelectorAll('.diet-tab'));
  const featuredDivider=list.querySelector('[data-divider="featured"]');
  const moreDivider=list.querySelector('[data-divider="more"]');
  const lang=document.documentElement.lang==='he'?'he':'en';
  const mealField=document.getElementById('meal_type');
  let activeGroup='all';

  if(mealField){
    try{
      const hour=Number(new Intl.DateTimeFormat('en-US',{timeZone:'Asia/Jerusalem',hour:'2-digit',hourCycle:'h23'}).format(new Date()));
      mealField.value=hour>=5&&hour<11?'breakfast':hour>=11&&hour<17?'lunch':'dinner';
    }catch(_error){
      // Keep the server-rendered default if timezone data is unavailable.
    }
  }

  const words={
    en:{
      none:'Select at least one dish to continue.',
      one:'1 dish selected',
      many:n=>n+' dishes selected',
      dockEmpty:'Tap any dish above to rate it',
      dockPick:n=>(n===1?'1 dish picked':' '+n+' dishes picked').trim()+' — tap stars to rate',
      dockAvg:(n,avg)=>(n===1?'1 dish rated':n+' dishes rated')+' · avg '+avg+'★',
      missing:'Please rate each dish you selected.',
      required:'Select at least one dish before submitting.',
      vibes:{1:'😕 Not great',2:'😐 Meh',3:'🙂 Okay',4:'😋 Tasty!',5:'🔥 Fire!'}
    },
    he:{
      none:'יש לבחור לפחות מנה אחת כדי להמשיך.',
      one:'נבחרה מנה אחת',
      many:n=>'נבחרו '+n+' מנות',
      dockEmpty:'לחצו על המנות שאכלתם כדי לדרג',
      dockPick:n=>(n===1?'נבחרה מנה אחת':'נבחרו '+n+' מנות')+' — סמנו כוכבים לדירוג',
      dockAvg:(n,avg)=>(n===1?'דורגה מנה אחת':'דורגו '+n+' מנות')+' · ממוצע '+avg+'★',
      missing:'יש לדרג כל מנה שבחרתם.',
      required:'יש לבחור לפחות מנה אחת לפני השליחה.',
      vibes:{1:'😕 לא טוב',2:'😐 חלש',3:'🙂 סבבה',4:'😋 טעים!',5:'🔥 אש!'}
    }
  };

  function normalizeText(value){
    return (value||'')
      .toLocaleLowerCase()
      .replace(/['"`׳״־\-]/g,'')
      .replace(/\s+/g,' ')
      .trim();
  }

  function selectedBoxes(){
    return Array.from(list.querySelectorAll('input[name="dish_slug"]:checked'));
  }
  function updateCount(){
    const boxes=selectedBoxes();
    const selected=boxes.length;
    const ratings=boxes
      .map(box=>box.closest('.dish-item')?.querySelector('.dish-item-rating input[type="radio"]:checked'))
      .filter(Boolean)
      .map(r=>Number(r.value));
    const avg=ratings.length?(ratings.reduce((a,b)=>a+b,0)/ratings.length).toFixed(1):null;
    count.textContent=selected===0?words[lang].none:selected===1?words[lang].one:words[lang].many(selected);
    if(dockSummary){
      if(selected===0){
        dockSummary.textContent=words[lang].dockEmpty;
      }else if(ratings.length===selected&&avg){
        dockSummary.textContent=words[lang].dockAvg(selected,avg);
      }else{
        dockSummary.textContent=words[lang].dockPick(selected);
      }
    }
    if(dock){
      dock.classList.toggle('is-ready',selected>0&&ratings.length===selected);
    }
  }
  function syncCardVisuals(card){
    const checkbox=card.querySelector('input[name="dish_slug"]');
    const radios=Array.from(card.querySelectorAll('.dish-item-rating input[type="radio"]'));
    const checkedRadio=radios.find(r=>r.checked);
    const value=checkedRadio?Number(checkedRadio.value):0;
    const reasonsBox=card.querySelector('.dish-reasons');
    const vibe=card.querySelector('.dish-vibe');
    const isChecked=Boolean(checkbox&&checkbox.checked);
    card.classList.toggle('is-selected',isChecked);
    radios.forEach(radio=>{
      radio.required=isChecked;
      const label=radio.closest('label');
      if(label)label.classList.toggle('is-lit',value>0&&Number(radio.value)<=value);
    });
    if(vibe){
      vibe.className='dish-vibe'+(value?' vibe-'+value:'');
      if(isChecked&&value>=1&&value<=5){
        vibe.textContent=words[lang].vibes[value];
        vibe.hidden=false;
      }else{
        vibe.textContent='';
        vibe.hidden=true;
      }
    }
    if(reasonsBox){
      const showReasons=Boolean(isChecked&&value>=1&&value<=2);
      reasonsBox.hidden=!showReasons;
      if(!showReasons){
        reasonsBox.querySelectorAll('input[type="checkbox"]').forEach(box=>box.checked=false);
      }
    }
  }
  function applyFilters(){
    const query=normalizeText(search?search.value:'');
    const terms=query?query.split(' '):[];
    let visible=0;
    let visibleFeatured=0;
    let visibleMore=0;
    list.querySelectorAll('.dish-item').forEach(card=>{
      const groupOk=activeGroup==='all'||card.dataset.group===activeGroup||card.dataset.diet===activeGroup;
      const haystack=normalizeText(card.dataset.search||card.textContent||'');
      const searchOk=terms.length===0||terms.every(term=>haystack.includes(term));
      const show=groupOk&&searchOk;
      card.hidden=!show;
      if(show){
        visible+=1;
        if(card.dataset.featured==='1')visibleFeatured+=1;
        else visibleMore+=1;
      }
    });
    if(featuredDivider)featuredDivider.hidden=visibleFeatured===0;
    if(moreDivider)moreDivider.hidden=visibleFeatured===0||visibleMore===0;
    if(emptyMsg)emptyMsg.hidden=visible>0;
  }

  // Dish cards are rendered server-side: the form remains usable if JavaScript is blocked.
  list.querySelectorAll('.dish-item').forEach(card=>{
    const checkbox=card.querySelector('input[name="dish_slug"]');
    const radios=Array.from(card.querySelectorAll('.dish-item-rating input[type="radio"]'));
    if(!checkbox)return;

    // One-tap rating: clicking any star automatically selects the dish.
    radios.forEach(radio=>{
      radio.addEventListener('change',()=>{
        if(radio.checked&&!checkbox.checked){
          checkbox.checked=true;
        }
        syncCardVisuals(card);
        updateCount();
      });
    });

    checkbox.addEventListener('change',()=>{
      if(!checkbox.checked){
        radios.forEach(radio=>radio.checked=false);
      }
      syncCardVisuals(card);
      updateCount();
    });

    syncCardVisuals(card);
  });
  updateCount();

  if(search){
    search.addEventListener('input',applyFilters);
  }
  groupTabs.forEach(tab=>{
    tab.addEventListener('click',()=>{
      activeGroup=tab.dataset.group||tab.dataset.diet||'all';
      groupTabs.forEach(btn=>{
        const isCurrent=btn===tab;
        btn.classList.toggle('is-active',isCurrent);
        btn.setAttribute('aria-pressed',isCurrent?'true':'false');
      });
      applyFilters();
    });
  });

  form.addEventListener('submit',event=>{
    const selected=selectedBoxes();
    if(selected.length===0){
      event.preventDefault();
      count.textContent=words[lang].required;
      if(search)search.focus();
      return;
    }
    const missing=selected.find(checkbox=>{
      const card=checkbox.closest('.dish-item');
      return !card||!card.querySelector('.dish-item-rating input[type="radio"]:checked');
    });
    if(missing){
      event.preventDefault();
      panel.classList.add('dish-needs-attention');
      const card=missing.closest('.dish-item');
      if(card)card.scrollIntoView({behavior:'smooth',block:'center'});
      const target=card?card.querySelector('.dish-item-rating input[type="radio"]'):null;
      if(target)target.focus();
      count.textContent=words[lang].missing;
      return;
    }
    submit.disabled=true;
    submit.querySelector('span').textContent=lang==='he'?'שולח…':'Sending…';
    submit.setAttribute('aria-busy','true');
  });
})();
