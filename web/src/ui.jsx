// Shared pieces in the Universal Team Hub's design: icons, header, pill groups, menus, dialogs, notices.
import { createContext } from 'preact';
import { createPortal } from 'preact/compat';
import { useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from 'preact/hooks';

// ---------------------------------------------------------------- icons (the hub's line icons)
const P = {
  sun: 'M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41',
  moon: 'M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z',
  chevron: 'm6 9 6 6 6-6', back: 'm15 18-6-6 6-6', right: 'm9 18 6-6-6-6', check: 'M20 6 9 17l-5-5',
  calendar: 'M8 2v4M16 2v4M3 10h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z',
  note: 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M16 13H8M16 17H8M10 9H8',
  download: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3', plus: 'M5 12h14M12 5v14', minus: 'M5 12h14',
  refresh: 'M3 12a9 9 0 0 1 15-6.7L21 8M21 3v5h-5M21 12a9 9 0 0 1-15 6.7L3 16M3 21v-5h5',
  upload: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12',
  search: 'm21 21-4.3-4.3M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14Z', settings:
    'M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z',
  file: 'M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5L14.5 2zM14 2v6h6',
  flag: 'M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1zM4 22v-7',
  users: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75',
  camera: 'M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3zM12 16a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z',
  x: 'M18 6 6 18M6 6l12 12', out: 'M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9',
  sheet: 'M3 3h18v18H3zM3 9h18M3 15h18M9 3v18', book: 'M4 19.5A2.5 2.5 0 0 1 6.5 17H20V2H6.5A2.5 2.5 0 0 0 4 4.5v15zM20 17v5H6.5a2.5 2.5 0 0 1 0-5',
  cap: 'M22 10 12 5 2 10l10 5 10-5zM6 12v5c3 3 9 3 12 0v-5', folder: 'M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.93a2 2 0 0 1-1.66-.9l-.82-1.2A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z',
  move: 'M7 4 3 8l4 4M3 8h14M17 20l4-4-4-4M21 16H7',
  lien: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10ZM9 12h6',
  online: 'M12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM16.24 7.76a6 6 0 0 1 0 8.49M7.76 16.24a6 6 0 0 1 0-8.49M19.07 4.93a10 10 0 0 1 0 14.14M4.93 19.07a10 10 0 0 1 0-14.14',
  help: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20ZM9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3M12 17h.01',
  alert: 'M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0zM12 9v4M12 17h.01',
};
export function Icon({ name, size = 16, stroke = 2 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width={stroke}
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" style="flex:none">
      {name === 'sun' && <circle cx="12" cy="12" r="4" />}
      <path d={P[name]} />
    </svg>
  );
}

export const Spinner = () => <span class="spin" aria-hidden="true" />;

// ---------------------------------------------------------------- glass controls (docs/GLASS-UI.md)
// A screen moved to the glass controls wraps itself in <GlassScreen>: inside it the shared pieces below (pill groups,
// menus, the date picker, windows) take the kit's look (web/src/kit/glass.css), and plain fields, checkboxes and
// title tips change on their own. The header stays as it is.
export const GlassCtx = createContext(false);
export function GlassScreen({ children }) {
  return <GlassCtx.Provider value={true}><div class="glass" style="display:contents">{children}</div></GlassCtx.Provider>;
}

// ---------------------------------------------------------------- pill groups
export function Seg({ options, value, onChange, label, cls = '' }) {
  const glass = useContext(GlassCtx);
  return (
    <div class={`${glass ? 'g-tabs' : 'seg'} ${cls}`} role="group" aria-label={label}>
      {options.map(o => (
        <button key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)}
          title={o.title} aria-label={o.label ? undefined : o.title}>
          {o.icon && <Icon name={o.icon} />}
          {o.label && <span class={o.hideOnPhone ? 'lbl' : ''}>{o.label}</span>}
          {o.n !== undefined && <span class="n">{o.n}</span>}
        </button>
      ))}
    </div>
  );
}

