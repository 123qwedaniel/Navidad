/* Gestión de participantes: altas/bajas antes del sorteo y control de acceso después. */
import { adminApi } from '../api.js';
import {
  confirmDialog, copyText, formError, formatMoney, h, mount, openModal, promptDialog, toast, whatsappUrl, withBusy,
} from '../ui.js';
import { avatar, emptyState, findDuplicates, parseNames, shareUrl } from './common.js';

export function renderParticipants(root, ctx) {
  if (ctx.data.event.status === 'draft') renderDraftList(root, ctx);
  else renderRegistry(root, ctx);
}

async function rename(ctx, participant) {
  const name = await promptDialog({ title: 'Editar nombre', label: 'Nombre del participante', value: participant.name });
  if (name === null || name.trim() === participant.name) return;
  try {
    await adminApi.updateParticipant(ctx.id, participant.id, { name });
    toast('Nombre actualizado', 'success');
    ctx.reload();
  } catch (err) { toast(err.message, 'error'); }
}

/* ------------------------------------------------ Antes del sorteo (editable) */
function renderDraftList(root, ctx) {
  const { participants, limits } = ctx.data;
  const groups = new Map(ctx.data.groups.map((g) => [g.id, g.name]));

  const area = h('textarea', { class: 'input', id: 'new-names', rows: 3, placeholder: 'Escribe uno o varios nombres (uno por línea)', 'aria-label': 'Nuevos participantes' });
  const form = h('form', { class: 'stack', novalidate: true },
    h('div', { class: 'field' }, h('label', { for: 'new-names' }, 'Agregar participantes'), area),
    h('div', { class: 'row end' }, h('button', { class: 'btn', type: 'submit' }, '＋ Agregar')));
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    formError(form, '');
    const names = parseNames(area.value);
    if (!names.length) { formError(form, 'Escribe al menos un nombre.'); return; }
    const dups = findDuplicates(names);
    if (dups.length) { formError(form, `Nombres repetidos: ${dups.join(', ')}`); return; }
    await withBusy(form.querySelector('button[type=submit]'), async () => {
      try {
        await adminApi.addParticipants(ctx.id, names);
        toast(`${names.length} participante${names.length === 1 ? '' : 's'} agregado${names.length === 1 ? '' : 's'}`, 'success');
        ctx.reload();
      } catch (err) { formError(form, err.message); }
    });
  });

  const list = participants.length
    ? h('ul', { class: 'plist' }, participants.map((p) => h('li', { class: 'prow' },
      avatar(p.name),
      h('div', { class: 'grow' }, h('strong', null, p.name),
        p.group_id ? h('div', { class: 'small muted' }, `👨‍👩‍👧 ${groups.get(p.group_id)}`) : null),
      h('button', { class: 'btn small ghost', type: 'button', 'aria-label': `Editar ${p.name}`, onclick: () => rename(ctx, p) }, '✏️ Editar'),
      h('button', {
        class: 'btn small danger-ghost', type: 'button', 'aria-label': `Eliminar ${p.name}`,
        onclick: async () => {
          const ok = await confirmDialog({ title: `Quitar a ${p.name}`, message: 'Se eliminará de la lista y de sus exclusiones.', confirmText: 'Quitar', danger: true });
          if (!ok) return;
          try { await adminApi.deleteParticipant(ctx.id, p.id); ctx.reload(); } catch (err) { toast(err.message, 'error'); }
        },
      }, '🗑️'))))
    : emptyState('👥', 'Todavía no hay participantes', 'Agrega los nombres arriba.');

  mount(root,
    h('div', { class: 'card' }, form),
    h('div', { class: 'card' },
      h('div', { class: 'row between' },
        h('h2', null, `Participantes (${participants.length})`),
        participants.length < limits.min_participants
          ? h('span', { class: 'badge gold' }, `Mínimo ${limits.min_participants}`)
          : h('span', { class: 'badge green' }, '✓ Suficientes')),
      list));
}

/* ---------------------------------------- Después del sorteo (registro y acceso) */
function inviteMessage(ctx, p) {
  const { event } = ctx.data;
  const base = shareUrl(event.share_token);
  const link = `${base}#p=${p.id}&c=${encodeURIComponent(p.code)}${p.code_purpose === 'reset' ? '&m=recover' : ''}`;
  const budget = event.budget != null ? `\nPresupuesto: ${formatMoney(event.budget, event.currency)}` : '';
  if (p.code_purpose === 'reset') {
    return `🎁 Hola ${p.name}, restablecí tu acceso al Angelito «${event.name}».\nEntra con este enlace y elige un PIN nuevo:\n${link}\nTu código: ${p.code}`;
  }
  return `🎁 ¡Hola ${p.name}! Te invito a nuestro Angelito «${event.name}».${budget}\nEntra con este enlace personal, crea tu PIN y gira la ruleta:\n${link}\nTu código personal: ${p.code}`;
}

function statusOf(p) {
  if (p.access_reset) return h('span', { class: 'badge gold' }, '🔑 Acceso restablecido');
  if (p.registered) return h('span', { class: 'badge green' }, '✓ Registrado');
  return h('span', { class: 'badge gray' }, '⏳ Pendiente');
}

