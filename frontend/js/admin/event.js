/* Página de un evento: cabecera, pestañas, resumen y ajustes. */
import { adminApi, ApiError } from '../api.js';
import {
  confirmDialog, copyText, formError, formatDate, formatMoney, h, mount, toast, whatsappUrl, withBusy,
} from '../ui.js';
import { currencySelect, loadingView, navigate, shareUrl, statusBadge } from './common.js';
import { confirmDeleteEvent } from './events.js';
import { renderDraw } from './draw.js';
import { renderExclusions } from './exclusions.js';
import { renderParticipants } from './participants.js';

const TABS = [
  ['overview', '🏠 Resumen'],
  ['participants', '👥 Participantes'],
  ['exclusions', '🚫 Exclusiones'],
  ['draw', '🎲 Sorteo'],
  ['settings', '⚙️ Ajustes'],
];

export async function renderEventPage(root, id, tab = 'overview') {
  const scroll = window.scrollY;
  if (!root.querySelector('.event-page')) mount(root, loadingView());

  let data;
  try {
    data = await adminApi.event(id);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      mount(root, h('div', { class: 'card center' }, h('h2', null, 'Evento no encontrado'),
        h('p', { class: 'muted' }, 'Puede que haya sido eliminado.'), h('a', { class: 'btn', href: '#/events' }, 'Volver a mis Angelitos')));
      return;
    }
    throw err;
  }

  const reload = () => renderEventPage(root, id, tab);
  const ctx = { id, data, reload, tab };
  const body = h('div', { class: 'tab-body' });
  const views = {
    overview: renderOverview, participants: renderParticipants, exclusions: renderExclusions, draw: renderDraw, settings: renderSettings,
  };
  const view = views[tab] || renderOverview;

  mount(root, h('div', { class: 'event-page' },
    h('a', { class: 'back-link', href: '#/events' }, '← Mis Angelitos'),
    h('div', { class: 'row between page-head' },
      h('div', null, h('h1', { class: 'on-dark' }, data.event.name),
        h('div', { class: 'row on-dark small' }, statusBadge(data.event.status),
          h('span', null, `Presupuesto: ${formatMoney(data.event.budget, data.event.currency)}`)))),
    h('nav', { class: 'tabs on-dark', 'aria-label': 'Secciones del evento' },
      TABS.map(([key, label]) => h('a', { class: `tab ${key === tab ? 'active' : ''}`, href: `#/events/${id}/${key}`, 'aria-current': key === tab ? 'page' : null }, label))),
    body));

  view(body, ctx);
  window.scrollTo(0, scroll);
}