// Rows that scroll sideways fade over 28px at whichever edge has more to show (the hub's header standard, section 2).
export function updateFades() {
  document.querySelectorAll('.seg, .fade-x').forEach(el => {
    const more = el.scrollWidth > el.clientWidth + 1;
    const f = !more ? '' : `${el.scrollLeft > 2 ? 'l' : ''}${el.scrollLeft + el.clientWidth < el.scrollWidth - 2 ? 'r' : ''}`;
    if ((el.dataset.fade || '') !== f) el.dataset.fade = f;
  });
}

// A page's title: centred, no eyebrow or lede (a note only where it says something the person must know).
export function PageTitle({ children, note }) {
  return (
    <section class="page-title">
      <h1 class="title">{children}</h1>
      {note && <p class="title-note">{note}</p>}
    </section>
  );
}

// The tabs line: pins under the header while scrolling, with a glass card behind it once pinned.
export function PinLine({ children, cls = '' }) {
  const box = useRef(null);
  const [stuck, setStuck] = useState(false);
  useEffect(() => {
    const check = () => {
      const el = box.current; if (!el) return;
      const top = parseFloat(getComputedStyle(el).top) || 0;
      setStuck(window.scrollY > 0 && el.getBoundingClientRect().top <= top + 1);
    };
    check();
    window.addEventListener('scroll', check, { passive: true });
    window.addEventListener('resize', check);
    return () => { window.removeEventListener('scroll', check); window.removeEventListener('resize', check); };
  }, []);
  return <div ref={box} class={`pin-line ${stuck ? 'stuck' : ''} ${cls}`}>{children}</div>;
}

// The standard's ring and bar (TC Checklist's look): red while in progress, green at 100%.
export function Ring({ pct, cls = '' }) {
  return (
    <span class={`ring ${pct >= 100 ? 'full' : ''} ${cls}`} style={{ '--p': `${pct}%` }} aria-hidden="true">
      <b>{pct}%</b>
    </span>
  );
}

export function Bar({ done, total, what }) {
  const pct = total ? (100 * done) / total : 0;
  return (
    <span class="bar-block">
      <span class={`bar ${pct >= 100 ? 'full' : ''}`}><i style={{ width: `${pct}%` }} /></span>
      <span class="bar-n">{done} of {total} {what}</span>
    </span>
  );
}

export function Stat({ value, label, cls = '' }) {
  return <span class="lstat"><b class={cls}>{value}</b><span>{label}</span></span>;
}

// ---------------------------------------------------------------- menus anchored to a button
export function useMenu() {
  const [at, setAt] = useState(null);
  const open = useCallback(e => {
    const r = e.currentTarget.getBoundingClientRect();
    const below = r.bottom + 6, right = window.innerWidth - r.right;
    setAt(r.left > window.innerWidth / 2 ? { top: below, right } : { top: below, left: r.left });
  }, []);
  return { at, open, close: () => setAt(null) };
}

