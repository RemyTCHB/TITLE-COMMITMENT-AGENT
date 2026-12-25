// Team (Managers only, from the account menu): who's on it, with roles, departments and photos, as in the Universal
// Team Hub's Team Members.
// Managers are the admins (they approve lessons and change settings); everyone in TC is in the TC list.
// Owner 2026-11-13: once the Team Hub is connected (me.team_from_hub) the team follows the hub and this only shows it,
// with Login As User. Owner 2026-12-15: it changes only when the hub's Team Members change (the hub tells the engine,
// POST /v1/hub/team) or when the owner presses Refresh From Hub; no timed reads. It is the hub's Team Members dialog
// exactly (Managers, Admins, each department, No Department; role, department, the departments each person sees and
// Dept View), read-only, without the hub's company chips; only the owner sees when it was last refreshed and by whom. An Admin has a Manager's
// powers here and may Login As Team Leaders and Members. Without the hub (local work) it is edited here and saved
// through the engine (PUT /v1/team).
import { useEffect, useState } from 'preact/hooks';
import { api } from '../api.js';
import { signInWithToken } from '../firebase.js';
import { go } from '../router.js';
import { useDeals, useSettings } from '../data.js';
import { Icon, Menu, Modal, Spinner, initials, useMenu, useToast } from '../ui.jsx';

const ROLE = { manager: 'Manager', lead: 'Team Leader', member: 'Member' };
const HUB_ROLE = { manager: 'Manager', admin: 'Admin', lead: 'Team Leader', member: 'Member' };
const HUB_DEPTS = ['TC', 'DISPO', 'ACQ', 'OPS', 'FUS'];
const boss = p => p.role === 'manager' || p.role === 'admin';
// The same team? (Firestore hands fields back in its own order, so compare the values.)
const key = t => JSON.stringify((t || []).map(p => [p.name, p.email, p.role, p.dept || '', p.photo || '', p.sees || [], !!p.deptView]));
const DEPT = { TC: 'TC', '': 'No Department' };

// A photo, centre-cropped to a small square JPEG (as the hub does), kept as a data: URL with the team.
export function squarePhoto(file, size = 160) {
  return new Promise((res, rej) => {
    const img = new Image(), url = URL.createObjectURL(file);
    img.onload = () => {
      const c = document.createElement('canvas'), m = Math.min(img.width, img.height);
      c.width = c.height = size;
      c.getContext('2d').drawImage(img, (img.width - m) / 2, (img.height - m) / 2, m, m, 0, 0, size, size);
      URL.revokeObjectURL(url); res(c.toDataURL('image/jpeg', 0.82));
    };
    img.onerror = () => { URL.revokeObjectURL(url); rej(new Error('That file is not a photo this browser can open.')); };
    img.src = url;
  });
}

export function Avatar({ person, size = 40 }) {
  return (
    <span class="team-avatar" style={{ width: size, height: size, fontSize: size > 30 ? 13 : 11 }}>
      {initials(person?.name || person?.email || '?')}
      {person?.photo && <img src={person.photo} alt="" />}
    </span>
  );
}

function Pick({ value, options, onChange, label, disabled }) {
  const menu = useMenu();
  return (
    <>
      <button type="button" class="pill-pick glass" aria-label={label} aria-haspopup="listbox" disabled={disabled}
        onClick={menu.open}>{options[value]}<Icon name="chevron" size={14} stroke={2.5} /></button>
      <Menu menu={menu} label={label}>
        {Object.entries(options).map(([k, text]) => (
          <button key={k} role="menuitemradio" aria-selected={k === value} onClick={() => onChange(k)}>{text}</button>))}
      </Menu>
    </>
  );
}