function showNewCode(ctx, participant, res) {
  const msg = inviteMessage(ctx, { ...participant, code: res.code, code_purpose: res.purpose });
  const dlg = openModal([
    h('h3', null, res.purpose === 'reset' ? 'Acceso restablecido' : 'Nuevo código generado'),
    h('p', { class: 'muted' }, `Entrega este código a ${participant.name}. ${res.purpose === 'reset' ? 'Su PIN anterior ya no funciona; deberá usar «Olvidé mi PIN».' : 'El anterior ya no sirve.'}`),
    h('div', { class: 'copy-box' }, h('code', { class: 'big-code' }, res.code),
      h('button', { class: 'btn small gold', type: 'button', onclick: () => copyText(res.code, 'Código copiado') }, 'Copiar')),
    h('div', { class: 'actions' },
      h('a', { class: 'btn whatsapp', href: whatsappUrl(msg), target: '_blank', rel: 'noopener noreferrer' }, '💬 WhatsApp'),
      h('button', { class: 'btn green', type: 'button', onclick: () => dlg.close(true) }, 'Listo')),
  ], { onClose: () => ctx.reload() });
}

function renderRegistry(root, ctx) {
  const { participants, stats } = ctx.data;
  const closed = ctx.data.event.status === 'closed';

  const rows = participants.map((p) => {
    const actions = [];
    if (p.code) {
      actions.push(
        h('a', { class: 'btn small whatsapp', href: whatsappUrl(inviteMessage(ctx, p)), target: '_blank', rel: 'noopener noreferrer', 'aria-label': `Enviar invitación a ${p.name} por WhatsApp` }, '💬'),
      );
    }
    actions.push(
      h('button', {
        class: 'btn small ghost', type: 'button',
        onclick: async () => {
          const ok = await confirmDialog({
            title: p.registered ? `Restablecer acceso de ${p.name}` : `Nuevo código para ${p.name}`,
            message: p.registered
              ? 'Su PIN actual dejará de funcionar y se cerrará su sesión. Recibirá un código nuevo para elegir otro PIN. Conservará su asignación y sus gustos.'
              : 'El código anterior dejará de funcionar y se generará uno nuevo.',
            confirmText: p.registered ? 'Restablecer acceso' : 'Generar código',
          });
          if (!ok) return;
          try { showNewCode(ctx, p, await adminApi.resetAccess(ctx.id, p.id)); } catch (err) { toast(err.message, 'error'); }
        },
      }, p.registered ? '🔑 Restablecer' : '🔄 Nuevo código'),
      h('button', { class: 'btn small ghost', type: 'button', 'aria-label': `Editar ${p.name}`, onclick: () => rename(ctx, p) }, '✏️'));

    return h('li', { class: 'prow registry' },
      avatar(p.name),
      h('div', { class: 'grow' },
        h('strong', null, p.name),
        h('div', { class: 'row small badges' }, statusOf(p),
          p.has_preferences ? h('span', { class: 'badge green' }, '🎁 Preferencias listas') : h('span', { class: 'badge gray' }, 'Sin preferencias'))),
      p.code ? h('div', { class: 'code-pill' },
        h('small', { class: 'muted' }, p.code_purpose === 'reset' ? 'Código de recuperación' : 'Código de registro'),
        h('div', { class: 'row tight' }, h('code', null, p.code),
          h('button', { class: 'btn small icon gold', type: 'button', 'aria-label': `Copiar código de ${p.name}`, onclick: () => copyText(p.code, 'Código copiado') }, '📋'))) : null,
      h('div', { class: 'row tight actions-cell' }, actions));
  });

  const pending = participants.filter((p) => p.code);
  mount(root,
    closed ? h('div', { class: 'notice warn' }, '🔒 El evento está cerrado: los participantes no pueden entrar.') : null,
    h('div', { class: 'card' },
      h('div', { class: 'row between' },
        h('h2', null, `Participantes (${stats.total})`),
        h('div', { class: 'row small' },
          h('span', { class: 'badge green' }, `${stats.registered} registrados`),
          h('span', { class: 'badge gold' }, `${stats.preferences_done} con preferencias`))),
      h('p', { class: 'muted small' }, 'Entrega a cada persona su código individual (de un solo uso). Con el botón de WhatsApp envías un enlace personal que ya incluye el código. Por privacidad, aquí no se muestran las asignaciones ni el contenido de las preferencias.'),
      pending.length ? h('button', {
        class: 'btn small gold', type: 'button',
        onclick: () => copyText(pending.map((p) => `${p.name}: ${p.code}`).join('\n'), 'Códigos copiados'),
      }, '📋 Copiar todos los códigos pendientes') : null,
      h('ul', { class: 'plist mt' }, rows)),
    h('div', { class: 'card flat' }, h('p', { class: 'small muted' }, '🔒 Los nombres, familias y exclusiones ya no se pueden modificar porque el sorteo está hecho. Sí puedes corregir la ortografía de un nombre.')));
}
