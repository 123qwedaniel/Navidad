/* Configuración de exclusiones: grupos familiares y reglas individuales. */
import { adminApi } from '../api.js';
import { confirmDialog, h, mount, promptDialog, toast, withBusy } from '../ui.js';
import { avatar, emptyState } from './common.js';

export function renderExclusions(root, ctx) {
  const { event } = ctx.data;
  if (event.status !== 'draft') {
    mount(root, h('div', { class: 'card center' },
      h('div', { class: 'big-emoji', 'aria-hidden': 'true' }, '🔒'),
      h('h2', null, 'Configuración bloqueada'),
      h('p', { class: 'lead' }, 'El sorteo ya se realizó. Para garantizar que las asignaciones sean inalterables, las familias y exclusiones ya no se pueden modificar.')));
    return;
  }
  const checkBox = h('div', { class: 'check-result' });
  mount(root,
    h('div', { class: 'notice' }, '💡 Las personas de un mismo grupo (familia, pareja, convivencia) nunca se asignarán entre sí. Además puedes crear exclusiones puntuales.'),
    groupsCard(ctx),
    individualCard(ctx),
    h('div', { class: 'card' },
      h('div', { class: 'card-title' }, h('span', { 'aria-hidden': 'true' }, '🧪'), h('h2', null, '¿Es posible el sorteo?')),
      h('p', { class: 'lead' }, 'Comprueba que exista al menos una combinación válida con las reglas actuales (no guarda nada).'),
      h('button', { class: 'btn green', type: 'button', onclick: (e) => runCheck(e.currentTarget, ctx, checkBox) }, 'Verificar ahora'),
      checkBox));
}

export async function runCheck(button, ctx, box) {
  await withBusy(button, async () => {
    try {
      const res = await adminApi.checkDraw(ctx.id);
      showCheckResult(box, res);
    } catch (err) { toast(err.message, 'error'); }
  });
}

export function showCheckResult(box, res) {
  box.replaceChildren(res.feasible
    ? h('div', { class: 'form-ok mt' }, '✅ ¡Todo en orden! Existe al menos una combinación válida de asignaciones.')
    : h('div', { class: 'form-error mt' },
      h('strong', null, '⚠️ Con estas reglas el sorteo es imposible.'),
      h('ul', { class: 'issues' }, res.issues.map((i) => h('li', null, i))),
      h('span', { class: 'small' }, 'Quita algunas exclusiones, mueve gente de grupo o agrega más participantes.')));
}

/* ------------------------------------------------------------ Grupos familiares */
function groupsCard(ctx) {
  const { participants, groups } = ctx.data;
  const byGroup = new Map(groups.map((g) => [g.id, []]));
  const ungrouped = [];
  for (const p of participants) (byGroup.has(p.group_id) ? byGroup.get(p.group_id) : ungrouped).push(p);

  const input = h('input', { class: 'input', id: 'group-name', maxlength: 60, placeholder: 'Ej. Familia Pérez', 'aria-label': 'Nombre del nuevo grupo' });
  const addForm = h('form', { class: 'input-group', novalidate: true }, input,
    h('button', { class: 'btn', type: 'submit' }, '＋ Crear grupo'));
  addForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!input.value.trim()) { toast('Escribe un nombre para el grupo', 'error'); return; }
    await withBusy(addForm.querySelector('button'), async () => {
      try { await adminApi.createGroup(ctx.id, input.value); ctx.reload(); } catch (err) { toast(err.message, 'error'); }
    });
  });

  const move = async (pid, gid) => {
    try { await adminApi.updateParticipant(ctx.id, pid, { group_id: gid }); ctx.reload(); } catch (err) { toast(err.message, 'error'); }
  };

  const groupCard = (g) => {
    const members = byGroup.get(g.id);
    const candidates = participants.filter((p) => p.group_id !== g.id);
    const select = h('select', { class: 'input', 'aria-label': `Agregar persona a ${g.name}` },
      h('option', { value: '' }, '＋ Agregar persona…'),
      candidates.map((p) => h('option', { value: p.id }, p.group_id ? `${p.name} (mover desde otro grupo)` : p.name)));
    select.addEventListener('change', () => { if (select.value) move(Number(select.value), g.id); });
    return h('div', { class: 'group' },
      h('div', { class: 'row between' },
        h('h3', null, `👨‍👩‍👧 ${g.name} `, h('span', { class: 'badge gray' }, `${members.length}`)),
        h('div', { class: 'row tight' },
          h('button', {
            class: 'btn small ghost', type: 'button',
            onclick: async () => {
              const name = await promptDialog({ title: 'Renombrar grupo', label: 'Nombre del grupo', value: g.name });
              if (!name) return;
              try { await adminApi.renameGroup(ctx.id, g.id, name); ctx.reload(); } catch (err) { toast(err.message, 'error'); }
            },
          }, '✏️'),
          h('button', {
            class: 'btn small danger-ghost', type: 'button', 'aria-label': `Eliminar grupo ${g.name}`,
            onclick: async () => {
              if (!(await confirmDialog({ title: `Eliminar «${g.name}»`, message: 'Sus miembros quedarán sin grupo (no se eliminan).', confirmText: 'Eliminar', danger: true }))) return;
              try { await adminApi.deleteGroup(ctx.id, g.id); ctx.reload(); } catch (err) { toast(err.message, 'error'); }
            },
          }, '🗑️'))),
      members.length
        ? h('div', { class: 'chips' }, members.map((p) => h('span', { class: 'chip removable' }, avatar(p.name), p.name,
          h('button', { class: 'chip-x', type: 'button', 'aria-label': `Quitar a ${p.name} del grupo`, onclick: () => move(p.id, null) }, '×'))))
        : h('p', { class: 'small muted' }, 'Aún no hay personas en este grupo.'),
      candidates.length ? h('div', { class: 'field' }, select) : null);
  };

  return h('div', { class: 'card' },
    h('div', { class: 'card-title' }, h('span', { 'aria-hidden': 'true' }, '👨‍👩‍👧'), h('h2', null, 'Grupos familiares')),
    h('p', { class: 'lead' }, 'Agrupa a quienes viven juntos o son familia cercana. Entre ellos no habrá regalos.'),
    groups.length ? h('div', { class: 'stack' }, groups.map(groupCard)) : emptyState('🏠', 'No hay grupos todavía', 'Crea uno para empezar (opcional).'),
    ungrouped.length && groups.length
      ? h('p', { class: 'small muted mt' }, `Sin grupo (${ungrouped.length}): ${ungrouped.map((p) => p.name).join(', ')}`) : null,
    h('div', { class: 'mt' }, addForm));
}