function Row({ p, admin, onEdit, onRemove, onLoginAs }) {
  const toast = useToast();
  const photo = async e => {
    const file = e.currentTarget.files[0]; e.currentTarget.value = '';
    if (!file) return;
    try { onEdit({ photo: await squarePhoto(file) }); toast('Photo added. Save Changes to keep it.'); }
    catch (err) { toast(err.message, true); }
  };
  return (
    <div class="team-row">
      <div class="team-who">
        {admin ? (
          <label class="team-photo" title={p.photo ? 'Change the photo' : 'Add a photo'}>
            <Avatar person={p} />
            <span class="cam" aria-hidden="true"><Icon name="camera" size={9} stroke={2.5} /></span>
            <input type="file" accept="image/*" class="sr" onChange={photo} aria-label={`Photo for ${p.name}`} />
          </label>) : <Avatar person={p} />}
        <div class="team-name">
          {admin ? <input class="name-edit" value={p.name} aria-label="Name"
            onChange={e => onEdit({ name: e.currentTarget.value })} /> : <b>{p.name}</b>}
          <span>{p.email}</span>
        </div>
      </div>
      {admin ? <>
        <Pick label="Role" value={p.role} options={ROLE}
          onChange={role => onEdit({ role, dept: role === 'manager' ? '' : p.dept || 'TC' })} />
        {p.role !== 'manager' && <Pick label="Department" value={p.dept || ''} options={DEPT}
          onChange={dept => onEdit({ dept })} />}
      </> : <span class="team-tags">
        <span class="chip">{ROLE[p.role]}</span>{p.role !== 'manager' && <span class="chip">{DEPT[p.dept || '']}</span>}
      </span>}
      {onLoginAs && <button type="button" class="g-btn g-pill g-sm team-login" title={`See the app as ${p.name} sees it`}
        onClick={onLoginAs}><Icon name="users" /> Login As User</button>}
      {admin && <button type="button" class="team-remove" title="Remove from the team" aria-label={`Remove ${p.name}`}
        onClick={onRemove}><Icon name="x" /></button>}
    </div>
  );
}

// One person as the hub's Team Members shows them, read-only (the hub is where they change).
const Chevron = () => <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"
  stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6" /></svg>;
