/* Acceso de participantes: ingreso, primer registro (3 pasos), recuperación y edición de preferencias. */
import { ApiError, participantApi, setCsrf } from './api.js';
import {
  addGarland, formError, formatMoney, h, mount, multiline, startSnow, toast, withBusy,
} from './ui.js';

addGarland();
startSnow();

const root = document.getElementById('app');
const sessionActions = document.getElementById('session-actions');
const match = location.pathname.match(/^\/e\/([^/]+)/);
const token = match ? decodeURIComponent(match[1]) : null;

const PREF_FIELDS = [
  ['likes', '🎁', 'Regalos que me gustaría recibir', 'Libros, perfumes, una taza bonita, herramientas…', 3],
  ['avoids', '🚫', 'Regalos que prefiero evitar', 'Ropa, velas, dulces…', 2],
  ['colors', '🎨', 'Colores favoritos', 'Rojo, azul marino, verde…', 1],
  ['hobbies', '⚽', 'Pasatiempos', 'Leer, cocinar, jugar dominó, correr…', 2],
  ['interests', '✨', 'Intereses personales', 'Música, plantas, tecnología, fotografía…', 2],
  ['foods', '🍰', 'Comidas y otros gustos', 'Chocolate, café, picaderas, helado de fresa…', 2],
  ['notes', '💬', 'Sugerencias adicionales', 'Tallas, tiendas favoritas, algo que necesites…', 3],
];

function invalidLink() {
  mount(root, h('div', { class: 'card center' },
    h('div', { class: 'big-emoji', 'aria-hidden': 'true' }, '🧐'),
    h('h1', null, 'Enlace no válido'),
    h('p', { class: 'lead' }, 'No encontramos este Angelito. Revisa que hayas copiado el enlace completo o pídele uno nuevo al organizador.'),
    h('a', { class: 'btn', href: '/' }, 'Ir al inicio')));
}

function eventCard(info) {
  return h('section', { class: 'card event-hero' },
    h('div', { class: 'event-hero-top' },
      h('span', { class: 'event-emoji', 'aria-hidden': 'true' }, '🎄'),
      h('div', null, h('p', { class: 'eyebrow' }, 'Estás invitado/a a'), h('h1', null, info.name))),
    h('div', { class: 'budget-pill' }, `💰 Presupuesto: ${formatMoney(info.budget, info.currency)}`),
    info.description ? h('div', { class: 'instructions' }, h('strong', null, '📜 Instrucciones'), multiline(info.description)) : null);
}

function goToRoulette(hash = '') {
  window.location.href = `/ruleta.html${hash}`;
}

/* ------------------------------------------------------------ componentes */
function field(label, id, attrs = {}, hint) {
  return h('div', { class: 'field' },
    h('label', { for: id }, label),
    h('input', { class: 'input', id, name: id, ...attrs }),
    hint ? h('span', { class: 'hint' }, hint) : null);
}

function nameSelect(participants, id = 'participant_id', selected = '') {
  return h('div', { class: 'field' },
    h('label', { for: id }, 'Selecciona tu nombre'),
    h('select', { class: 'input', id, name: id, required: true },
      h('option', { value: '' }, 'Elige tu nombre…'),
      participants.map((p) => h('option', { value: p.id, selected: String(p.id) === String(selected) }, p.name))));
}

function stepper(current) {
  const labels = ['Tu código', 'Tu PIN', 'Tus gustos'];
  const nodes = [];
  labels.forEach((label, i) => {
    const n = i + 1;
    const cls = n === current ? 'active' : n < current ? 'done' : '';
    if (i) nodes.push(h('span', { class: 'step-line' }));
    nodes.push(h('div', { class: `step-dot ${cls}` }, h('span', { class: 'n' }, n < current ? '✓' : n), h('span', { class: 'hide-sm' }, label)));
  });
  return h('div', { class: 'steps', 'aria-label': `Paso ${current} de 3` }, nodes);
}