/* ------------------------------------------------------- Exclusiones individuales */
function individualCard(ctx) {
  const { participants, exclusions } = ctx.data;
  const names = new Map(participants.map((p) => [p.id, p.name]));

  const option = (p) => h('option', { value: p.id }, p.name);
  const giver = h('select', { class: 'input', id: 'ex-giver', 'aria-label': 'Persona que regala' }, h('option', { value: '' }, 'Elige a la persona…'), participants.map(option));
  const receiver = h('select', { class: 'input', id: 'ex-receiver', 'aria-label': 'Persona que no puede recibir' }, h('option', { value: '' }, 'Elige a la persona…'), participants.map(option));
  const both = h('input', { type: 'checkbox', id: 'ex-both', checked: true });
  const form = h('form', { class: 'stack', novalidate: true },
    h('div', { class: 'grid two' },
      h('div', { class: 'field' }, h('label', { for: 'ex-giver' }, 'Esta persona…'), giver),
      h('div', { class: 'field' }, h('label', { for: 'ex-receiver' }, '…no puede regalarle a'), receiver)),
    h('label', { class: 'check', for: 'ex-both' }, both, 'También en sentido contrario'),
    h('div', { class: 'row end' }, h('button', { class: 'btn', type: 'submit' }, '＋ Agregar exclusión')));
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!giver.value || !receiver.value) { toast('Elige las dos personas', 'error'); return; }
    if (giver.value === receiver.value) { toast('Elige dos personas distintas', 'error'); return; }
    await withBusy(form.querySelector('button[type=submit]'), async () => {
      try {
        await adminApi.addExclusion(ctx.id, { giver_id: Number(giver.value), receiver_id: Number(receiver.value), both: both.checked });
        ctx.reload();
      } catch (err) { toast(err.message, 'error'); }
    });
  });

  // Une pares recíprocos (A↔B) en una sola fila.
  const seen = new Set();
  const rows = [];
  for (const x of exclusions) {
    if (seen.has(x.id)) continue;
    const reverse = exclusions.find((y) => y.giver_id === x.receiver_id && y.receiver_id === x.giver_id);
    seen.add(x.id);
    if (reverse) seen.add(reverse.id);
    const ids = reverse ? [x.id, reverse.id] : [x.id];
    rows.push(h('li', { class: 'prow' },
      h('div', { class: 'grow' }, h('strong', null, names.get(x.giver_id)), reverse ? ' ↔ ' : ' ✗→ ', h('strong', null, names.get(x.receiver_id)),
        h('div', { class: 'small muted' }, reverse ? 'No se regalan entre sí' : `${names.get(x.giver_id)} no puede regalarle a ${names.get(x.receiver_id)}`)),
      h('button', {
        class: 'btn small danger-ghost', type: 'button', 'aria-label': 'Eliminar exclusión',
        onclick: async () => {
          try { for (const id of ids) await adminApi.deleteExclusion(ctx.id, id); ctx.reload(); } catch (err) { toast(err.message, 'error'); }
        },
      }, '🗑️')));
  }

  return h('div', { class: 'card' },
    h('div', { class: 'card-title' }, h('span', { 'aria-hidden': 'true' }, '🚫'), h('h2', null, 'Exclusiones individuales')),
    h('p', { class: 'lead' }, 'Para casos puntuales: por ejemplo, dos amigos que ya se regalaron el año pasado.'),
    participants.length < 2 ? emptyState('👥', 'Agrega participantes primero') : form,
    rows.length ? h('ul', { class: 'plist mt' }, rows) : null);
}
