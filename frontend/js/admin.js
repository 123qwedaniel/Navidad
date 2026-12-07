/* Panel del organizador: sesión, enrutador por hash y pantallas principales. */
import { adminApi, ApiError, setCsrf } from './api.js';
import { renderAuth } from './admin/auth.js';
import { loadingView, navigate } from './admin/common.js';
import { renderEventPage } from './admin/event.js';
import { renderCreateEvent, renderEventList } from './admin/events.js';
import { addGarland, formError, h, mount, openModal, startSnow, toast, withBusy } from './ui.js';

addGarland();
startSnow();

const root = document.getElementById('app');
const actions = document.getElementById('admin-actions');
let admin = null;

function renderActions() {
  actions.replaceChildren();
  if (!admin) return;
  actions.append(
    h('a', { class: 'btn small ghost-light', href: '#/events' }, '🎄 Mis Angelitos'),
    h('button', { class: 'btn small ghost-light', type: 'button', onclick: passwordDialog }, '🔑 Contraseña'),
    h('button', {
      class: 'btn small light', type: 'button',
      onclick: async () => {
        try { await adminApi.logout(); } catch (err) { /* sesión ya inválida */ }
        admin = null;
        setCsrf(null);
        renderActions();
        showAuth();
      },
    }, 'Salir'),
  );
}

function passwordDialog() {
  const form = h('form', { class: 'stack', novalidate: true },
    h('h3', null, 'Cambiar contraseña'),
    h('div', { class: 'field' }, h('label', { for: 'cur' }, 'Contraseña actual'), h('input', { class: 'input', id: 'cur', name: 'cur', type: 'password', autocomplete: 'current-password', required: true })),
    h('div', { class: 'field' }, h('label', { for: 'new' }, 'Nueva contraseña (mínimo 8)'), h('input', { class: 'input', id: 'new', name: 'new', type: 'password', autocomplete: 'new-password', required: true, minlength: 8 })),
    h('div', { class: 'actions' },
      h('button', { class: 'btn ghost', type: 'button', onclick: () => dlg.close(false) }, 'Cancelar'),
      h('button', { class: 'btn green', type: 'submit' }, 'Guardar')));
  const dlg = openModal(form);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    formError(form, '');
    await withBusy(form.querySelector('button[type=submit]'), async () => {
      try {
        await adminApi.changePassword({ current_password: form.cur.value, new_password: form.new.value });
        toast('Contraseña actualizada', 'success');
        dlg.close(true);
      } catch (err) { formError(form, err.message); }
    });
  });
}

function showAuth(mode = 'login') {
  renderAuth(root, async () => {
    await boot();
  }, mode);
}

async function route() {
  if (!admin) return;
  const parts = location.hash.replace(/^#\/?/, '').split('/').filter(Boolean);
  try {
    if (parts[0] !== 'events' || (parts.length > 1 && parts[1] !== 'new' && !/^\d+$/.test(parts[1]))) {
      navigate('#/events');
    } else if (parts.length === 1) {
      await renderEventList(root);
    } else if (parts[1] === 'new') {
      renderCreateEvent(root);
    } else {
      await renderEventPage(root, Number(parts[1]), parts[2] || 'overview');
    }
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      admin = null;
      renderActions();
      toast('Tu sesión expiró. Inicia sesión de nuevo.', 'error');
      showAuth();
      return;
    }
    mount(root, h('div', { class: 'card center' }, h('h2', null, 'Algo salió mal'), h('p', { class: 'muted' }, err.message),
      h('button', { class: 'btn', type: 'button', onclick: route }, 'Reintentar')));
  }
}

async function boot() {
  mount(root, loadingView());
  try {
    const res = await adminApi.me();
    setCsrf(res.csrf);
    admin = res.admin;
  } catch (err) {
    admin = null;
  }
  renderActions();
  if (!admin) { showAuth(); return; }
  if (!location.hash || location.hash === '#') navigate('#/events');
  else route();
}

window.addEventListener('hashchange', route);
boot();
