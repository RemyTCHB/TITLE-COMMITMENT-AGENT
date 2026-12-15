// The engine (engine/main.py): every call carries the signed-in person's Firebase ID token.
import { ref, uploadBytes } from 'firebase/storage';
import { ENGINE_URL } from './config.js';
import { auth, storage } from './firebase.js';
import { callDone, callStarted } from './status.js';

export class ApiError extends Error {}

// Repeating these is safe (Retry Now on the Live clock): reads, settings and item changes, and the jobs that carry a job
// id (re-run, review) or make an export. Others (Report Missing Item, feedback, a new lesson) would be done
// twice, so the clock asks the person to do them again instead.
const SAFE_POST = /\/(rerun|review|google|google\/check)$/;

async function call(method, path, body, opts = {}) {
  callStarted();
  try {
    const res = await send(method, path, body, opts);
    callDone(true, { write: method !== 'GET' });
    return res;
  } catch (e) {
    const safe = method === 'GET' || method === 'PUT' || method === 'PATCH' || SAFE_POST.test(path);
    callDone(false, { failure: { message: e.message, refused: !!e.refused,
      retry: !e.refused && safe ? () => call(method, path, body, opts).catch(() => {}) : null } });
    throw e;
  }
}

async function send(method, path, body, { raw = false } = {}) {
  const user = auth.currentUser;
  if (!user) throw new ApiError('Sign in first.');
  const token = await user.getIdToken();
  let res;
  try {
    res = await fetch(ENGINE_URL + path, {
      method,
      headers: { Authorization: `Bearer ${token}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Couldn't reach the Title Commitment & Lien Agent. Check your connection and try again.");
  }
  if (!res.ok) {
    let detail = '';
    try { detail = (await res.json()).detail; } catch { /* not JSON */ }
    const err = new ApiError(typeof detail === 'string' && detail ? detail : `Something went wrong (${res.status}).`);
    err.refused = res.status < 500;  // the engine said no (permissions, a bad value): trying again won't help
    throw err;
  }
  return raw ? res : res.json();
}

export const jobId = () => 'job-' + crypto.randomUUID().replace(/-/g, '').slice(0, 24);

export const api = {
  call,
  me: () => call('GET', '/v1/me'),
  read: body => call('POST', '/v1/read', body),
  review: body => call('POST', '/v1/review', body),
  rerun: (dealId, job_id) => call('POST', `/v1/deals/${dealId}/rerun`, { job_id }),
  setItem: (dealId, body) => call('PATCH', `/v1/deals/${dealId}/items`, body),
  setDeal: (dealId, status) => call('PATCH', `/v1/deals/${dealId}`, { status }),
  missing: (dealId, body) => call('POST', `/v1/deals/${dealId}/missing`, body),
  lienSearch: (dealId, body) => call('POST', `/v1/deals/${dealId}/lien-search`, body),
  itemFeedback: (dealId, body) => call('POST', `/v1/deals/${dealId}/feedback`, body),
  google: (dealId, kind, include) => call('POST', `/v1/deals/${dealId}/google`, { kind, include }),
  resolve: (id, approve, lesson) => call('POST', `/v1/feedback/${id}/resolve`, { approve, lesson }),
  addLesson: text => call('POST', '/v1/lessons', { text }),
  addCheck: body => call('POST', '/v1/checklist', body),
  removeCheck: (id, password) => call('POST', `/v1/checklist/${id}/remove`, { password }),
  setLesson: (id, body) => call('PATCH', `/v1/lessons/${id}`, body),
  putSettings: body => call('PUT', '/v1/settings', body),
  putTeam: body => call('PUT', '/v1/team', body),
  refreshTeam: () => call('POST', '/v1/team/refresh', {}),
  reassignTc: (old, nu) => call('POST', '/v1/deals/reassign-tc', { old, new: nu }),
  googleCheck: () => call('POST', '/v1/google/check'),
  testEmail: () => call('POST', '/v1/email/test'),
  helpPasswords: () => call('GET', '/v1/help/passwords'),
  loginAs: email => call('POST', '/v1/login-as', { email }),
  loginBack: () => call('POST', '/v1/login-as/back'),
  presence: body => send('POST', '/v1/presence', body),  // quiet: not shown on the Live clock (presence.js)

  async download(dealId, format, include) {
    const res = await call('GET', `/v1/deals/${dealId}/export?format=${format}&include=${include}`, null, { raw: true });
    const name = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') || '')?.[1] || `export.${format}`;
    const url = URL.createObjectURL(await res.blob());
    const a = Object.assign(document.createElement('a'), { href: url, download: name });
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    // the copy in the team's Drive folder: saved (note = its folder), off or failed (note = why)
    return { drive: res.headers.get('X-Drive-Copy') || 'off', note: decodeURIComponent(res.headers.get('X-Drive-Note') || '') };
  },

  // A PDF for the engine to read: into the person's own Storage folder (storage rules), then the engine takes it.
  async upload(file) {
    const user = auth.currentUser;
    const path = `uploads/${user.uid}/${crypto.randomUUID()}.pdf`;
    await uploadBytes(ref(storage, path), file, { contentType: 'application/pdf' });
    return path;
  },
};
