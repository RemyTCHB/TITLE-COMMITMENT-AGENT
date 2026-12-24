/* TCHB App Kit: glass interactions (docs/GLASS-UI.md). No dependencies. Load once, after the page's own scripts or before.
   It upgrades controls where they are: a <select> stays the same element with the same value and events, so existing code,
   forms and frameworks such as React keep working. If the browser is too old, the browser's own controls stay. */
(() => {
  if (window.Glass || !('popover' in HTMLElement.prototype)) return;
  const D = document, SEL = '.g-select, .glass select:not([data-native], [multiple], [size])', TIP = '.glass [title], [data-tip]';
  const host = el => el?.closest?.('dialog') || D.body;
  const make = (tag, cls, attrs = {}) => { const e = D.createElement(tag); e.className = cls; for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };

  /* put a floating panel by its button: below, or above when there's more room, and never off the screen */
  function place(p, a, end) {
    const r = a.getBoundingClientRect(); p.style.minWidth = r.width + 'px'; p.style.maxHeight = 'none';
    const h = p.offsetHeight, below = innerHeight - r.bottom - 18, above = r.top - 18, up = h > below && above > below;
    p.style.maxHeight = Math.max(120, Math.min(380, up ? above : below)) + 'px';
    p.style.left = Math.max(10, Math.min(innerWidth - p.offsetWidth - 10, end ? r.right - p.offsetWidth : r.left)) + 'px';
    p.style.top = (up ? r.top - 8 - p.offsetHeight : r.bottom + 8) + 'px'; p.toggleAttribute('data-up', up);
  }

  /* ---- dropdowns: the real <select> stays; only its list is ours. Focus stays on the select. ---- */
  let open = null, uid = 0;
  const setValue = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'selectedIndex').set;
  function shut() {
    if (!open) return; const { s, p } = open; open = null; p.remove(); s.removeAttribute('data-open'); s.setAttribute('aria-expanded', 'false'); s.removeAttribute('aria-activedescendant');
  }
  function mark(i) {
    const { s, p } = open; p.querySelector('[data-on]')?.removeAttribute('data-on'); const o = p.querySelector(`[data-i="${i}"]`); if (!o) return;
    o.setAttribute('data-on', ''); o.scrollIntoView({ block: 'nearest' }); s.setAttribute('aria-activedescendant', o.id); open.i = i;
  }
  function show(s) {
    if (s.disabled) return; if (open?.s === s) return shut(); shut(); closeMenus(); tipOff();
    const id = 'g-list-' + ++uid, p = make('div', 'g-pop', { popover: 'manual', role: 'listbox', id }); let group = null;
    [...s.options].forEach((o, i) => {
      if (o.hidden) return; const g = o.parentElement.tagName === 'OPTGROUP' ? o.parentElement : null;
      if (g !== group) { group = g; if (g) { const h = make('h4', ''); h.textContent = g.label; p.append(h); } }
      const b = make('div', '', { role: 'option', id: `${id}-${i}`, 'data-i': i, 'aria-selected': o.selected }); b.textContent = o.label || ' ';
      if (o.disabled || g?.disabled) b.setAttribute('aria-disabled', 'true'); p.append(b);
    });
    // the list belongs to the select, so clicks in it never look like clicks outside the app's own window
    ['pointerdown', 'mousedown', 'mouseup', 'click', 'touchstart', 'touchend'].forEach(k => p.addEventListener(k, e => e.stopPropagation()));
    p.addEventListener('mousedown', e => e.preventDefault());
    p.addEventListener('click', e => { const o = e.target.closest('[data-i]'); if (o && o.getAttribute('aria-disabled') !== 'true') pick(+o.dataset.i); });
    p.addEventListener('pointermove', e => { const o = e.target.closest('[data-i]'); if (o && open?.i !== +o.dataset.i) mark(+o.dataset.i); });
    host(s).append(p); p.showPopover(); s.focus({ preventScroll: true }); s.setAttribute('data-open', ''); s.setAttribute('aria-expanded', 'true'); s.setAttribute('aria-controls', id);
    open = { s, p, i: s.selectedIndex }; place(p, s); mark(s.selectedIndex);
  }
  function pick(i) {
    const { s } = open, change = i !== s.selectedIndex; shut(); s.focus({ preventScroll: true }); if (!change) return;
    setValue.call(s, i); s.dispatchEvent(new Event('input', { bubbles: true })); s.dispatchEvent(new Event('change', { bubbles: true }));
  }
  const step = (d, from = open.i) => { const o = open.s.options; let i = from + d; while (o[i] && (o[i].disabled || o[i].hidden || o[i].parentElement.disabled)) i += d; if (o[i]) mark(i); };
  let typed = '', typeT;
  function jump(ch) {
    clearTimeout(typeT); typeT = setTimeout(() => typed = '', 700); typed += ch.toLowerCase(); const o = [...open.s.options], n = o.length, one = typed.length === 1;
    for (let k = one ? 1 : 0; k <= n; k++) { const i = (open.i + k + n) % n; if (!o[i].disabled && !o[i].hidden && o[i].label.trim().toLowerCase().startsWith(typed)) return mark(i); }
  }
  let touch = null;
  D.addEventListener('mousedown', e => { const s = e.target.closest?.(SEL); if (s && e.button === 0) { e.preventDefault(); show(s); } }, true);
  D.addEventListener('touchstart', e => { const s = e.target.closest?.(SEL), t = e.touches[0]; touch = s ? { s, x: t.clientX, y: t.clientY } : null; }, { capture: true, passive: true });
  D.addEventListener('touchend', e => { const t = e.changedTouches[0]; if (touch && Math.hypot(t.clientX - touch.x, t.clientY - touch.y) < 10) { e.preventDefault(); show(touch.s); } touch = null; }, { capture: true, passive: false });
  D.addEventListener('pointerdown', e => { if (open && !open.p.contains(e.target) && e.target !== open.s) shut(); D.querySelectorAll('.g-menu[open]').forEach(m => { if (!m.contains(e.target)) m.open = false; }); }, true);
  D.addEventListener('keydown', e => {
    const stop = () => { e.preventDefault(); e.stopPropagation(); };
    if (open) {
      const n = open.s.options.length, k = e.key;
      if (k === 'Escape') { stop(); return shut(); } if (k === 'Tab') return shut(); if (k === 'Enter' || (k === ' ' && !typed)) { stop(); const o = open.s.options[open.i]; return o && !o.disabled ? pick(open.i) : shut(); }
      if (k === 'ArrowDown') { stop(); return step(1); } if (k === 'ArrowUp') { stop(); return step(-1); } if (k === 'Home') { stop(); return step(1, -1); } if (k === 'End') { stop(); return step(-1, n); }
      if (k.length === 1 && !e.ctrlKey && !e.metaKey) { stop(); jump(k); } return;
    }
    const s = e.target.closest?.(SEL); if (s && ['Enter', ' ', 'ArrowDown', 'ArrowUp', 'F4'].includes(e.key)) { stop(); return show(s); }
    const m = e.target.closest?.('.g-menu[open]'); if (m) {
      if (e.key === 'Escape') { stop(); m.open = false; return m.querySelector('summary').focus(); }
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { const f = [...m.querySelectorAll('.g-pop :is(a, button, input):not(:disabled)')], i = f.indexOf(D.activeElement); if (f.length) { stop(); f[(i + (e.key === 'ArrowDown' ? 1 : i < 0 ? 0 : -1) + f.length) % f.length].focus(); } }
    }
  }, true);
  D.addEventListener('blur', e => { if (open && e.target === open.s) setTimeout(() => { if (open && D.activeElement !== open.s) shut(); }, 0); }, true);

  /* ---- menus: <details class="g-menu"><summary>…</summary><div class="g-pop" popover="manual">…</div></details> ---- */
  const panel = m => m.querySelector('.g-pop'), closeMenus = keep => D.querySelectorAll('.g-menu[open]').forEach(m => { if (m !== keep) m.open = false; });
  const lay = m => { const p = panel(m); if (!p) return; if (!p.matches(':popover-open')) p.showPopover(); place(p, m.querySelector('summary'), m.hasAttribute('data-end')); };
  D.addEventListener('toggle', e => { const m = e.target; if (!m.matches?.('.g-menu')) return; if (m.open) { closeMenus(m); shut(); lay(m); } else if (panel(m)?.matches(':popover-open')) panel(m).hidePopover(); }, true);
  D.addEventListener('click', e => { if (e.target.closest?.('.g-menu .g-item:not([data-keep])')) closeMenus(); });
  const follow = e => {
    if (open && !(e.target.nodeType === 1 && open.p.contains(e.target))) { const r = open.s.getBoundingClientRect(); if (!open.s.isConnected || r.bottom < 0 || r.top > innerHeight) shut(); else place(open.p, open.s); }
    D.querySelectorAll('.g-menu[open]').forEach(m => { if (!(e.target.nodeType === 1 && panel(m)?.contains(e.target))) lay(m); });
  };
  D.addEventListener('scroll', follow, { capture: true, passive: true }); addEventListener('resize', follow);
  new MutationObserver(() => { if (open && !open.s.isConnected) shut(); }).observe(D.documentElement, { childList: true, subtree: true });

  /* ---- tooltips: any title="" inside .glass. The title is only lifted while the tip shows, then put back. ---- */
  let tip, tipEl = null, tipT;
  function tipOff() { clearTimeout(tipT); if (tipEl) { if (tipEl._gTitle != null && !tipEl.hasAttribute('title')) tipEl.setAttribute('title', tipEl._gTitle); delete tipEl._gTitle; tipEl = null; } if (tip?.matches(':popover-open')) tip.hidePopover(); }
  function tipOn(el, wait) {
    if (tipEl === el) return; tipOff(); tipEl = el; if (el.title) { el._gTitle = el.title; el.removeAttribute('title'); } const text = el.dataset.tip || el._gTitle; if (!text) return;
    tipT = setTimeout(() => { if (!el.isConnected) return tipOff(); tip ||= D.body.appendChild(make('div', 'g-tip', { popover: 'manual', role: 'tooltip' })); if (!tip.isConnected) D.body.append(tip); tip.textContent = text; tip.showPopover();
      const r = el.getBoundingClientRect(), up = r.top > 54; tip.style.left = Math.max(8, Math.min(innerWidth - tip.offsetWidth - 8, r.left + r.width / 2 - tip.offsetWidth / 2)) + 'px'; tip.style.top = (up ? r.top - tip.offsetHeight - 8 : r.bottom + 8) + 'px'; }, wait);
  }
  D.addEventListener('pointerover', e => { if (e.pointerType === 'touch') return; const t = e.target.closest?.(TIP); if (t) tipOn(t, 420); else if (tipEl && !tipEl.contains(e.target)) tipOff(); });
  D.addEventListener('focusin', e => { const t = e.target.closest?.(TIP); if (t && e.target.matches(':focus-visible')) tipOn(t, 200); }); D.addEventListener('focusout', tipOff);
  ['pointerdown', 'keydown'].forEach(k => D.addEventListener(k, tipOff, true)); D.addEventListener('scroll', () => { if (tip?.matches(':popover-open')) tipOff(); }, true);

  /* ---- messages under a field, in place of the browser's bubble ---- */
  function clear(f) { f.classList.remove('g-invalid'); f.removeAttribute('aria-invalid'); const n = f._gErr; if (n) { if (f.getAttribute('aria-describedby') === n.id) f.removeAttribute('aria-describedby'); n.remove(); delete f._gErr; } }
  function invalid(f, text) { clear(f); f.classList.add('g-invalid'); f.setAttribute('aria-invalid', 'true'); const n = make('p', 'g-error', { role: 'alert', id: 'g-err-' + ++uid }); n.textContent = text; f.after(n); f._gErr = n; if (!f.hasAttribute('aria-describedby')) f.setAttribute('aria-describedby', n.id); }
  D.addEventListener('invalid', e => { const f = e.target; if (!f.closest('.glass') || f.closest('[data-native]')) return; e.preventDefault(); invalid(f, f.dataset.error || f.validationMessage); if (f.form?.querySelector(':invalid') === f) f.focus(); }, true);
  ['input', 'change'].forEach(k => D.addEventListener(k, e => { if (e.target._gErr) clear(e.target); }, true));

  /* ---- a short message at the bottom, and a question in place of confirm() ---- */
  let bar, barT;
  function toast(text, { action, onAction, ms = action ? 7000 : 3200 } = {}) {
    if (!bar?.isConnected) bar = D.body.appendChild(make('div', 'g-toast', { popover: 'manual', role: 'status' })); if (bar.matches(':popover-open')) bar.hidePopover();
    const h = action && D.querySelector('dialog:modal'); (h || D.body).append(bar); // a button must sit inside an open window to be clickable
    const t = make('span', ''); t.textContent = text; bar.replaceChildren(t); const off = () => { clearTimeout(barT); if (bar.matches(':popover-open')) bar.hidePopover(); };
    if (action) { const b = make('button', '', { type: 'button' }); b.textContent = action; b.onclick = () => { off(); onAction?.(); }; bar.append(b); }
    bar.showPopover(); clearTimeout(barT); barT = setTimeout(off, ms); return off;
  }
  function confirm({ title, text = '', ok = 'OK', cancel = 'Cancel', danger = false }) {
    return new Promise(done => {
      const id = 'g-win-' + ++uid, w = make('dialog', 'g-window', { 'aria-labelledby': id }), h = make('h2', '', { id }), p = make('p', ''), a = make('div', 'g-actions'), n = make('button', 'g-btn', { type: 'button' }), y = make('button', 'g-btn ' + (danger ? 'g-primary' : 'g-indigo'), { type: 'button' });
      h.textContent = title; p.textContent = text; n.textContent = cancel; y.textContent = ok; a.append(n, y); w.append(h, ...(text ? [p] : []), a); (D.querySelector('dialog:modal') || D.body).append(w);
      let yes = false; y.onclick = () => { yes = true; w.close(); }; n.onclick = () => w.close(); w.addEventListener('click', e => { e.stopPropagation(); if (e.target === w) { const r = w.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) w.close(); } });
      w.addEventListener('close', e => { e.stopPropagation(); w.remove(); done(yes); }); w.showModal(); (danger ? n : y).focus();
    });
  }
  window.Glass = { toast, confirm, invalid, clear, closeAll() { shut(); closeMenus(); tipOff(); } };
})();