/* Formulario de preferencias reutilizable */
function preferencesForm({ values = {}, submitText, onSubmit, secondary }) {
  const form = h('form', { class: 'stack prefs-form', novalidate: true },
    PREF_FIELDS.map(([key, icon, label, placeholder, rows]) => h('div', { class: 'field' },
      h('label', { for: `pref-${key}` }, `${icon} ${label}`),
      h('textarea', { class: 'input', id: `pref-${key}`, name: key, rows, maxlength: key === 'notes' ? 1000 : key === 'likes' || key === 'avoids' ? 600 : 400, placeholder }, values[key] || ''))),
    h('div', { class: 'row end' }, secondary || null, h('button', { class: 'btn', type: 'submit' }, submitText)));
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    formError(form, '');
    const data = {};
    for (const [key] of PREF_FIELDS) data[key] = form.elements[key].value;
    await withBusy(form.querySelector('button[type=submit]'), async () => {
      try { await onSubmit(data); } catch (err) { formError(form, err.message); }
    });
  });
  return form;
}

function rememberEvent() {
  try { localStorage.setItem('angelito:lastEvent', token); } catch (err) { /* opcional */ }
}

/* ------------------------------------------------------------- pantallas */
function renderAccess(info, prefill) {
  const registered = info.participants.filter((p) => p.registered);
  const unregistered = info.participants.filter((p) => !p.registered);
  let mode = prefill.mode || (prefill.code ? 'register' : 'login');
  const body = h('div');

  const loginView = () => {
    const form = h('form', { class: 'stack', novalidate: true },
      nameSelect(info.participants, 'participant_id', prefill.pid),
      field('Tu PIN o contraseña', 'pin', { type: 'password', autocomplete: 'current-password', required: true }),
      h('button', { class: 'btn block big', type: 'submit' }, 'Entrar'),
      h('p', { class: 'center small muted' }, '¿Primera vez? Usa la pestaña «Primera vez». ¿Olvidaste tu PIN? Pídele un código nuevo al organizador.'));
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      formError(form, '');
      if (!form.participant_id.value) { formError(form, 'Elige tu nombre.'); return; }
      await withBusy(form.querySelector('button[type=submit]'), async () => {
        try {
          const res = await participantApi.login(token, { participant_id: Number(form.participant_id.value), pin: form.pin.value });
          setCsrf(res.csrf);
          goToRoulette();
        } catch (err) { formError(form, err.message); }
      });
    });
    return form;
  };

  /* Registro en 3 pasos */
  const registerView = () => {
    if (!unregistered.length) {
      return h('div', { class: 'stack center' },
        h('div', { class: 'form-ok' }, 'Todos los participantes ya se registraron.'),
        h('p', { class: 'muted small' }, 'Usa la pestaña «Ya tengo PIN» para entrar o «Olvidé mi PIN» si necesitas recuperar tu acceso.'));
    }
    const state = { pid: prefill.pid || '', code: prefill.code || '', pin: '' };
    const holder = h('div');
    const stepOne = (error) => {
      const form = h('form', { class: 'stack', novalidate: true },
        stepper(1),
        h('p', { class: 'muted' }, 'Selecciona tu nombre e ingresa el código personal que te dio el organizador (funciona una sola vez).'),
        nameSelect(unregistered, 'participant_id', state.pid),
        h('div', { class: 'field' }, h('label', { for: 'code' }, 'Código de invitación'),
          h('input', { class: 'input code', id: 'code', name: 'code', autocomplete: 'off', autocapitalize: 'characters', spellcheck: 'false', maxlength: 12, placeholder: 'XXXX-XXXX', value: state.code, required: true })),
        h('button', { class: 'btn block big', type: 'submit' }, 'Continuar →'));
      if (error) formError(form, error);
      form.addEventListener('submit', (e) => {
        e.preventDefault();
        formError(form, '');
        if (!form.participant_id.value) { formError(form, 'Elige tu nombre.'); return; }
        if (form.code.value.replace(/[^A-Za-z0-9]/g, '').length < 8) { formError(form, 'El código tiene 8 caracteres (formato XXXX-XXXX).'); return; }
        state.pid = form.participant_id.value;
        state.code = form.code.value;
        mount(holder, stepTwo());
      });
      return form;
    };
    const stepTwo = () => {
      const form = h('form', { class: 'stack', novalidate: true },
        stepper(2),
        h('p', { class: 'muted' }, 'Crea un PIN o contraseña personal. Lo usarás cada vez que vuelvas para ver tu asignación.'),
        field('Tu PIN o contraseña', 'pin', { type: 'password', autocomplete: 'new-password', required: true, minlength: 4 }, 'Mínimo 4 caracteres. Anótalo, ¡no se puede ver después!'),
        field('Repite tu PIN', 'pin2', { type: 'password', autocomplete: 'new-password', required: true }),
        h('div', { class: 'row' },
          h('button', { class: 'btn ghost', type: 'button', onclick: () => mount(holder, stepOne()) }, '← Atrás'),
          h('button', { class: 'btn grow big', type: 'submit' }, 'Crear mi acceso')));
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        formError(form, '');
        if (form.pin.value.length < 4) { formError(form, 'El PIN debe tener al menos 4 caracteres.'); return; }
        if (form.pin.value !== form.pin2.value) { formError(form, 'Los PIN no coinciden.'); return; }
        await withBusy(form.querySelector('button[type=submit]'), async () => {
          try {
            const res = await participantApi.register(token, { participant_id: Number(state.pid), code: state.code, pin: form.pin.value });
            setCsrf(res.csrf);
            renderSessionActions(res.participant);
            tabs.hidden = true;
            mount(holder, stepThree());
          } catch (err) {
            if (err.status === 401 || err.status === 429) mount(holder, stepOne(err.message));
            else formError(form, err.message);
          }
        });
      });
      return form;
    };
    const stepThree = () => h('div', { class: 'stack' },
      stepper(3),
      h('h2', null, '¡Ya estás registrado/a! 🎉'),
      h('p', { class: 'muted' }, 'Cuéntale a tu Angelito qué te gustaría recibir. Puedes cambiarlo cuando quieras.'),
      preferencesForm({
        submitText: 'Guardar y girar la ruleta 🎡',
        onSubmit: async (data) => {
          if (!Object.values(data).some((v) => v.trim())) throw new Error('Escribe al menos un gusto o elige «Lo haré después».');
          await participantApi.savePreferences(data);
          goToRoulette();
        },
        secondary: h('button', { class: 'btn ghost', type: 'button', onclick: () => goToRoulette() }, 'Lo haré después'),
      }));
    mount(holder, stepOne());
    return holder;
  };

  /* Recuperación de acceso */
  const recoverView = () => {
    if (!registered.length) {
      return h('div', { class: 'stack center' },
        h('p', { class: 'muted' }, 'Todavía no hay participantes registrados. Si es tu primera entrada, usa la pestaña «Primera vez».'));
    }
    const form = h('form', { class: 'stack', novalidate: true },
      h('p', { class: 'muted' }, 'Si olvidaste tu PIN, pídele al organizador que restablezca tu acceso. Te dará un código nuevo para elegir otro PIN. Tu asignación y tus gustos se conservan.'),
      nameSelect(registered, 'participant_id', prefill.pid),
      h('div', { class: 'field' }, h('label', { for: 'code' }, 'Código de recuperación'),
        h('input', { class: 'input code', id: 'code', name: 'code', autocomplete: 'off', autocapitalize: 'characters', spellcheck: 'false', maxlength: 12, placeholder: 'XXXX-XXXX', value: prefill.code || '', required: true })),
      field('Nuevo PIN o contraseña', 'pin', { type: 'password', autocomplete: 'new-password', required: true, minlength: 4 }),
      field('Repite el nuevo PIN', 'pin2', { type: 'password', autocomplete: 'new-password', required: true }),
      h('button', { class: 'btn block big', type: 'submit' }, 'Recuperar mi acceso'));
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      formError(form, '');
      if (!form.participant_id || !form.participant_id.value) { formError(form, 'Elige tu nombre.'); return; }
      if (form.pin.value !== form.pin2.value) { formError(form, 'Los PIN no coinciden.'); return; }
      await withBusy(form.querySelector('button[type=submit]'), async () => {
        try {
          const res = await participantApi.recover(token, { participant_id: Number(form.participant_id.value), code: form.code.value, pin: form.pin.value });
          setCsrf(res.csrf);
          toast('¡Acceso recuperado!', 'success');
          goToRoulette();
        } catch (err) { formError(form, err.message); }
      });
    });
    return form;
  };

  const views = { login: loginView, register: registerView, recover: recoverView };
  const labels = { login: 'Ya tengo PIN', register: 'Primera vez', recover: 'Olvidé mi PIN' };
  const tabs = h('div', { class: 'tabs on-dark', role: 'tablist' });
  const show = (next) => {
    mode = next;
    tabs.replaceChildren(...Object.keys(views).map((key) => h('button', {
      class: 'tab', type: 'button', role: 'tab', 'aria-selected': String(key === mode), onclick: () => show(key),
    }, labels[key])));
    mount(body, h('div', { class: 'card access-card' }, views[mode]()));
  };

  mount(root, eventCard(info), tabs, h('div', { class: 'mt' }, body));
  show(mode);
}

