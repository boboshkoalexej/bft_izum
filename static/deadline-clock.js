(() => {
  const cells = document.querySelectorAll('[data-due]');
  function render() {
    for (const cell of cells) {
      const ms = Number(cell.dataset.due) * 1000 - Date.now();
      const minutes = Math.ceil(Math.abs(ms) / 60000);
      cell.textContent = (ms > 0 ? 'Осталось ' : 'Просрочено на ') +
        Math.floor(minutes / 60) + ' ч ' + minutes % 60 + ' мин';
    }
  }
  render();
  if (cells.length) setInterval(render, 15000);
})();
