(() => {
  'use strict';
  const root = document.getElementById('request-prototype');
  if (!root) return;
  const $ = id => document.getElementById(id);
  const form = $('position-form');
  const key = `bft-prototype-v1:${root.dataset.user}`;
  const categories = {equipment:'Оборудование', vm:'Виртуализация', software:'ПО'};
  const inventory = JSON.parse($('inventory').textContent);
  const pools = inventory.pools;
  const tariff = inventory.tariff;
  const poolFor = p => pools.find(pool => pool.id === p.pool);
  const storedKey = key + ':submission';
  let token = root.dataset.token, dirty = false, busy = false;
  const money = cents => (cents / 100).toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2}) + ' ₽/мес.';
  let category = 'equipment', positions = [], editing = -1;
  const required = '<span class="required">*</span>';
  const field = (id,label,markup) => `<div class="field"><label for="${id}">${label}</label>${markup}</div>`;
  const input = (id,type='text',extra='') => `<input id="${id}" name="${id}" type="${type}" ${extra}>`;
  const escapeHTML = value => String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const select = (id,options) => `<select id="${id}" name="${id}">${options.map(([v,l])=>`<option value="${escapeHTML(v)}">${escapeHTML(l)}</option>`).join('')}</select>`;
  const node = (tag,text,cls) => { const e=document.createElement(tag); e.textContent=text; if(cls)e.className=cls; return e; };
  function notice(text){ $('notice').textContent=text; }
  function resetPreview(){ $('preview-result').hidden=true; }
  function showFields(next,values={}){
    category=next;
    root.querySelectorAll('[data-category]').forEach(b=>{b.setAttribute('aria-pressed',String(b.dataset.category===category)); b.disabled=editing>=0;});
    const f=$('category-fields');
    if(category==='vm'){
      f.innerHTML=field('pool','Пул ресурсов '+required,select('pool',pools.map(p=>[p.id,p.name])))+
        '<div class="field-grid three">'+['vcpu','ram','hdd'].map((id,i)=>field(id,['vCPU','RAM, ГБ','HDD, ГБ'][i]+' '+required,input(id,'number','min="0" max="2147483647" step="1" value="0"')+`<small data-remaining="${i}"></small>`)).join('')+'</div>'+
        '<small>Тип объёма: дополнительные мощности, не текущее потребление.</small>'+
        '<div class="field-grid">'+field('start','Начало проекта',input('start','date','min="1000-01-01" max="9999-12-31"'))+field('end','Окончание проекта',input('end','date','min="1000-01-01" max="9999-12-31"'))+'</div>'+field('tariff','Тариф',select('tariff',[['auto',tariff ? tariff.version : 'Нет подтверждённой ставки'],['unknown','Ставка требует сверки']]))+'<small>Даты необязательны до уточнения БФТ. Итог за весь проект не рассчитывается.</small>';
    } else {
      f.innerHTML=field('name',(category==='equipment'?'Наименование оборудования':'Наименование ПО')+' '+required,input('name','text','maxlength="255" placeholder="'+(category==='equipment'?'Например, ноутбук':'Например, офисное ПО')+'"'))+
        '<div class="field-grid">'+field('quantity',(category==='software'?'Количество лицензий':'Количество, шт.')+' '+required,input('quantity','number','min="1" max="2147483647" step="1" value="1"'))+field('quarter','Квартал '+required,select('quarter',[['','Выберите квартал'],['1','I квартал'],['2','II квартал'],['3','III квартал'],['4','IV квартал']]))+'</div>'+
        field('recipients','Получатели '+required,input('recipients','text','maxlength="255" placeholder="Сотрудники или подразделение"'))+
        (category==='software'?field('operation','Тип операции '+required,select('operation',[['','Выберите операцию'],['purchase','Закупка'],['renewal','Продление']])):'');
    }
    $('reason').value=values.reason||'';
    for(const el of f.querySelectorAll('input,select')) if(Object.hasOwn(values,el.name)) el.value=values[el.name];
    clearErrors(); updateFeedback();
  }
  function read(){const result={category}; for(const [k,v] of new FormData(form)) if(k!=='csrfmiddlewaretoken') result[k]=v.trim();return result;}
  function intOK(v,min=0){return typeof v==='string' && /^\d+$/.test(v) && Number.isSafeInteger(Number(v)) && Number(v)>=min && Number(v)<=2147483647;}
  function valid(p){
    const errors=[]; const add=(id,msg)=>errors.push({id,msg});
    if(!p.reason || p.reason.length>2000) add('reason','Укажите обоснование (до 2000 символов).');
    if(p.category==='vm'){
      const ids=['vcpu','ram','hdd']; ids.forEach((id,i)=>{if(!intOK(p[id]))add(id,`${['vCPU','RAM','HDD'][i]}: введите целое неотрицательное число.`);});
      if(ids.every(id=>intOK(p[id])) && ids.every(id=>Number(p[id])===0))add('vcpu','Запросите хотя бы один ресурс больше нуля.');
      if(!poolFor(p))add('pool','Выберите пул.');
      if(!['auto','unknown'].includes(p.tariff))add('tariff','Выберите тарифный сценарий.');
      for(const key of ['start','end']){
        if(p[key] && (!/^\d{4}-\d{2}-\d{2}$/.test(p[key]) || p[key]<'1000-01-01'))
          add(key,'Укажите дату с годом от 1000 до 9999.');
      }
      if(p.start && p.end && p.start>p.end)add('end','Окончание проекта не может быть раньше начала.');
    }else{
      if(!p.name || p.name.length>255)add('name','Укажите наименование (до 255 символов).');
      if(!intOK(p.quantity,1))add('quantity','Количество должно быть положительным целым числом.');
      if(!['1','2','3','4'].includes(p.quarter))add('quarter','Выберите квартал.');
      if(!p.recipients || p.recipients.length>255)add('recipients','Укажите получателей (до 255 символов).');
      if(p.category==='software'&&!['purchase','renewal'].includes(p.operation))add('operation','Выберите закупку или продление.');
    }return errors;
  }
  function assessment(p){
    if(p.category!=='vm')return {cost:'Не рассчитана',warning:'Система сверит наименование с каталогом при проверке заявки.'};
    if(!['vcpu','ram','hdd'].every(id=>intOK(p[id])))return {cost:'—',warning:'Введите корректные объёмы.'};
    const q=['vcpu','ram','hdd'].map(id=>Number(p[id]));
    if(q.every(n=>n===0))return {cost:'—',warning:'Запросите хотя бы один ресурс больше нуля.'};
    const pool=poolFor(p), warnings=[];
    const confirmed=tariff && p.tariff==='auto';
    // Tariffs come from a DecimalField with four decimal places.
    let cents=null;
    if(confirmed){
      const units=tariff.rates.map(rate=>{
        const [whole,fraction='']=rate.split('.');
        return BigInt(whole)*10000n+BigInt(fraction.padEnd(4,'0'));
      });
      const total=q.reduce((sum,amount,i)=>sum+BigInt(amount)*units[i],0n);
      const rounded=(total+50n)/100n;
      if(rounded<=99999999999999n)cents=Number(rounded);
      else warnings.push('Оценка превышает диапазон хранения стоимости.');
    }
    if(!confirmed)warnings.push(inventory.tariff_issue || 'Тариф не подтверждён.');
    q.forEach((n,i)=>{
      if(!n)return;
      const free=pool?.free[i], label=['vCPU','RAM (ГБ)','HDD (ГБ)'][i];
      if(free==null)warnings.push('Остаток не проверен: '+label+'.');
      else if(n>free)warnings.push('Дефицит '+label+': '+(n-free)+'.');
    });
    return {cost:cents!==null?money(cents):'Не рассчитана',warning:warnings.join(' ')};
  }
  function updateFeedback(){
    const p=read(), a=assessment(p), f=$('feedback'); f.replaceChildren();
    if(category==='vm')root.querySelectorAll('[data-remaining]').forEach(e=>e.textContent='Свободно: '+(poolFor(p)?.free[Number(e.dataset.remaining)]??'неизвестно'));
    f.append(node('small','Предварительная стоимость'),node('strong',a.cost));
    if(category==='vm' && tariff?.test && p.tariff==='auto')f.append(node('p','Расчёт по стендовому тарифу.'));
    if(a.warning)f.append(node('p',a.warning,'warning'));
  }
  function clearErrors(){ $('form-errors').hidden=true;form.querySelectorAll('[aria-invalid]').forEach(e=>e.removeAttribute('aria-invalid')); }
  function errorsUI(errors){clearErrors();const el=$('form-errors');el.replaceChildren(node('b','Исправьте данные позиции:'));const ul=node('ul','');for(const e of errors){ul.append(node('li',e.msg));$(e.id)?.setAttribute('aria-invalid','true');}el.append(ul);el.hidden=false;$(errors[0].id)?.focus();}
  function resetEditor(){dirty=false;editing=-1;$('editor-title').textContent='Добавление позиции';$('add-position').textContent='+ Добавить позицию';$('cancel-edit').hidden=true;showFields(category);}
  function describe(p){return p.category==='vm'?`${p.vcpu} vCPU · ${p.ram} ГБ RAM · ${p.hdd} ГБ HDD`:`${p.name} · ${p.quantity} ${p.category==='software'?'лиц.':'шт.'} · квартал ${p.quarter}`;}
  function renderPositions(){
    const list=$('positions');list.replaceChildren();$('count').textContent=String(positions.length)+' поз.';
    if(!positions.length)list.append(node('p','Пока нет позиций. Добавьте первый ресурс.','muted'));
    positions.forEach((p,i)=>{const a=assessment(p), card=node('article','','position-card');card.append(node('h3',`${i+1}. ${categories[p.category]}`),node('p',describe(p)),node('p',a.cost));if(a.warning)card.append(node('p',a.warning,'warning'));const controls=node('div','','position-controls');for(const [action,label] of [['edit','Изменить'],['remove','Удалить']]){const b=node('button',label,'secondary');b.type='button';b.dataset.action=action;b.dataset.index=i;controls.append(b);}card.append(controls);list.append(card);});
    $('submit-demand').disabled=!positions.length; $('preview').disabled=!positions.length; $('save-draft').disabled=false; resetPreview();
  }
  root.querySelectorAll('[data-category]').forEach(b=>b.addEventListener('click',()=>{if(editing<0 && b.dataset.category!==category){if(dirty && !confirm('Сменить категорию и очистить её поля?'))return;showFields(b.dataset.category,{reason:$('reason').value});persist();}}));
  form.addEventListener('input',()=>{dirty=true;$('cancel-edit').hidden=false;clearErrors();updateFeedback();persist();});form.addEventListener('change',updateFeedback);
  form.addEventListener('submit',e=>{e.preventDefault();const p=read(),errors=valid(p);if(errors.length){errorsUI(errors);return;}if(editing>=0)positions[editing]=p;else positions.push(p);resetEditor();renderPositions();persist();notice('Позиция добавлена / обновлена. Можно добавить следующую позицию.');});
  $('cancel-edit').addEventListener('click',()=>{resetEditor();persist();});
  function editPosition(index){
    editing=index;
    showFields(positions[index].category,positions[index]);
    $('editor-title').textContent='Редактирование позиции №'+(index+1);
    $('add-position').textContent='Сохранить позицию';
    $('cancel-edit').hidden=false;
    resetPreview();
    persist();
  }
  $('positions').addEventListener('click',event=>{
    const button=event.target.closest('[data-action]');
    if(!button || (dirty && !confirm('Отменить текущий ввод позиции?')))return;
    dirty=false;
    const index=Number(button.dataset.index);
    if(button.dataset.action==='remove'){
      positions.splice(index,1);
      resetEditor();renderPositions();persist();notice('Позиция удалена.');
    }else editPosition(index);
  });
  function persist(){
    try {
      localStorage.setItem(storedKey,JSON.stringify({token,positions,editing,dirty,editor:read()}));
      return true;
    } catch {notice('Черновик доступен только в текущем окне.');return false;}
  }
  $('save-draft').addEventListener('click',()=>{if(persist())notice('Черновик сохранён в этом браузере вместе с незавершённой позицией.');});
  $('clear-draft').addEventListener('click',()=>{
    if(!confirm('Удалить черновик и все позиции?'))return;
    try{localStorage.removeItem(storedKey);localStorage.removeItem(key);}catch{}
    location.reload();
  });
  async function send(action){
    if(busy)return;
    if(editing>=0 || dirty){notice('Сначала добавьте позицию, сохраните правку или отмените ввод.');$('cancel-edit').hidden=false;return;}
    busy=true;root.inert=true;persist();
    let navigating=false;
    try {
      const response=await fetch(location.pathname,{method:'POST',headers:{
        'Content-Type':'application/json','X-CSRFToken':form.elements.csrfmiddlewaretoken.value
      },body:JSON.stringify({token,action,items:positions})});
      if(response.redirected){notice('Сеанс завершён. Войдите снова и восстановите черновик.');return;}
      if(!response.headers.get('content-type')?.includes('application/json')){
        notice('Сервер не подтвердил подачу. Обновите страницу и повторите попытку с этим черновиком.');return;
      }
      const result=await response.json();
      const box=$('preview-result');box.replaceChildren();box.hidden=false;box.className='preview-box';
      if(!response.ok){
        notice(result.message || 'Не удалось проверить заявку.');
        for(const row of result.errors||[]){
          box.append(node('h3','Позиция №'+row.number));
          const errors=Object.entries(row.fields).map(([id,msg])=>({id,msg}));
          for(const error of errors)box.append(node('p',error.msg));
          const button=node('button','Исправить позицию №'+row.number,'secondary');
          button.type='button';
          button.addEventListener('click',()=>{
            if(dirty || editing>=0){notice('Сохраните или отмените текущую правку.');return;}
            editPosition(row.number-1);
            errorsUI(errors);
            if(!$(errors[0].id))$('form-errors').scrollIntoView({block:'center'});
          });
          box.append(button);
        }
      }else if(action==='preview'){
        notice(result.message);box.append(node('p','Проверено позиций: '+positions.length));
        // C5: authoritative estimates from the server, not the browser cache.
        const periods = {'разово':'разово','месяц':'в месяц','год':'в год'};
        const amountText = (amount,period) => amount === null || amount === undefined ? 'Не рассчитана' :
          Number(amount).toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2})+' ₽ '+(periods[period] || '');
        const labels = {vcpu:'vCPU',ram:'RAM, ГБ',hdd:'HDD, ГБ'};
        if(Array.isArray(result.estimates)){
          box.append(node('h3','Расчёт сервера по позициям'));
          for(const row of result.estimates){
            const card=node('article','','position-card');
            card.append(node('h3','№'+row.number+' · '+row.category),
                        node('p',amountText(row.estimated_cost,row.cost_period)),
                        node('p','Проверка: '+row.validation_status));
            if(row.test_estimate)card.append(node('small','Стендовая оценка, не финансовый норматив.'));
            if(row.tariff_version)card.append(node('small','Тариф: '+row.tariff_version));
            if(row.available){
              card.append(node('p','Пул: '+row.pool));
              for(const [r,label] of Object.entries(labels)){
                const deficit=row.deficit?.[r];
                card.append(node('p',label+': запрошено '+(row.requested?.[r]??'—')+
                  ', свободно '+(row.available[r]??'неизвестно')+
                  ', дефицит '+(deficit??'не проверен'), deficit>0?'warning':''));
                if(row.shared_deficit?.[r]>0)card.append(node('p','Общий дефицит пула '+label+': '+row.shared_deficit[r],'warning'));
              }
            }
            box.append(card);
          }
          box.append(node('h3','Итоги по периодам (известные суммы)'));
          for(const [period,value] of Object.entries(result.totals_by_period||{}))
            box.append(node('p',amountText(value,period)));
          if(result.unknown_cost_count)box.append(node('p','Позиций без расчёта: '+result.unknown_cost_count,'warning'));
          box.append(node('small','Разные периоды не складываются. Остатки проверяются повторно при утверждении.'));
        }
        for(const msg of result.warnings)box.append(node('p',msg,'warning'));
      }else{
        try{localStorage.removeItem(storedKey);localStorage.removeItem(key);}catch{}
        navigating=true;location.replace(result.url);
      }
    }catch{notice('Ответ сервера не получен. Повторите отправку с этим же черновиком.');}
    finally{if(!navigating){busy=false;root.inert=false;}}
  }
  $('preview').addEventListener('click',()=>send('preview'));
  $('submit-demand').addEventListener('click',()=>send('submit'));
  let saved;
  try{
    saved=JSON.parse(localStorage.getItem(storedKey));
    if(saved && Array.isArray(saved.positions)){
      positions=saved.positions;token=saved.token || token;
      editing=Number.isInteger(saved.editing) && saved.editing>=0 && saved.editing<positions.length?saved.editing:-1;
      dirty=!!saved.dirty;
    }else{
      const legacy=JSON.parse(localStorage.getItem(key)||'[]');
      if(Array.isArray(legacy))positions=legacy.map(p=>p.category!=='vm'?p:{...p,
        pool:pools.find(x=>x.name===(p.pool==='demo'?'Учебный пул':'Пул без данных об остатке'))?.id||'',
        tariff:p.tariff==='demo'?'auto':'unknown'});
    }
  }catch{}
  const editor=saved?.editor||{};
  showFields(Object.hasOwn(categories,editor.category)?editor.category:category,editor);
  if(editing>=0){$('editor-title').textContent='Редактирование позиции №'+(editing+1);$('add-position').textContent='Сохранить позицию';}
  $('cancel-edit').hidden=editing<0&&!dirty;renderPositions();
  if(positions.length||dirty)notice('Черновик восстановлен.');
})();