function renderPreferencesEditor(session) {
  mount(root, h('div', { class: 'stack' },
    h('a', { class: 'back-link', href: '/ruleta.html' }, '← Volver a mi Angelito'),
    h('div', { class: 'card' }, h('div', { class: 'loading dark' }, h('span', { class: 'spinner' })))));
  participantApi.preferences().then(({ preferences }) => {
    const card = h('div', { class: 'card' },
      h('div', { class: 'card-title' }, h('span', { class: 'emoji-title', 'aria-hidden': 'true' }, '🎁'), h('h1', null, 'Mis preferencias')),
      h('p', { class: 'lead' }, 'Tu Angelito verá esto para elegir un buen regalo. Puedes cambiarlo cuando quieras y verá que lo actualizaste.'),
      preferencesForm({
        values: preferences || {},
        submitText: 'Guardar cambios',
        onSubmit: async (data) => {
          await participantApi.savePreferences(data);
          toast('¡Preferencias guardadas!', 'success');
        },
        secondary: h('a', { class: 'btn ghost', href: '/ruleta.html' }, 'Volver'),
      }));
    mount(root, h('div', { class: 'stack' }, h('a', { class: 'back-link', href: '/ruleta.html' }, '← Volver a mi Angelito'), card));
  }).catch((err) => {
    mount(root, h('div', { class: 'card center' }, h('h2', null, 'No se pudieron cargar tus preferencias'), h('p', { class: 'muted' }, err.message),
      h('a', { class: 'btn', href: '/ruleta.html' }, 'Volver')));
  });
}

