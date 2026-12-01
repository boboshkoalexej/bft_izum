/* Checkpoint 2 UI. No network writes; all business actions belong to Django. */
(() => {
  'use strict';
  const registry = document.querySelector('[data-registry]');
  if (registry) {
    const body = registry.querySelector('#ui-registry-body');
    const rows = Array.from(body.querySelectorAll('[data-request-row]'));
    const search = registry.querySelector('#ui-search');
    const status = registry.querySelector('#ui-status');
    const order = registry.querySelector('#ui-order');
    const count = registry.querySelector('#ui-result-count');
    const empty = registry.querySelector('#ui-no-results');
    const processing = document.getElementById('ui-processing-count');
    const text = (row, selector) => row.querySelector(selector).textContent.trim();
    const normal = value => value.toLocaleLowerCase('ru-RU').trim();
    const collator = new Intl.Collator('ru', {numeric:true,sensitivity:'base'});
    if (processing) processing.textContent = rows.filter(r => r.dataset.status === 'В обработке').length;
    function refresh() {
      const query = normal(search.value);
      const sorted = rows.slice();
      if (order.value === 'number') sorted.sort((a,b) => collator.compare(text(a,'[data-number]'),text(b,'[data-number]')));
      if (order.value === 'department') sorted.sort((a,b) => collator.compare(text(a,'[data-department]'),text(b,'[data-department]')));
      let visible = 0;
      for (const row of sorted) {
        const haystack = normal(text(row,'[data-number]') + ' ' + text(row,'[data-department]'));
        const show = (!query || haystack.includes(query)) && (!status.value || row.dataset.status === status.value);
        row.hidden = !show;
        if (show) visible++;
        body.append(row);
      }
      count.textContent = `Показано ${visible} из ${rows.length}`;
      empty.hidden = visible !== 0 || rows.length === 0;
    }
    function reset() {search.value='';status.value='';order.value='default';refresh();search.focus();}
    search.addEventListener('input',refresh);
    status.addEventListener('change',refresh);
    order.addEventListener('change',refresh);
    registry.querySelector('#ui-reset').addEventListener('click',reset);
    registry.querySelector('[data-reset-filters]').addEventListener('click',reset);
    registry.querySelector('[data-registry-tools]').hidden = false;
    refresh();
  }
  const stages = {'Черновик':0,'На согласовании':1,'На доработке':1,'На утверждении':2,'Утверждена':3,'В исполнении':3,'Исполнена':4,'Закрыта':5};
  document.querySelectorAll('.ui-stage').forEach(stage => {
    const status = stage.dataset.stage;
    const active = stages[status];
    if (active === undefined) {stage.classList.add('stage-stopped');return;}
    stage.querySelectorAll('li').forEach((li,i) => {
      if (i < active) li.classList.add('done');
      else if (i === active) {li.classList.add('current');li.setAttribute('aria-current','step');}
    });
    if (status === 'На доработке') stage.classList.add('stage-return');
  });
  const toggle = document.querySelector('[data-password-toggle]');
  if (toggle) {
    const input = document.getElementById(toggle.getAttribute('aria-controls'));
    if (input) { toggle.hidden = false; toggle.addEventListener('click', () => {
      const show = input.type === 'password';input.type = show ? 'text' : 'password';
      toggle.textContent = show ? 'Скрыть' : 'Показать';toggle.setAttribute('aria-pressed',String(show));
    }); }
  }
})();
/* v2: progressive enhancement of real Django POST forms. */
(() => {
  'use strict';
  for (const form of document.querySelectorAll('[data-review-form]')) {
    const comment = form.querySelector('[name="comment"]');
    const hint = form.querySelector('[data-decision-hint]');
    form.addEventListener('submit', event => {
      const action = event.submitter?.value;
      if (['return','reject'].includes(action) && !comment.value.trim()) {
        event.preventDefault();
        hint.textContent = 'Укажите причину, чтобы инициатор понял решение.';
        comment.setAttribute('aria-invalid','true'); comment.focus(); return;
      }
      if (action === 'reject' && !window.confirm('Отклонить эту позицию? Действие будет сохранено в истории.')) event.preventDefault();
    });
    comment.addEventListener('input', () => {comment.removeAttribute('aria-invalid');hint.textContent='';});
  }
  for (const form of document.querySelectorAll('[data-actual-form]')) {
    const fields = [...form.querySelectorAll('[data-plan]')];
    const cost = form.querySelector('[data-plan-cost]');
    const reason = form.querySelector('[name="deviation_reason"]');
    const message = form.querySelector('[data-deviation-status]');
    const fill = form.querySelector('[data-fill-plan]');
    function update() {
      const known = field => field.value !== '' && Number.isFinite(Number(field.value));
      const quantityDiff = fields.some(f => known(f) && f.dataset.plan !== '' && Number(f.value) !== Number(f.dataset.plan));
      const costDiff = known(cost) && cost.dataset.planCost !== '' && Number(cost.value) !== Number(cost.dataset.planCost);
      const diff = quantityDiff || costDiff;
      const complete = fields.every(known);
      reason.required = diff;
      message.hidden = !complete && !diff;
      message.classList.toggle('ui-warn',diff);
      message.textContent = diff ? 'Есть отклонение от утверждённого плана. Объясните причину ниже.' : 'Введённые объёмы совпадают с планом. Фактическая стоимость учитывается, если указана.';
    }
    if (fields.every(f=>f.dataset.plan !== '')) {
      fill.hidden=false;
      fill.addEventListener('click',()=> {for (const field of fields) field.value=field.dataset.plan;update();});
    }
    form.addEventListener('input',update);update();
  }
})();