function HubRow({ p, onLoginAs }) {
  return (
    <div class="tm-row">
      <div class="tm-who">
        <span class="tm-av">{initials(p.name || p.email)}{p.photo && <img src={p.photo} alt="" />}</span>
        <div class="tm-id">
          <span class="tm-name">{p.name}</span>
          <span class="tm-mail">{p.email}</span>
          {onLoginAs && <button type="button" class="tm-login" title="Sign in as this person to see and work in the app from their view"
            onClick={onLoginAs}><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"
              stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4M10 17l5-5-5-5M15 12H3" /></svg>Login As User</button>}
        </div>
      </div>
      <span class="tm-pick" aria-label="Role"><span>{HUB_ROLE[p.role] || 'Member'}</span><Chevron /></span>
      {!boss(p) && <>
        <span class="tm-pick" aria-label="Main department"><span>{p.dept || 'No Dept'}</span><Chevron /></span>
        <span class="tm-sees" role="group" aria-label="Departments they see in Team" title="Departments they see in Team">
          <span>Sees</span>{HUB_DEPTS.map(d => <span key={d} class={`tm-chip${(p.sees || []).includes(d) ? ' on' : ''}`}>{d}</span>)}</span>
        <span class="tm-dv" role="switch" aria-checked={!!p.deptView} aria-disabled="true"
          title="Show their departments' tasks in Team, as well as their own"><span class={`tm-track${p.deptView ? ' on' : ''}`} />Dept View</span>
      </>}
    </div>
  );
}

// "Tue 12/15/2026 9:12 AM EST", in Eastern time.
const ET = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', weekday: 'short', month: '2-digit', day: '2-digit',
  year: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short' });
export const whenEt = v => { const d = new Date(v); if (isNaN(d)) return '';
  const o = Object.fromEntries(ET.formatToParts(d).map(x => [x.type, x.value]));
  return `${o.weekday} ${o.month}/${o.day}/${o.year} ${o.hour}:${o.minute} ${o.dayPeriod} ${o.timeZoneName}`; };

// Move Deals To Another TC (Managers; owner 2026-12-13): each deal keeps its TC's name as text, so when someone's
// name changes (the team follows the hub) or they hand their deals over, their deals move to someone on the team here.
function MoveDeals({ team, tcs }) {
  const toast = useToast();
  const { deals } = useDeals();
  const people = [...new Set([...(tcs || []), ...team.map(p => p.name)])].filter(Boolean);
  const counts = {};
  for (const d of deals || []) { const tc = (d.tc || '').trim(); if (tc) counts[tc] = (counts[tc] || 0) + 1; }
  const onTeam = n => people.some(p => p.toLowerCase() === n.toLowerCase());
  const names = Object.keys(counts).sort((a, b) => onTeam(a) - onTeam(b) || a.localeCompare(b));
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const old = from || names.find(n => !onTeam(n)) || names[0] || '';
  const nu = to || people.find(p => p.toLowerCase() !== old.toLowerCase()) || '';
  if (!deals || !names.length) return null;
  const move = async () => {
    setBusy(true);
    try {
      const r = await api.reassignTc(old, nu);
      toast(`${r.deals} deal${r.deals === 1 ? '' : 's'} moved from ${old} to ${nu}.`);
      setAsking(false); setFrom(''); setTo('');
    } catch (e) { toast(e.message, true); } finally { setBusy(false); }
  };
  return (
    <section class="card" style="padding:20px 24px;display:flex;flex-direction:column;gap:12px">
      <h2 style="font-size:18px">Move Deals To Another TC</h2>
      <span class="row-sub">Each deal keeps its TC's name. When someone's name changes, or they hand their deals over,
        move their deals to someone on the team. Names not on the team are listed first.</span>
      <div class="move-deals">
        <label class="field"><span>From</span>
          <select class="w-full" value={old} onChange={e => setFrom(e.currentTarget.value)}>
            {names.map(n => <option key={n} value={n}>{n} ({counts[n]} deal{counts[n] === 1 ? '' : 's'}){onTeam(n) ? '' : ' · not on the team'}</option>)}
          </select></label>
        <Icon name="right" />
        <label class="field"><span>To</span>
          <select class="w-full" value={nu} onChange={e => setTo(e.currentTarget.value)}>
            {people.filter(p => p.toLowerCase() !== old.toLowerCase()).map(p => <option key={p} value={p}>{p}</option>)}
          </select></label>
        <button type="button" class="g-btn g-primary g-pill" disabled={!old || !nu} onClick={() => setAsking(true)}>
          <Icon name="users" /> Move {counts[old] || 0} Deal{counts[old] === 1 ? '' : 's'}</button>
      </div>
      {asking && (
        <Modal title="Move These Deals?" onClose={() => !busy && setAsking(false)}>
          <p class="lede" style="font-size:15px">Every deal with <b>{old}</b> as its TC ({counts[old]}, open and closed)
            will show <b>{nu}</b> instead: on the deal, on Deals and in the daily email.</p>
          <div class="g-actions">
            <button class="g-btn g-pill" disabled={busy} onClick={() => setAsking(false)}>Cancel</button>
            <button class="g-btn g-primary g-pill" disabled={busy} onClick={move}>{busy && <Spinner />} Move The Deals</button>
          </div>
        </Modal>)}
    </section>
  );
}

export function Team({ me, onClose }) {
  const toast = useToast();
  const s = useSettings();
  const fromHub = !!me?.team_from_hub;
  const admin = !!me?.admin && !fromHub;  // may edit here
  const saved = s?.team;
  const [draft, setDraft] = useState(null);
  const [np, setNp] = useState({ name: '', email: '', role: 'member', dept: 'TC' });
  const [busy, setBusy] = useState(false);
  const [loginAs, setLoginAs] = useState(null);  // the person the owner is about to view as
  const [switching, setSwitching] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  useEffect(() => {
    const k = e => { if (e.key === 'Escape' && !loginAs) onClose(); };
    addEventListener('keydown', k); return () => removeEventListener('keydown', k);
  }, [loginAs]);
  useEffect(() => {
    if (draft || !s || !me) return;
    const first = me.email.split('@')[0].split(/[._-]/).map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(' ');
    setDraft(JSON.parse(JSON.stringify(saved || (me.team_from_hub ? []
      : [{ name: first, email: me.email, role: 'manager', dept: '', photo: '' }]))));
  }, [s, me]);
  // From the hub: always show the team as saved (it changes on its own).
  useEffect(() => { if (me?.team_from_hub && saved) setDraft(JSON.parse(JSON.stringify(saved))); }, [me, key(saved)]);
  const goLoginAs = async () => {
    setSwitching(true);
    try {
      const { token } = await api.loginAs(loginAs.email);
      await signInWithToken(token);
      toast(`Now viewing the Title Commitment & Lien Agent as ${loginAs.name}.`);
      setLoginAs(null); onClose(); go('');
    } catch (e) { toast(e.message, true); } finally { setSwitching(false); }
  };
  const refresh = async () => {
    setRefreshing(true);
    try { const r = await api.refreshTeam(); toast(r.changed ? `Team refreshed from the hub: ${r.people} people.` : 'Team refreshed: no changes in the hub.'); }
    catch (e) { toast(e.message, true); } finally { setRefreshing(false); }
  };
  const shell = (body, foot) => (
    <>
      <div class="tm-scrim" onClick={onClose} />
      <div class="tm-dialog" role="dialog" aria-label="Team Members">
        <div class="tm-head">
          <div><h2>Team Members</h2>
            <p>Roles, main department, the departments each person sees in Team and the department toggle.</p></div>
          <button type="button" class="tm-x" title="Close" aria-label="Close" onClick={onClose}><svg width="16" height="16"
            viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18" /><path d="m6 6 12 12" /></svg></button>
        </div>
        <div class="tm-body">{body}</div>
        <div class="tm-foot">{foot}</div>
      </div>
      {loginAs && <LoginAsModal who={loginAs} busy={switching} onClose={() => setLoginAs(null)} onGo={goLoginAs} />}
    </>
  );
  const close = <button type="button" class="tm-close" onClick={onClose}>Close</button>;
  if (me && !me.admin) return shell(<p class="lede">Managers only. Ask a manager to change the team.</p>, close);
  if (!draft) return shell(<p class="lede"><Spinner /> Loading the team…</p>, close);
  const dirty = !saved || key(draft) !== key(saved);
  const edit = (email, x) => setDraft(d => d.map(p => (p.email === email ? { ...p, ...x } : p)));
  const add = () => {
    const email = np.email.trim().toLowerCase(), name = np.name.trim();
    if (!name || !email.includes('@')) return toast('Add a name and their sign-in email.', true);
    if (draft.some(p => p.email === email)) return toast(`${email} is already on the team.`, true);
    setDraft(d => [...d, { name, email, role: np.role, dept: np.role === 'manager' ? '' : np.dept, photo: '' }]);
    setNp({ name: '', email: '', role: 'member', dept: 'TC' });
  };
  const save = async () => {
    setBusy(true);
    try { await api.putTeam({ people: draft }); toast('Team saved.'); }
    catch (e) { toast(e.message, true); } finally { setBusy(false); }
  };
  const by = (a, b) => (a.role === 'lead' ? 0 : 1) - (b.role === 'lead' ? 0 : 1);
  const canLogin = p => me?.login_as && p.email !== me.email && saved?.some(x => x.email === p.email)
    && (me.role !== 'admin' || !boss(p));
  if (fromHub) {
    const groups = [['Managers', draft.filter(p => p.role === 'manager')], ['Admins', draft.filter(p => p.role === 'admin')],
      ...HUB_DEPTS.map(d => [d, draft.filter(p => !boss(p) && p.dept === d)]),
      ['No Department', draft.filter(p => !boss(p) && !HUB_DEPTS.includes(p.dept))]].filter(([, rows]) => rows.length);
    const last = s?.team_refresh;
    return shell(<>
        {groups.map(([label, rows]) => (
          <div key={label}>
            <div class="tm-group">{label}</div>
            {rows.map(p => <HubRow key={p.email} p={p} onLoginAs={canLogin(p) ? () => setLoginAs(p) : null} />)}
          </div>))}
        <MoveDeals team={saved || []} tcs={s?.tcs} />
      </>, <>
        {me?.team_owner && <span class="tm-last">{last?.at ? `Last refreshed ${whenEt(last.at)} by ${last.by}` : 'Not refreshed yet'}</span>}
        {close}
        {me?.team_owner && <button type="button" class="tm-refresh" disabled={refreshing} onClick={refresh}>
          {refreshing ? 'Refreshing…' : 'Refresh From Hub'}</button>}
      </>);
  }
  const groups = [['Managers', draft.filter(p => p.role === 'manager')],
    ['TC', draft.filter(p => p.role !== 'manager' && p.dept === 'TC').sort(by)],
    ['No Department', draft.filter(p => p.role !== 'manager' && p.dept !== 'TC').sort(by)]].filter(([, rows]) => rows.length);
  return shell(
    <>
      {!fromHub && !saved && <div class="note">No team saved yet. Add the Managers and the TC department below, then Save Changes.</div>}

      {admin && (
        <div class="card team-add">
          <b>Add A Person</b>
          <input class="w-full" placeholder="Full name" value={np.name} onInput={e => setNp({ ...np, name: e.currentTarget.value })} />
          <input class="w-full" type="email" placeholder="Sign-in email (@totalchb.com)" value={np.email}
            onInput={e => setNp({ ...np, email: e.currentTarget.value })} onKeyDown={e => e.key === 'Enter' && add()} />
          <Pick label="Role" value={np.role} options={ROLE} onChange={role => setNp({ ...np, role })} />
          {np.role !== 'manager' && <Pick label="Department" value={np.dept} options={DEPT} onChange={dept => setNp({ ...np, dept })} />}
          <button type="button" class="g-btn g-primary g-pill" onClick={add}><Icon name="plus" /> Add</button>
        </div>)}

      {groups.map(([label, rows]) => (
        <section key={label} class="card team-group">
          <div class="eyebrow">{label}</div>
          {rows.map(p => <Row key={p.email} p={p} admin={admin} onEdit={x => edit(p.email, x)}
            onRemove={() => setDraft(d => d.filter(x => x.email !== p.email))}
            onLoginAs={canLogin(p) ? () => setLoginAs(p) : null} />)}
        </section>))}

      {me?.admin && <MoveDeals team={saved || []} tcs={s?.tcs} />}
    </>, <>
      {close}
      {admin && <button type="button" class="tm-refresh" onClick={save} disabled={busy || !dirty}>{busy ? 'Saving…' : 'Save Changes'}</button>}
    </>);
}

function LoginAsModal({ who, busy, onClose, onGo }) {
  return (
    <Modal title={`Login As ${who.name}?`} onClose={() => !busy && onClose()}>
      <p class="lede" style="font-size:15px">You will see and work in the Title Commitment & Lien Agent exactly as
        {' '}{who.name} does. Anything you change is logged as made for them via you. Use Back To at the top to
        come back.</p>
      <div class="g-actions">
        <button class="g-btn g-pill" disabled={busy} onClick={onClose}>Cancel</button>
        <button class="g-btn g-primary g-pill" disabled={busy} onClick={onGo}>{busy ? <Spinner /> : <Icon name="users" />} Login
          As {who.name.split(' ')[0]}</button>
      </div>
    </Modal>
  );
}