/* ----------------------------------------------------------------- Resumen */
function progressBar(value, total) {
  const bar = h('span');
  requestAnimationFrame(() => { bar.style.width = total ? `${Math.round((value / total) * 100)}%` : '0%'; });
  return h('div', { class: 'progress', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': total, 'aria-valuenow': value }, bar);
}

export function shareCard(event) {
  const link = shareUrl(event.share_token);
  const message = `🎁 ¡Te invito a nuestro Angelito «${event.name}»!\nEntra aquí para registrarte y descubrir a quién te tocó:\n${link}\nTu código personal te lo enviaré aparte.`;
  return h('div', { class: 'card' },
    h('div', { class: 'card-title' }, h('span', { 'aria-hidden': 'true' }, '🔗'), h('h2', null, 'Enlace para compartir')),
    h('p', { class: 'lead' }, 'Es único y no revela el resultado del sorteo. Cada participante necesita además su código personal de la pestaña Participantes.'),
    h('div', { class: 'copy-box' }, h('code', null, link),
      h('button', { class: 'btn small', type: 'button', onclick: () => copyText(link, 'Enlace copiado') }, '📋 Copiar')),
    h('div', { class: 'row mt' },
      h('a', { class: 'btn whatsapp', href: whatsappUrl(message), target: '_blank', rel: 'noopener noreferrer' }, '💬 Compartir por WhatsApp'),
      h('a', { class: 'btn ghost', href: link, target: '_blank', rel: 'noopener noreferrer' }, 'Ver como participante')));
}

function renderOverview(root, ctx) {
  const { data } = ctx;
  const { event, stats } = data;

  if (event.status === 'draft') {
    const hasEnough = stats.total >= data.limits.min_participants;
    const step = (done, title, text, href, action) => h('div', { class: `todo ${done ? 'done' : ''}` },
      h('span', { class: 'todo-mark', 'aria-hidden': 'true' }, done ? '✓' : '•'),
      h('div', { class: 'grow' }, h('strong', null, title), h('p', { class: 'small muted' }, text)),
      h('a', { class: 'btn small ghost', href }, action));
    mount(root,
      h('div', { class: 'card' },
        h('div', { class: 'card-title' }, h('span', { 'aria-hidden': 'true' }, '📝'), h('h2', null, 'Prepara tu Angelito')),
        h('div', { class: 'stack' },
          step(hasEnough, 'Agrega a los participantes', `${stats.total} agregados · mínimo ${data.limits.min_participants}.`, `#/events/${ctx.id}/participants`, 'Gestionar'),
          step(data.groups.length > 0 || data.exclusions.length > 0, 'Configura exclusiones (opcional)',
            `${data.groups.length} grupos familiares · ${data.exclusions.length} exclusiones individuales.`, `#/events/${ctx.id}/exclusions`, 'Configurar'),
          step(false, 'Realiza el sorteo', 'Verificaremos que exista una combinación válida y la guardaremos de forma inalterable.', `#/events/${ctx.id}/draw`, 'Ir al sorteo'))),
      h('div', { class: 'card' },
        h('h3', null, 'Instrucciones para los participantes'),
        event.description ? h('p', { class: 'pre' }, event.description) : h('p', { class: 'muted' }, 'No agregaste instrucciones. Puedes añadirlas en Ajustes.')));
    return;
  }

  const pct = (n) => (stats.total ? Math.round((n / stats.total) * 100) : 0);
  mount(root,
    event.status === 'closed'
      ? h('div', { class: 'notice warn' }, '🔒 El evento está cerrado: los participantes no pueden entrar. Puedes reabrirlo en Ajustes.')
      : null,
    shareCard(event),
    h('div', { class: 'card' },
      h('div', { class: 'card-title' }, h('span', { 'aria-hidden': 'true' }, '📊'), h('h2', null, 'Avance del grupo')),
      h('div', { class: 'grid two' },
        h('div', { class: 'stat' }, h('strong', null, `${stats.registered}/${stats.total}`), h('span', null, 'Registrados'), progressBar(stats.registered, stats.total), h('small', { class: 'muted' }, `${pct(stats.registered)}%`)),
        h('div', { class: 'stat' }, h('strong', null, `${stats.preferences_done}/${stats.total}`), h('span', null, 'Con preferencias'), progressBar(stats.preferences_done, stats.total), h('small', { class: 'muted' }, `${pct(stats.preferences_done)}%`))),
      h('div', { class: 'row mt' },
        h('a', { class: 'btn green', href: `#/events/${ctx.id}/participants` }, '👥 Ver participantes y códigos'))),
    h('div', { class: 'card flat secret-note' },
      h('strong', null, '🤫 Sorteo secreto'),
      h('p', { class: 'small muted' }, `Realizado el ${formatDate(event.drawn_at)}. Nadie —tampoco tú— puede ver quién le regala a quién desde este panel, y las asignaciones no se pueden modificar.`)));
}

/* ----------------------------------------------------------------- Ajustes */
function renderSettings(root, ctx) {
  const { event } = ctx.data;
  const form = h('form', { class: 'stack', novalidate: true },
    h('div', { class: 'field' }, h('label', { for: 'name' }, 'Nombre del Angelito'),
      h('input', { class: 'input', id: 'name', name: 'name', required: true, maxlength: 80, value: event.name })),
    h('div', { class: 'grid two' },
      h('div', { class: 'field' }, h('label', { for: 'budget' }, 'Presupuesto'),
        h('input', { class: 'input', id: 'budget', name: 'budget', type: 'number', min: '0', step: '0.01', inputmode: 'decimal', value: event.budget ?? '' })),
      h('div', { class: 'field' }, h('label', { for: 'currency' }, 'Moneda'), currencySelect(event.currency))),
    h('div', { class: 'field' }, h('label', { for: 'description' }, 'Descripción o instrucciones'),
      h('textarea', { class: 'input', id: 'description', name: 'description', maxlength: 1000, rows: 5 }, event.description)),
    h('div', { class: 'row end' }, h('button', { class: 'btn green', type: 'submit' }, 'Guardar cambios')));
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    formError(form, '');
    await withBusy(form.querySelector('button[type=submit]'), async () => {
      try {
        await adminApi.updateEvent(ctx.id, {
          name: form.name.value.trim(),
          budget: form.budget.value === '' ? null : Number(form.budget.value),
          currency: form.currency.value,
          description: form.description.value.trim(),
        });
        toast('Cambios guardados', 'success');
        ctx.reload();
      } catch (err) { formError(form, err.message); }
    });
  });

  const cards = [h('div', { class: 'card' }, h('div', { class: 'card-title' }, h('span', { 'aria-hidden': 'true' }, '✏️'), h('h2', null, 'Información del evento')), form)];

  if (event.status !== 'draft') {
    const closed = event.status === 'closed';
    cards.push(h('div', { class: 'card' },
      h('div', { class: 'card-title' }, h('span', { 'aria-hidden': 'true' }, closed ? '🔒' : '🟢'), h('h2', null, 'Estado del evento')),
      h('p', { class: 'lead' }, closed
        ? 'Cerrado: los participantes no pueden iniciar sesión ni ver su asignación. Reábrelo cuando quieras.'
        : 'Activo: los participantes pueden registrarse, consultar su asignación y editar sus gustos. Ciérralo cuando termine la entrega de regalos.'),
      h('button', {
        class: `btn ${closed ? 'green' : 'ghost'}`, type: 'button',
        onclick: async (e) => withBusy(e.currentTarget, async () => {
          try {
            await adminApi.setStatus(ctx.id, closed ? 'active' : 'closed');
            toast(closed ? 'Evento reabierto' : 'Evento cerrado', 'success');
            ctx.reload();
          } catch (err) { toast(err.message, 'error'); }
        }),
      }, closed ? 'Reabrir evento' : 'Cerrar evento')));
  }

  const canDelete = event.status !== 'active';
  cards.push(h('div', { class: 'card danger-zone' },
    h('div', { class: 'card-title' }, h('span', { 'aria-hidden': 'true' }, '⚠️'), h('h2', null, 'Zona de peligro')),
    h('p', { class: 'lead' }, canDelete
      ? 'Eliminar el evento borra a los participantes, sus preferencias y el sorteo para siempre.'
      : 'Para eliminar un evento activo primero debes cerrarlo.'),
    h('button', {
      class: 'btn danger-ghost', type: 'button', disabled: !canDelete,
      onclick: async (e) => {
        if (!(await confirmDeleteEvent(event.name))) return;
        await withBusy(e.currentTarget, async () => {
          try {
            await adminApi.deleteEvent(ctx.id);
            toast('Evento eliminado', 'success');
            navigate('#/events');
          } catch (err) { toast(err.message, 'error'); }
        });
      },
    }, '🗑️ Eliminar evento')));

  mount(root, cards);
}
