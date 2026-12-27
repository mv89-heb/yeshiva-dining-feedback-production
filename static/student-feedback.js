(function(){
  const form=document.getElementById('student-feedback-form');
  if(!form)return;
  const list=document.getElementById('dish-list');
  const search=document.getElementById('dish-search');
  const count=document.getElementById('selected-dish-count');
  const panel=document.getElementById('dish-panel');
  const submit=document.getElementById('submit-feedback');
  const lang=document.documentElement.lang==='he'?'he':'en';
  const mealField=document.getElementById('meal_type');

  if(mealField){
    try{
      const hour=Number(new Intl.DateTimeFormat('en-US',{timeZone:'Asia/Jerusalem',hour:'2-digit',hourCycle:'h23'}).format(new Date()));
      mealField.value=hour>=5&&hour<11?'breakfast':hour>=11&&hour<17?'lunch':'dinner';
    }catch(_error){
      // Keep the server-rendered default if timezone data is unavailable.
    }
  }

  const words={
    en:{none:'Select at least one dish to continue.',one:'1 dish selected.',many:n=>n+' dishes selected.',missing:'Please rate each dish you selected.',required:'Select at least one dish before submitting.'},
    he:{none:'יש לבחור לפחות מנה אחת כדי להמשיך.',one:'נבחרה מנה אחת.',many:n=>'נבחרו '+n+' מנות.',missing:'יש לדרג כל מנה שבחרתם.',required:'יש לבחור לפחות מנה אחת לפני השליחה.'}
  };

  function selectedBoxes(){
    return Array.from(list.querySelectorAll('input[name="dish_slug"]:checked'));
  }
  function updateCount(){
    const selected=selectedBoxes().length;
    count.textContent=selected===0?words[lang].none:selected===1?words[lang].one:words[lang].many(selected);
  }

  // Dish cards are rendered server-side: the form remains usable if JavaScript is blocked.
  list.querySelectorAll('.dish-item').forEach(card=>{
    const checkbox=card.querySelector('input[name="dish_slug"]');
    const ratings=card.querySelector('.dish-item-rating');
    if(!checkbox||!ratings)return;
    const radios=Array.from(ratings.querySelectorAll('input[type="radio"]'));
    ratings.disabled=!checkbox.checked;
    radios.forEach(radio=>radio.required=checkbox.checked);
    checkbox.addEventListener('change',()=>{
      ratings.disabled=!checkbox.checked;
      radios.forEach(radio=>{
        radio.required=checkbox.checked;
        if(!checkbox.checked)radio.checked=false;
      });
      card.classList.toggle('is-selected',checkbox.checked);
      updateCount();
    });
  });
  updateCount();

  if(search){
    search.addEventListener('input',()=>{
      const query=search.value.trim().toLocaleLowerCase();
      list.querySelectorAll('.dish-item').forEach(card=>{
        card.hidden=!card.textContent.toLocaleLowerCase().includes(query);
      });
    });
  }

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
      return !card||!card.querySelector('input[type="radio"]:checked');
    });
    if(missing){
      event.preventDefault();
      panel.classList.add('dish-needs-attention');
      const target=missing.closest('.dish-item').querySelector('input[type="radio"]');
      if(target)target.focus();
      count.textContent=words[lang].missing;
      return;
    }
    submit.disabled=true;
    submit.querySelector('span').textContent=lang==='he'?'שולח…':'Sending…';
    submit.setAttribute('aria-busy','true');
  });
})();