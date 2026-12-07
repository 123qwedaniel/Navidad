/* Lista de eventos y pantalla de creación de evento. */
import { adminApi } from '../api.js';
import { confirmDialog, formError, formatMoney, h, mount, toast, withBusy } from '../ui.js';
import { currencySelect, emptyState, findDuplicates, loadingView, navigate, parseNames, statusBadge } from './common.js';

export async function renderEventList(root) {
  mount(root, loadingView());
  const { events } = await adminApi.events();

  const cards = events.map((ev) => h('a', { class: 'event-card', href: `#/events/${ev.id}/overview` },
    h('div', { class: 'row between' }, h('h3', null, ev.name), statusBadge(ev.status)),
    h('p', { class: 'muted small' }, `Presupuesto: ${formatMoney(ev.budget, ev.currency)}`),
    h('div', { class: 'row small' },
      h('span', { class: 'chip' }, `👥 ${ev.total} participantes`),
      ev.status === 'draft' ? h('span', { class: 'chip' }, '⚙️ Sin sortear') : h('span', { class: 'chip' }, `✅ ${ev.registered}/${ev.total} registrados`))));

  mount(root,
    h('div', { class: 'row between page-head' },
      h('h1', { class: 'on-dark' }, 'Mis Angelitos'),
      h('a', { class: 'btn gold', href: '#/events/new' }, '＋ Crear un Angelito')),
    events.length
      ? h('div', { class: 'grid two' }, cards)
      : h('div', { class: 'card' }, emptyState('🎁', 'Aún no tienes ningún Angelito', 'Crea tu primer evento para empezar a organizar el intercambio.'),
        h('div', { class: 'center' }, h('a', { class: 'btn', href: '#/events/new' }, 'Crear mi primer Angelito'))));
}

export function renderCreateEvent(root) {
  const counter = h('span', { class: 'hint' }, '0 participantes');
  const names = h('textarea', {
    class: 'input', id: 'participants', rows: 7, placeholder: 'María\nJuan\nPedro\nCarlos\nAna',
  });
  names.addEventListener('input', () => {
    const list = parseNames(names.value);
    const dups = findDuplicates(list);
    counter.textContent = `${list.length} participante${list.length === 1 ? '' : 's'}` +
      (dups.length ? ` · ⚠️ Repetidos: ${dups.join(', ')}` : '') +
      (list.length && list.length < 3 ? ' · se necesitan al menos 3 para sortear' : '');
  });

  const form = h('form', { class: 'stack', novalidate: true },
    h('div', { class: 'field' }, h('label', { for: 'name' }, 'Nombre del Angelito'),
      h('input', { class: 'input', id: 'name', name: 'name', required: true, maxlength: 80, placeholder: 'Ej. Angelito Familia Pérez 2026' })),
    h('div', { class: 'grid two' },
      h('div', { class: 'field' }, h('label', { for: 'budget' }, 'Presupuesto máximo o recomendado'),
        h('input', { class: 'input', id: 'budget', name: 'budget', type: 'number', min: '0', step: '0.01', inputmode: 'decimal', placeholder: '1000' })),
      h('div', { class: 'field' }, h('label', { for: 'currency' }, 'Moneda'), currencySelect('RD$'))),
    h('div', { class: 'field' }, h('label', { for: 'description' }, 'Descripción o instrucciones'),
      h('textarea', { class: 'input', id: 'description', name: 'description', maxlength: 1000, rows: 4, placeholder: 'Fecha y lugar de entrega, reglas, sugerencias…' })),
    h('div', { class: 'field' },
      h('label', { for: 'participants' }, 'Participantes (uno por línea)'), names, counter,
      h('span', { class: 'hint' }, 'Puedes agregar, editar o quitar participantes después, antes de hacer el sorteo.')),
    h('div', { class: 'row end' },
      h('a', { class: 'btn ghost', href: '#/events' }, 'Cancelar'),
      h('button', { class: 'btn', type: 'submit' }, '🎄 Crear Angelito')));

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    formError(form, '');
    const list = parseNames(names.value);
    const dups = findDuplicates(list);
    if (dups.length) { formError(form, `Hay nombres repetidos: ${dups.join(', ')}. Usa un apellido o inicial para distinguirlos.`); return; }
    await withBusy(form.querySelector('button[type=submit]'), async () => {
      try {
        const res = await adminApi.createEvent({
          name: form.name.value.trim(),
          budget: form.budget.value === '' ? null : Number(form.budget.value),
          currency: form.currency.value,
          description: form.description.value.trim(),
          participants: list,
        });
        toast('¡Angelito creado! Ahora configura las exclusiones.', 'success');
        navigate(`#/events/${res.id}/overview`);
      } catch (err) { formError(form, err.message); }
    });
  });

  mount(root, h('div', { class: 'container medium' },
    h('a', { class: 'back-link', href: '#/events' }, '← Mis Angelitos'),
    h('div', { class: 'card' },
      h('div', { class: 'card-title' }, h('span', { class: 'emoji-title', 'aria-hidden': 'true' }, '🎅'), h('h1', null, 'Crear un Angelito')),
      form)));
  form.name.focus({ preventScroll: true });
}

export async function confirmDeleteEvent(name) {
  return confirmDialog({
    title: 'Eliminar este evento',
    message: `Se borrarán «${name}», sus participantes, preferencias y el sorteo. Esta acción no se puede deshacer.`,
    confirmText: 'Sí, eliminar',
    danger: true,
  });
}
