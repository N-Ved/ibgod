// Admin tools page (#/admin): tabs for key dates, students, library fixes and backups. Admins only; the API enforces it too.
import { html, useState, useStore, Icon } from './core.js';
import { AdminDates } from './admin-dates.js';
import { AdminPeople } from './admin-people.js';
import { AdminLibrary } from './admin-library.js';
import { AdminOps } from './admin-ops.js';

const TABS = [['dates', 'Key dates', AdminDates], ['people', 'Students', AdminPeople], ['library', 'Library', AdminLibrary], ['ops', 'Backups and jobs', AdminOps]];

export function AdminPage({ tab }) {
  const { me } = useStore();
  const [current, setCurrent] = useState(TABS.some((t) => t[0] === tab) ? tab : 'dates');
  if (!me.is_admin) return html`<div class="page"><div class="empty"><h3>Admins only</h3><a href="#/settings">Back to settings</a></div></div>`;
  const Tab = TABS.find((t) => t[0] === current)[2];
  return html`<div class="page stack">
    <div class="page-head"><h1>Admin tools</h1><a class="btn sm" href="#/settings">Back to settings</a></div>
    <div class="seg" role="tablist">${TABS.map(([k, label]) => html`<button role="tab" aria-selected=${current === k} class=${current === k ? 'on' : ''} key=${k} onClick=${() => setCurrent(k)}>${label}</button>`)}</div>
    <${Tab} />
  </div>`;
}
