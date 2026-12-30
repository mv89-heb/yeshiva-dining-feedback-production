(function(){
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