export function Menu({ menu, children, label, cls = '', keepOpen = false }) {
  const glass = useContext(GlassCtx);
  const box = useRef(null);
  useLayoutEffect(() => {  // keep it on screen
    const el = box.current;
    if (!el || !menu.at) return;
    if (glass && el.showPopover && !el.matches(':popover-open')) el.showPopover();  // the top layer, above windows
    const r = el.getBoundingClientRect();
    if (r.bottom > window.innerHeight - 8) el.style.top = Math.max(8, menu.at.top - r.height - 48) + 'px';
  }, [menu.at]);
  useEffect(() => {
    if (!menu.at) return;
    const key = e => e.key === 'Escape' && menu.close();
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [menu.at]);
  if (!menu.at) return null;
  return createPortal(  // on the page body, above the pinned header
    <>
      <div class="scrim" onClick={menu.close} />
      <div class={`menu ${glass ? 'g-pop glass' : ''} ${cls}`} ref={box} role={keepOpen ? 'dialog' : 'menu'}
        aria-label={label} style={menu.at} popover={glass ? 'manual' : undefined}
        onClick={keepOpen ? undefined : menu.close}>{children}</div>
    </>, document.body);
}

// ---------------------------------------------------------------- the hub's due date picker
// A month calendar in a menu, as in the Universal Team Hub: today ringed, the chosen day filled, Remove and Set.
// Days only (the title items have a due day, not a time). value and onSet use YYYY-MM-DD; '' removes it.
const WEEK = ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'];
const pad = n => String(n).padStart(2, '0');
const isoOf = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
// A due date picker as in the Universal Team Hub: a month calendar and, with time, hour and minute steppers (Eastern,
// 5-minute steps, 5:00 PM until one is picked). onSet(day, time): '' and '' for Remove; time is 'HH:MM' or ''.
export const timeText = hhmm => {
  if (!hhmm) return '';
  const [h, m] = hhmm.split(':').map(Number);
  return `${(h + 11) % 12 + 1}:${pad(m)} ${h < 12 ? 'AM' : 'PM'}`;
};

export function DatePicker({ menu, value, time, onSet, label = 'Due Date', title = '', setText = 'Set Due Date' }) {
  const glass = useContext(GlassCtx);
  const withTime = time !== undefined;
  const start = value ? new Date(`${value}T12:00`) : new Date();
  const [view, setView] = useState({ y: start.getFullYear(), m: start.getMonth() });
  const [pick, setPick] = useState(value || '');
  const [hm, setHm] = useState([17, 0]);
  useEffect(() => {  // each time it opens: the saved day and time, and its month
    if (!menu.at) return;
    const d = value ? new Date(`${value}T12:00`) : new Date();
    setView({ y: d.getFullYear(), m: d.getMonth() }); setPick(value || '');
    setHm(time ? time.split(':').map(Number) : [17, 0]);
  }, [menu.at]);
  const today = isoOf(new Date());
  const first = new Date(view.y, view.m, 1).getDay(), days = new Date(view.y, view.m + 1, 0).getDate();
  const cells = [...Array(first).fill(0), ...Array.from({ length: days }, (_, i) => i + 1)];
  const shift = n => setView(v => { const m = v.m + n; return { y: v.y + Math.floor(m / 12), m: ((m % 12) + 12) % 12 }; });
  const hhmm = `${pad(hm[0])}:${pad(hm[1])}`;
  const done = (v, t) => { menu.close(); onSet(v, t); };
  const step = (i, n) => setHm(([h, m]) => i === 0 ? [(h + n + 24) % 24, m]
    : [h, n > 0 ? (Math.floor(m / 5) * 5 + 5) % 60 : (Math.ceil(m / 5) * 5 + 55) % 60]);
  const month = new Date(view.y, view.m, 1).toLocaleString('en-US', { month: 'long', year: 'numeric' });
  const summary = pick ? new Date(`${pick}T12:00`).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' }) : '';
  const stepper = (i, name, val) => (
    <div class="dp-step" role="group" aria-label={name}>
      <button type="button" class="dp-round" aria-label={`Earlier ${name.toLowerCase()}`} onClick={() => step(i, -1)}><Icon name="minus" size={16} stroke={2.5} /></button>
      <b>{pad(val)}</b>
      <button type="button" class="dp-round" aria-label={`Later ${name.toLowerCase()}`} onClick={() => step(i, 1)}><Icon name="plus" size={16} stroke={2.5} /></button>
    </div>);
  return (
    <Menu menu={menu} label={label} cls="dp-menu" keepOpen>
      <div class="dp-title"><b>{label}</b>{title && <span>{title}</span>}</div>
      <div class="dp-nav">
        <button type="button" class="dp-round" aria-label="Previous month" onClick={() => shift(-1)}><Icon name="back" stroke={2.5} /></button>
        <span>{month}</span>
        <button type="button" class="dp-round" aria-label="Next month" onClick={() => shift(1)}><Icon name="right" stroke={2.5} /></button>
      </div>
      <div class="dp-grid">
        {WEEK.map(w => <span key={w} class="dp-week">{w}</span>)}
        {cells.map((d, i) => {
          if (!d) return <span key={`b${i}`} />;
          const v = `${view.y}-${pad(view.m + 1)}-${pad(d)}`;
          return (
            <button key={v} type="button" class={`dp-day ${v === pick ? 'on' : ''} ${v === today ? 'today' : ''} ${v < today ? 'past' : ''}`}
              aria-label={v} aria-pressed={v === pick} onClick={() => setPick(v)}>{d}</button>);
        })}
      </div>
      {withTime && (
        <div class="dp-time">
          <div class="dp-clock">{stepper(0, 'Hour', hm[0])}<b>:</b>{stepper(1, 'Minutes', hm[1])}</div>
          <span>{timeText(hhmm)} ET</span>
        </div>)}
      <div class="dp-summary">{pick ? `${label.replace(' Date', '')} ${summary}${withTime ? `, ${timeText(hhmm)} ET` : ''}` : 'Pick a day on the calendar.'}</div>
      {glass ? <div class="g-actions">
        {value && <button type="button" class="g-btn g-sm" onClick={() => done('', '')}>Remove</button>}
        <button type="button" class="g-btn g-primary g-sm" style="flex:1" disabled={!pick}
          onClick={() => done(pick, withTime ? hhmm : '')}>{setText}</button>
      </div> : <div class="dp-actions">
        {value && <button type="button" class="dp-remove" onClick={() => done('', '')}>Remove</button>}
        <button type="button" class="dp-set" disabled={!pick} onClick={() => done(pick, withTime ? hhmm : '')}>{setText}</button>
      </div>}
    </Menu>
  );
}

// ---------------------------------------------------------------- dialogs
export function Modal(props) {
  return useContext(GlassCtx) ? <GlassWindow {...props} /> : <PlainModal {...props} />;
}

// The kit's window: a real <dialog> opened with showModal(), so Escape, focus and the backdrop work as in the kit.
function GlassWindow({ title, children, onClose, wide }) {
  const box = useRef(null);
  const close = useRef(onClose);
  close.current = onClose;
  useLayoutEffect(() => {
    const d = box.current;
    d.showModal();
    return () => d.open && d.close();
  }, []);
  const outside = e => {  // a click on the backdrop, not on the window's own padding
    if (e.target !== e.currentTarget) return;
    const r = e.currentTarget.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) close.current();
  };
  return createPortal(
    <dialog ref={box} class={`g-window glass win ${wide ? 'wide' : ''}`} aria-label={title}
      onCancel={e => { e.preventDefault(); close.current(); }} onClick={outside}>
      <h2>{title}</h2>
      {children}
    </dialog>, document.body);
}

