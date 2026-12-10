// Admin: backups, library scan, recent server errors and the admin activity log.
import { html, api, toast, attempt, useLoad, Icon, Spinner, ErrorBox, fmtSize } from './core.js';

const when = (iso) => (iso ? iso.replace('T', ' ') : '');
const epoch = (s) => (s ? new Date(s * 1000).toLocaleString() : '');
function age(s) {
  if (s == null) return 'never';
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min ago`;
  if (s < 172800) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}

export function AdminOps() {
  const { data, error, reload } = useLoad(() => api('/api/admin/ops'), []);
  if (error) return html`<${ErrorBox} error=${error} retry=${reload} />`;
  if (!data) return html`<${Spinner} label="Loading server details" />`;
  const ix = data.index;
  const backup = async () => {
    const r = await attempt(() => api('/api/admin/ops/backup', { method: 'POST' }));
    if (r) { toast(r.name ? `Backup written: ${r.name}` : r.message); reload(); }
  };
  const rescan = async () => {
    if (await attempt(() => api('/api/admin/ops/rescan', { method: 'POST' }))) { toast('Rescan started. New and changed files appear as they are indexed.'); setTimeout(reload, 2500); }
  };
  const stale = data.latest_backup_age_s == null || data.latest_backup_age_s > 2 * 86400;
  return html`<div class="stack">
    <div class="card stack">
      <div class="card-title"><${Icon} name="file" /><h2 class="grow">Backups</h2><button class="btn sm" onClick=${reload}>Refresh</button><button class="btn sm primary" onClick=${backup}>Back up now</button></div>
      <div class="row wrap small">
        <span class=${'chip ' + (stale ? 'warn' : 'ok')}>Latest backup: ${age(data.latest_backup_age_s)}</span>
        <span class=${'chip ' + (data.backup_thread ? 'ok' : 'warn')}>${data.backup_thread ? 'Daily backup is running' : 'Daily backup is not running'}</span>
      </div>
      ${data.backups.length ? html`<div class="scroll-x"><table class="tbl"><thead><tr><th>File</th><th>Size</th><th>Saved</th><th></th></tr></thead><tbody>
        ${data.backups.map((b) => html`<tr key=${b.name}><td>${b.name}</td><td class="tnum">${fmtSize(b.size)}</td><td>${epoch(b.modified)}</td>
          <td><a class="btn sm" href=${'/api/admin/ops/backups/' + encodeURIComponent(b.name)} download=${b.name}>Download</a></td></tr>`)}</tbody></table></div>`
        : html`<div class="empty"><p class="muted">No backups yet.</p></div>`}
      <div class="hint">Backups hold every student's subjects, plan, grades and key dates. Download copies now and then and keep them somewhere private: they live on the same disk as the database. Downloads are logged. The newest 14 are kept.</div>
    </div>
    <div class="card stack">
      <div class="card-title"><${Icon} name="settings" /><h2 class="grow">Library scan</h2><button class="btn sm primary" onClick=${rescan}>Rescan drive</button></div>
      <div class="row wrap small">
        <span class=${'chip ' + (ix.phase === 'idle' ? 'ok' : ix.phase === 'error' ? 'danger' : 'info')}>Indexer: ${ix.phase}</span>
        <span class="chip">${ix.text_done.toLocaleString()} / ${ix.text_total.toLocaleString()} files read</span>
        ${data.last_scan ? html`<span class="chip">Last scan ${epoch(data.last_scan.at)}: ${data.last_scan.files.toLocaleString()} files, ${data.last_scan.new} new, ${data.last_scan.changed} changed</span>` : html`<span class="chip warn">No scan yet</span>`}
      </div>
      ${ix.error ? html`<div class="banner danger">${ix.error}</div>` : null}
    </div>
    <div class="card stack">
      <div class="card-title"><${Icon} name="alert" /><h2 class="grow">Recent errors</h2></div>
      ${data.errors.length ? html`<div class="scroll-x"><table class="tbl"><thead><tr><th>Time</th><th>Where</th><th>Message</th></tr></thead><tbody>
        ${data.errors.map((e, i) => html`<tr key=${i}><td class="nowrap">${when(e.at)}</td><td>${e.logger}</td><td>${e.message}</td></tr>`)}</tbody></table></div>
        <div class="hint">The last 50 errors since the server started. Details are in the container log.</div>`
        : html`<div class="empty"><p class="muted">No errors since the server started.</p></div>`}
    </div>
    <div class="card stack">
      <div class="card-title"><${Icon} name="clock" /><h2 class="grow">Admin activity</h2></div>
      ${data.actions.length ? html`<div class="scroll-x"><table class="tbl"><thead><tr><th>When</th><th>Who</th><th>What</th><th>Details</th></tr></thead><tbody>
        ${data.actions.map((a) => html`<tr key=${a.id}><td class="nowrap">${when(a.at)}</td><td>${a.admin}</td><td>${a.action}</td><td class="small">${a.detail || ''}</td></tr>`)}</tbody></table></div>`
        : html`<div class="empty"><p class="muted">Nothing logged yet.</p></div>`}
    </div>
  </div>`;
}
