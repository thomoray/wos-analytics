/* Shared client-side sort + filter for the data tables (events, states, chiefs).
 *
 *   <table id="x-table"> with <th data-sort="key" data-type="num|text"> and
 *   <tr data-key="..." data-search="..."> rows.
 *
 *   initSortableTable('x-table', {
 *     defaultKey, defaultDir = 1, unit = 'rows',
 *     status: false,   // also honour a #status-filter <select> (row data-status)
 *     grouped: false,  // each main <tr> may be followed by a <tr class="detail-row">;
 *                      // pairs move together, click a main row to toggle its detail
 *     onFilter,        // extra callback after each filter pass
 *   })  ->  { refilter }   // call refilter() after mutating row data-* attrs
 */
function initSortableTable(tableId, opts = {}) {
  const table = document.getElementById(tableId);
  if (!table) return { refilter() {} };
  const tbody = table.querySelector('tbody');
  const unit = opts.unit || 'rows';
  const grouped = !!opts.grouped;
  const mainSel = grouped ? 'tr:not(.detail-row)' : 'tr';
  const state = { key: opts.defaultKey, dir: opts.defaultDir || 1 };

  const filterEl = document.getElementById('filter');
  const statusEl = opts.status ? document.getElementById('status-filter') : null;
  const countEl = document.getElementById('count-label');

  function applyFilter() {
    const q = (filterEl?.value || '').trim().toLowerCase();
    const status = statusEl?.value || '';
    let visible = 0, total = 0;
    tbody.querySelectorAll(mainSel).forEach(row => {
      total++;
      const ok = (!q || row.dataset.search.includes(q))
              && (!status || row.dataset.status === status);
      row.style.display = ok ? '' : 'none';
      const detail = grouped ? row.nextElementSibling : null;
      if (detail?.classList.contains('detail-row')) detail.style.display = 'none';
      if (ok) visible++;
    });
    if (countEl) countEl.textContent = `${visible} of ${total} ${unit}`;
    opts.onFilter?.();
  }

  function setIndicator() {
    table.querySelectorAll('th .sort-ind').forEach(s => (s.textContent = ''));
    const th = table.querySelector(`th[data-sort="${state.key}"] .sort-ind`);
    if (th) th.textContent = state.dir === 1 ? '▲' : '▼';
  }

  function sortBy(key, type) {
    state.dir = state.key === key ? -state.dir : 1;
    state.key = key;
    const groups = [];
    tbody.querySelectorAll(mainSel).forEach(row => {
      const detail = grouped ? row.nextElementSibling : null;
      groups.push([row, detail?.classList.contains('detail-row') ? detail : null]);
    });
    groups.sort(([a], [b]) => {
      let av = a.dataset[key], bv = b.dataset[key];
      if (type === 'num') { av = Number(av); bv = Number(bv); }
      return av < bv ? -state.dir : av > bv ? state.dir : 0;
    });
    const frag = document.createDocumentFragment();
    groups.forEach(([row, detail]) => { frag.appendChild(row); if (detail) frag.appendChild(detail); });
    tbody.appendChild(frag);
    setIndicator();
  }

  table.querySelectorAll('th[data-sort]').forEach(th =>
    th.addEventListener('click', () => sortBy(th.dataset.sort, th.dataset.type)));

  filterEl?.addEventListener('input', applyFilter);
  statusEl?.addEventListener('change', applyFilter);

  if (grouped) {
    tbody.addEventListener('click', e => {
      const row = e.target.closest(mainSel);
      if (!row || e.target.tagName === 'INPUT' || e.target.tagName === 'A') return;
      const detail = row.nextElementSibling;
      if (detail?.classList.contains('detail-row')) {
        detail.style.display = detail.style.display === 'none' ? '' : 'none';
      }
    });
  }

  setIndicator();
  applyFilter();
  return { refilter: applyFilter };
}
