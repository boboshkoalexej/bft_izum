const status = document.querySelector('[data-health]');
if (status) fetch(status.dataset.health, {cache:'no-store'}).then(async response => {
  const result = await response.json();
  const ok = response.ok && result.engine === 'mysql';
  status.textContent = ok ? 'MySQL доступна' : 'Нет подключения';
  status.dataset.state = ok ? 'ok' : 'error';
}).catch(() => {status.textContent = 'Нет подключения'; status.dataset.state = 'error';});