function renderSessionActions(participant) {
  sessionActions.replaceChildren();
  if (!participant) return;
  sessionActions.append(
    h('span', { class: 'hello' }, `Hola, ${participant.name}`),
    h('button', {
      class: 'btn small light', type: 'button',
      onclick: async () => {
        try { await participantApi.logout(); } catch (err) { /* ya cerrada */ }
        setCsrf(null);
        window.location.href = `/e/${encodeURIComponent(token)}`;
      },
    }, 'Salir'));
}

function readPrefill() {
  const params = new URLSearchParams(location.hash.replace(/^#/, ''));
  const prefill = { pid: params.get('p') || '', code: params.get('c') || '', mode: params.get('m') === 'recover' ? 'recover' : '' };
  if (params.has('c') || params.has('p')) history.replaceState(null, '', location.pathname); // el código no queda en la barra
  return prefill;
}

async function init() {
  if (!token) { invalidLink(); return; }
  rememberEvent();
  const prefill = readPrefill();

  let info;
  try {
    info = await participantApi.event(token);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) invalidLink();
    else mount(root, h('div', { class: 'card center' }, h('h2', null, 'No se pudo cargar'), h('p', { class: 'muted' }, err.message),
      h('button', { class: 'btn', type: 'button', onclick: () => location.reload() }, 'Reintentar')));
    return;
  }

  // ¿Ya hay una sesión de este evento?
  // Si el enlace trae #p=...&c=... para otra persona (dispositivo compartido), no redirigir a la sesión anterior.
  try {
    const me = await participantApi.me();
    if (me.event.token === token && (!prefill.pid || String(me.participant.id) === String(prefill.pid))) {
      setCsrf(me.csrf);
      renderSessionActions(me.participant);
      if (location.hash === '#preferencias') renderPreferencesEditor(me);
      else goToRoulette();
      return;
    }
  } catch (err) { /* sin sesión: se muestra el acceso */ }

  if (info.status === 'draft') {
    mount(root, eventCard(info), h('div', { class: 'card center' },
      h('div', { class: 'big-emoji', 'aria-hidden': 'true' }, '⏳'),
      h('h2', null, 'El sorteo aún no se ha realizado'),
      h('p', { class: 'lead' }, 'Cuando el organizador lo haga, podrás entrar aquí con tu código personal. ¡Vuelve pronto!')));
    return;
  }
  if (info.status === 'closed') {
    mount(root, eventCard(info), h('div', { class: 'card center' },
      h('div', { class: 'big-emoji', 'aria-hidden': 'true' }, '🔒'),
      h('h2', null, 'Este Angelito está cerrado'),
      h('p', { class: 'lead' }, 'El organizador cerró el acceso. Si crees que es un error, escríbele.')));
    return;
  }
  renderAccess(info, prefill);
}

init();
