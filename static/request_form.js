/* Interactive UI prototype. No writes to Django / MySQL. */
(() => {
  'use strict';
  const root = document.getElementById('request-prototype');
  if (!root) return;
  const $ = id => document.getElementById(id);
  const form = $('position-form');
  const key = `bft-prototype-v1:${root.dataset.user}`;
  const categories = {equipment:'Оборудование', vm:'Виртуализация', software:'ПО'};
  const rates = [15342,119131,22905]; // thousandths of a ruble, per month
  const capacity = [5,32,200]; // fixed test case from criterion 1, not the DB pool
  const money = cents => (cents / 100).toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2}) + ' ₽/мес.';
  let category = 'equipment', positions = [], editing = -1;
  const required = '<span class="required">*</span>';
  const field = (id,label,markup) => `<div class="field"><label for="${id}">${label}</label>${markup}</div>`;
  const input = (id,type='text',extra='') => `<input id="${id}" name="${id}" type="${type}" ${extra}>`;
  const select = (id,options) => `<select id="${id}" name="${id}">${options.map(([v,l])=>`<option value="${v}">${l}</option>`).join('')}</select>`;
  const node = (tag,text,cls) => { const e=document.createElement(tag); e.textContent=text; if(cls)e.className=cls; return e; };
  function notice(text){ $('notice').textContent=text; }
  function resetPreview(){ $('preview-result').hidden=true; }
  function showFields(next,values={}){
    category=next;
    root.querySelectorAll('[data-category]').forEach(b=>{b.setAttribute('aria-pressed',String(b.dataset.category===category)); b.disabled=editing>=0;});
    const f=$('category-fields');
    if(category==='vm'){
      f.innerHTML=field('pool','Пул ресурсов '+required,select('pool',[['demo','Стендовый пул (5 / 32 / 200)'],['unknown','Пул без данных об остатке']]))+
        '<div class="field-grid three">'+['vcpu','ram','hdd'].map((id,i)=>field(id,['vCPU','RAM, ГБ','HDD, ГБ'][i]+' '+required,input(id,'number','min="0" max="2147483647" step="1" value="0"')+`<small data-remaining="${i}">Свободно: ${capacity[i]}</small>`)).join('')+'</div>'+
        '<small>Тип объёма: дополнительные мощности, не текущее потребление.</small>'+
        '<div class="field-grid">'+field('start','Начало проекта',input('start','date'))+field('end','Окончание проекта',input('end','date'))+'</div>'+field('tariff','Тариф',select('tariff',[['demo','Стендовый · за месяц'],['unknown','Не подтверждён / конфликт ставок']]))+'<small>Даты необязательны до уточнения БФТ. Итог за весь проект не рассчитывается.</small>';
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
  function read(){const result={category}; for(const [k,v] of new FormData(form)) result[k]=v.trim();return result;}
  function intOK(v,min=0){return typeof v==='string' && /^\d+$/.test(v) && Number.isSafeInteger(Number(v)) && Number(v)>=min && Number(v)<=2147483647;}
  function valid(p){
    const errors=[]; const add=(id,msg)=>errors.push({id,msg});
    if(!p.reason || p.reason.length>2000) add('reason','Укажите обоснование (до 2000 символов).');
    if(p.category==='vm'){
      const ids=['vcpu','ram','hdd']; ids.forEach((id,i)=>{if(!intOK(p[id]))add(id,`${['vCPU','RAM','HDD'][i]}: введите целое неотрицательное число.`);});
      if(ids.every(id=>intOK(p[id])) && ids.every(id=>Number(p[id])===0))add('vcpu','Запросите хотя бы один ресурс больше нуля.');
      if(!['demo','unknown'].includes(p.pool))add('pool','Выберите пул.');
      if(!['demo','unknown'].includes(p.tariff))add('tariff','Выберите тарифный сценарий.');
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
    if(p.category!=='vm')return {cost:'Не рассчитана',warning:'Каталог и цена не проверены. До утверждения необходима сверка.'};
    if(!['vcpu','ram','hdd'].every(id=>intOK(p[id])))return {cost:'—',warning:'Введите корректные объёмы.'};
    const q=['vcpu','ram','hdd'].map(id=>Number(p[id]));
    if(q.every(n=>n===0))return {cost:'—',warning:'Запросите хотя бы один ресурс больше нуля.'};
    const cents=Math.floor((q.reduce((a,n,i)=>a+n*rates[i],0)+5)/10);
    const deficit=q.map((n,i)=>n-capacity[i]).map((n,i)=>n>0?`${['vCPU','RAM, ГБ','HDD, ГБ'][i]}: ${n}`:null).filter(Boolean);
    const warnings=[];
    if(p.tariff!=='demo')warnings.push('Тариф не подтверждён: стоимость недоступна.');
    if(p.pool!=='demo')warnings.push('Остаток не проверен: нет сведений о пуле.');else if(deficit.length)warnings.push('Дефицит: '+deficit.join('; ')+'.');
    return {cost:p.tariff==='demo'?money(cents):'Не рассчитана',warning:warnings.join(' '),ok:!warnings.length};
  }
  function updateFeedback(){
    const p=read(), a=assessment(p), f=$('feedback'); f.replaceChildren();
    if(category==='vm')root.querySelectorAll('[data-remaining]').forEach(e=>e.textContent=p.pool==='demo'?'Свободно: '+capacity[Number(e.dataset.remaining)]:'Свободно: неизвестно');
    f.append(node('small','Предварительная стоимость'),node('strong',a.cost));
    if(category==='vm'&&p.tariff==='demo')f.append(node('p','Стендовые ставки: 15,342 / 119,131 / 22,905 ₽ за единицу в месяц.'));
    if(a.warning)f.append(node('p',a.warning,'warning'));else if(a.ok)f.append(node('p','По стендовому остатку ресурсов достаточно.'));
    if(category==='vm'&&(p.tariff!=='demo'||p.pool!=='demo'||a.warning.startsWith('Дефицит')))f.append(node('p','В целевом процессе утверждение заблокировано.','warning'));
  }
  function clearErrors(){ $('form-errors').hidden=true;form.querySelectorAll('[aria-invalid]').forEach(e=>e.removeAttribute('aria-invalid')); }
  function errorsUI(errors){clearErrors();const el=$('form-errors');el.replaceChildren(node('b','Исправьте данные позиции:'));const ul=node('ul','');for(const e of errors){ul.append(node('li',e.msg));$(e.id)?.setAttribute('aria-invalid','true');}el.append(ul);el.hidden=false;$(errors[0].id)?.focus();}
  function resetEditor(){editing=-1;$('editor-title').textContent='Добавление позиции';$('add-position').textContent='+ Добавить позицию';$('cancel-edit').hidden=true;showFields(category);}
  function describe(p){return p.category==='vm'?`${p.vcpu} vCPU · ${p.ram} ГБ RAM · ${p.hdd} ГБ HDD`:`${p.name} · ${p.quantity} ${p.category==='software'?'лиц.':'шт.'} · квартал ${p.quarter}`;}
  function renderPositions(){
    const list=$('positions');list.replaceChildren();$('count').textContent=String(positions.length)+' поз.';
    if(!positions.length)list.append(node('p','Пока нет позиций. Добавьте первый ресурс.','muted'));
    positions.forEach((p,i)=>{const a=assessment(p), card=node('article','','position-card');card.append(node('h3',`${i+1}. ${categories[p.category]}`),node('p',describe(p)),node('p',a.cost));if(a.warning)card.append(node('p',a.warning,'warning'));const controls=node('div','','position-controls');for(const [action,label] of [['edit','Изменить'],['remove','Удалить']]){const b=node('button',label,'secondary');b.type='button';b.dataset.action=action;b.dataset.index=i;controls.append(b);}card.append(controls);list.append(card);});
    $('preview').disabled=!positions.length; $('save-draft').disabled=false; resetPreview();
  }
  root.querySelectorAll('[data-category]').forEach(b=>b.addEventListener('click',()=>{if(editing<0)showFields(b.dataset.category,{reason:$('reason').value});}));
  form.addEventListener('input',()=>{clearErrors();updateFeedback();});form.addEventListener('change',updateFeedback);
  form.addEventListener('submit',e=>{e.preventDefault();const p=read(),errors=valid(p);if(errors.length){errorsUI(errors);return;}if(editing>=0)positions[editing]=p;else positions.push(p);resetEditor();renderPositions();notice('Позиция добавлена / обновлена. Сохраните черновик, чтобы не потерять данные.');});
  $('cancel-edit').addEventListener('click',resetEditor);
  $('positions').addEventListener('click',e=>{const b=e.target.closest('[data-action]');if(!b)return;const i=Number(b.dataset.index);if(b.dataset.action==='remove'){positions.splice(i,1);resetEditor();renderPositions();notice('Позиция удалена. Сохраните изменения.');}else{editing=i;showFields(positions[i].category,positions[i]);$('editor-title').textContent=`Редактирование позиции №${i+1}`;$('add-position').textContent='Сохранить позицию';$('cancel-edit').hidden=false;}});
  $('save-draft').addEventListener('click',()=>{if(editing>=0){notice('Сначала сохраните или отмените правку позиции.');return;}try{localStorage.setItem(key,JSON.stringify(positions));notice('Добавленные позиции сохранены в браузере. Не добавленные поля не сохраняются.');}catch{notice('Браузер не разрешил сохранить черновик.');}});
  $('clear-draft').addEventListener('click',()=>{if(!confirm('Удалить локальный черновик и все позиции?'))return;try{localStorage.removeItem(key);}catch{}positions=[];resetEditor();renderPositions();notice('Локальный черновик очищен.');});
  $('preview').addEventListener('click',()=>{
    if(editing>=0){notice('Сначала сохраните или отмените правку позиции.');return;}
    const box=$('preview-result');box.replaceChildren(node('h3','Предварительная проверка'),node('p',`Позиции: ${positions.length}. Обязательные поля заполнены.`));
    const list=node('ul','');positions.forEach((p,i)=>{const a=assessment(p);list.append(node('li',`№${i+1}: ${a.warning||'Стендовая оценка и остаток проверены.'}`));});box.append(list);
    const vm=positions.filter(p=>p.category==='vm'&&p.pool==='demo');const total=['vcpu','ram','hdd'].map(id=>vm.reduce((s,p)=>s+Number(p[id]),0));const extra=total.map((v,i)=>v>capacity[i]?`${['vCPU','RAM, ГБ','HDD, ГБ'][i]}: ${v-capacity[i]}`:null).filter(Boolean);if(extra.length)box.append(node('p','Суммарный дефицит по стендовому пулу: '+extra.join('; '),'warning'));
    box.append(node('p','Это предпросмотр. Заявка не отправлена, резерв не создан.'));box.className='preview-box';box.hidden=false;notice('Предпросмотр сформирован.');
  });
  try{const saved=JSON.parse(localStorage.getItem(key)||'[]');if(Array.isArray(saved))positions=saved.filter(p=>p&&Object.hasOwn(categories,p.category)&&valid(p).length===0);}catch{}
  showFields(category);renderPositions();if(positions.length)notice('Локальный черновик восстановлен.');
})();