function PlainModal({ title, children, onClose, wide }) {
  useEffect(() => {
    const key = e => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [onClose]);
  return createPortal(  // on the page body, above the pinned header
    <div class="modal-scrim" onClick={e => e.target === e.currentTarget && onClose()}>
      <div class="modal" role="dialog" aria-modal="true" aria-label={title} style={wide ? 'max-width:760px' : ''}>
        <h2>{title}</h2>
        {children}
      </div>
    </div>, document.body);
}

// ---------------------------------------------------------------- toasts
const ToastCtx = createContext(() => {});
export function ToastHost({ children }) {
  const [toast, setToast] = useState(null);
  const show = useCallback((text, err = false) => {
    // confirmations are the kit's glass message (docs/GLASS-UI.md); errors keep the red one, as before
    if (!err && window.Glass) return window.Glass.toast(text);
    setToast({ text, err, id: Date.now() });
  }, []);
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), toast.err ? 6000 : 3000);
    return () => clearTimeout(t);
  }, [toast]);
  return (
    <ToastCtx.Provider value={show}>
      {children}
      {toast && <div class={`toast ${toast.err ? 'err' : ''}`} role="status">{toast.text}</div>}
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);

// ---------------------------------------------------------------- formatting
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export function fmtDate(iso, year = true) {
  if (!iso) return '';
  const [y, m, d] = String(iso).slice(0, 10).split('-').map(Number);
  return `${MONTHS[m - 1]} ${d}${year ? ', ' + y : ''}`;
}
export function daysUntil(iso) {
  if (!iso) return null;
  const [y, m, d] = String(iso).slice(0, 10).split('-').map(Number);
  const today = new Date(); today.setHours(0, 0, 0, 0);
  return Math.round((new Date(y, m - 1, d) - today) / 86400000);
}
export const money = v => (v == null ? '' : '$' + Number(v).toLocaleString('en-US', { maximumFractionDigits: 2 }));
export const when = ts => {
  const d = ts?.toDate ? ts.toDate() : ts ? new Date(ts) : null;
  return d ? d.toLocaleString('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' }) : '';
};
export const initials = s => (s || '').split(/[\s@.]/).filter(Boolean).slice(0, 2).map(w => w[0].toUpperCase()).join('');
