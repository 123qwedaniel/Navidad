/* Confirmación y ejecución del sorteo. */
import { adminApi, ApiError } from '../api.js';
import { confetti, confirmDialog, formatDate, h, mount, toast, withBusy } from '../ui.js';
import { loadingView, navigate } from './common.js';
import { showCheckResult } from './exclusions.js';

export async function renderDraw(root, ctx) {
  const { event, participants, groups, exclusions, limits } = ctx.data;

  if (event.status !== 'draft') {
    mount(root, h('div', { class: 'card center' },
      h('div', { class: 'big-emoji', 'aria-hidden': 'true' }, '🎉'),
      h('h2', null, 'Sorteo realizado'),
      h('p', { class: 'lead' }, `El ${formatDate(event.drawn_at)}. Las asignaciones están guardadas de forma inalterable y nadie puede consultarlas desde este panel.`),
      h('a', { class: 'btn', href: `#/events/${ctx.id}/overview` }, 'Ver enlace para compartir')));
    return;
  }

  mount(root, loadingView('Verificando que el sorteo sea posible…'));
  let report;
  try {
    report = await adminApi.checkDraw(ctx.id);
  } catch (err) {
    mount(root, h('div', { class: 'form-error' }, err.message));
    return;
  }

  const result = h('div', { class: 'check-result' });
  showCheckResult(result, report);

  const agree = h('input', { type: 'checkbox', id: 'agree' });
  const button = h('button', { class: 'btn big', type: 'button', disabled: true }, '🎲 Realizar el sorteo');
  const sync = () => { button.disabled = !(report.feasible && agree.checked); };
  agree.addEventListener('change', sync);

  button.addEventListener('click', async () => {
    const ok = await confirmDialog({
      title: '¿Realizar el sorteo ahora?',
      message: 'Se asignará a cada persona su Angelito y el resultado quedará guardado sin poder modificarse. Después no podrás cambiar participantes, familias ni exclusiones.',
      confirmText: 'Sí, sortear',
    });
    if (!ok) return;
    await withBusy(button, async () => {
      try {
        await adminApi.draw(ctx.id);
        confetti();
        toast('¡Sorteo realizado! Ahora comparte el enlace y los códigos.', 'success', 6000);
        navigate(`#/events/${ctx.id}/overview`);
      } catch (err) {
        if (err instanceof ApiError && err.status === 422) {
          report = { feasible: false, issues: err.data.issues && err.data.issues.length ? err.data.issues : [err.message] };
          showCheckResult(result, report);
          sync();
        } else {
          toast(err.message, 'error');
        }
      }
    });
  });

  mount(root,
    h('div', { class: 'card' },
      h('div', { class: 'card-title' }, h('span', { 'aria-hidden': 'true' }, '🎲'), h('h2', null, 'Confirmar el sorteo')),
      h('div', { class: 'grid three summary' },
        h('div', { class: 'stat' }, h('strong', null, participants.length), h('span', null, 'Participantes')),
        h('div', { class: 'stat' }, h('strong', null, groups.length), h('span', null, 'Grupos familiares')),
        h('div', { class: 'stat' }, h('strong', null, exclusions.length), h('span', null, 'Exclusiones'))),
      participants.length < limits.min_participants ? null : h('p', { class: 'small muted mt' }, 'Reglas aplicadas: nadie se regala a sí mismo, los miembros de un grupo no se asignan entre sí, se respetan las exclusiones y cada persona da y recibe exactamente un regalo.'),
      result),
    report.feasible
      ? h('div', { class: 'card' },
        h('h3', null, 'Antes de continuar'),
        h('ul', { class: 'checklist' },
          h('li', null, 'El resultado se guarda en la base de datos y es secreto: ni tú podrás verlo.'),
          h('li', null, 'Se generará un código individual y de un solo uso para cada participante.'),
          h('li', null, 'No se podrán agregar ni quitar participantes, ni cambiar exclusiones.')),
        h('label', { class: 'check', for: 'agree' }, agree, 'Revisé la lista de participantes y las exclusiones.'),
        h('div', { class: 'row end mt' }, h('a', { class: 'btn ghost', href: `#/events/${ctx.id}/exclusions` }, 'Volver a exclusiones'), button))
      : h('div', { class: 'card center' },
        h('p', { class: 'lead' }, 'Corrige el problema para poder realizar el sorteo.'),
        h('div', { class: 'row' }, h('a', { class: 'btn', href: `#/events/${ctx.id}/exclusions` }, 'Modificar exclusiones'),
          h('a', { class: 'btn ghost', href: `#/events/${ctx.id}/participants` }, 'Participantes'))));
}
