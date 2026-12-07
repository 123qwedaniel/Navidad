/* Ruleta interactiva y resultado. La ruleta SOLO revela la asignación ya guardada en el servidor. */
import { ApiError, participantApi, setCsrf } from './api.js';
import {
  addGarland, confetti, formatDate, formatMoney, h, mount, multiline, startSnow, toast,
} from './ui.js';

addGarland();
startSnow();

const root = document.getElementById('app');
const sessionActions = document.getElementById('session-actions');
const SVG_NS = 'http://www.w3.org/2000/svg';
const SPIN_MS = 6200;
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;

const COLORS = [
  { bg: '#c4262e', fg: '#ffffff' },
  { bg: '#1f8450', fg: '#ffffff' },
  { bg: '#f2c14e', fg: '#3b2a00' },
  { bg: '#0c3b2a', fg: '#ffffff' },
];

let me = null;
let currentRotation = 0;

/* ------------------------------------------------------------------ sesión */
function eventPath() {
  let saved = null;
  try { saved = localStorage.getItem('angelito:lastEvent'); } catch (err) { /* opcional */ }
  return me ? `/e/${encodeURIComponent(me.event.token)}` : saved ? `/e/${encodeURIComponent(saved)}` : '/';
}

function renderSessionActions() {
  sessionActions.replaceChildren();
  if (!me) return;
  sessionActions.append(
    h('span', { class: 'hello' }, `Hola, ${me.participant.name}`),
    h('button', {
      class: 'btn small light', type: 'button',
      onclick: async () => {
        try { await participantApi.logout(); } catch (err) { /* ya cerrada */ }
        setCsrf(null);
        window.location.href = eventPath();
      },
    }, 'Salir'));
}

function showMessage(emoji, title, text, actions) {
  mount(root, h('div', { class: 'card center' },
    h('div', { class: 'big-emoji', 'aria-hidden': 'true' }, emoji),
    h('h2', null, title),
    h('p', { class: 'lead' }, text),
    h('div', { class: 'row center-row' }, actions)));
}

/* ------------------------------------------------------------------ ruleta */
function polar(radius, angleDeg) {
  const a = (angleDeg * Math.PI) / 180;
  return [radius * Math.sin(a), -radius * Math.cos(a)];
}

function svgEl(tag, attrs = {}, text) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (text !== undefined) el.textContent = text;
  return el;
}

function buildWheel(names) {
  const n = names.length;
  const seg = 360 / n;
  const svg = svgEl('svg', { viewBox: '-100 -100 200 200', class: 'wheel', role: 'img', 'aria-label': 'Ruleta con los nombres de los participantes' });
  svg.append(svgEl('circle', { r: '99', fill: '#e3a72f' }), svgEl('circle', { r: '95', fill: '#7a1319' }));

  names.forEach((name, i) => {
    let color = COLORS[i % COLORS.length];
    if (i === n - 1 && n > 1 && color === COLORS[0]) color = COLORS[2];
    const [x1, y1] = polar(88, i * seg);
    const [x2, y2] = polar(88, (i + 1) * seg);
    svg.append(svgEl('path', {
      d: `M0 0 L${x1.toFixed(3)} ${y1.toFixed(3)} A88 88 0 ${seg > 180 ? 1 : 0} 1 ${x2.toFixed(3)} ${y2.toFixed(3)} Z`,
      fill: color.bg, stroke: 'rgba(255,255,255,.55)', 'stroke-width': '.6',
    }));
    const fontSize = n <= 6 ? 8.5 : n <= 10 ? 7 : n <= 16 ? 5.6 : n <= 24 ? 4.4 : 3.4;
    const max = n <= 8 ? 14 : n <= 16 ? 12 : 10;
    const label = name.length > max ? `${name.slice(0, max - 1)}…` : name;
    const mid = (i + 0.5) * seg;
    svg.append(svgEl('text', {
      x: '82', y: '0', transform: `rotate(${mid - 90})`, 'text-anchor': 'end', 'dominant-baseline': 'central',
      fill: color.fg, 'font-size': String(fontSize), 'font-weight': '700', 'font-family': 'Georgia, serif',
    }, label));
  });

  // Luces del borde
  const lights = Math.max(16, Math.min(36, n * 2));
  for (let i = 0; i < lights; i++) {
    const [x, y] = polar(97, (i + 0.5) * (360 / lights));
    svg.append(svgEl('circle', { cx: x.toFixed(2), cy: y.toFixed(2), r: '1.7', fill: i % 2 ? '#fff6d2' : '#ffffff', class: `bulb-dot ${i % 2 ? 'odd' : ''}` }));
  }
  return { svg, seg };
}

function spinTo(svg, index, seg) {
  const center = (index + 0.5) * seg;
  const jitter = (Math.random() - 0.5) * seg * 0.7;
  const base = currentRotation - (currentRotation % 360);
  const spins = reducedMotion ? 1 : 6;
  const duration = reducedMotion ? 200 : SPIN_MS;
  currentRotation = base + 360 * spins + (360 - center) + jitter;
  svg.style.transition = `transform ${duration}ms cubic-bezier(.12,.62,.06,1)`;
  svg.style.transform = `rotate(${currentRotation}deg)`;
  return new Promise((resolve) => {
    let done = false;
    const finish = () => { if (!done) { done = true; resolve(); } };
    svg.addEventListener('transitionend', finish, { once: true });
    setTimeout(finish, duration + 350);
  });
}

async function renderWheel(replay = false) {
  mount(root, h('div', { class: 'loading' }, h('span', { class: 'spinner' }), h('span', null, 'Preparando la ruleta…')));
  let data;
  try {
    data = await participantApi.roulette();
  } catch (err) {
    handleError(err);
    return;
  }
  const names = data.names;
  if (names.length < 2) { showMessage('🤔', 'Faltan participantes', 'La ruleta necesita al menos tres personas en el evento.', []); return; }
  const { svg, seg } = buildWheel(names);
  svg.style.transform = `rotate(${currentRotation}deg)`;

  const button = h('button', { class: 'btn gold big spin-btn', type: 'button' }, replay ? '🎡 Girar otra vez' : '🎁 Descubrir a quién me tocó');
  const status = h('p', { class: 'wheel-status', role: 'status' }, replay ? 'Tu asignación no cambia: ¡es solo para divertirte!' : 'Toca el botón y deja que la ruleta decida… ¡o más bien, que lo revele!');

  button.addEventListener('click', async () => {
    button.disabled = true;
    button.textContent = '🎡 Girando…';
    status.textContent = 'Girando… ¡cruza los dedos! 🤞';
    let result;
    try {
      result = await participantApi.reveal();
    } catch (err) {
      button.disabled = false;
      button.textContent = '🎁 Descubrir a quién me tocó';
      handleError(err);
      return;
    }
    let index = names.indexOf(result.recipient.name);
    if (index < 0) index = 0;
    await spinTo(svg, index, seg);
    if (navigator.vibrate) navigator.vibrate(120);
    status.textContent = `¡Tu Angelito es ${result.recipient.name}!`;
    wheelBox.classList.add('landed');
    confetti();
    await new Promise((r) => setTimeout(r, reducedMotion ? 300 : 1700));
    me.participant.revealed = true;
    renderResult(result);
    participantApi.assignmentSeen().catch(() => {});
  });

  const wheelBox = h('div', { class: 'wheel-box' },
    h('div', { class: 'pointer', 'aria-hidden': 'true' }),
    svg,
    h('div', { class: 'hub', 'aria-hidden': 'true' }, '🎁'));

  mount(root, h('section', { class: 'card roulette-card' },
    h('p', { class: 'eyebrow' }, me.event.name),
    h('h1', null, replay ? 'La ruleta de tu Angelito' : '¡Es hora de descubrir a tu Angelito!'),
    wheelBox, status, button,
    replay ? h('p', null, h('a', { href: '#', onclick: (e) => { e.preventDefault(); loadResult(); } }, 'Ver mi resultado')) : null));
}

/* --------------------------------------------------------------- resultado */
function preferenceItems(result) {
  const prefs = result.preferences;
  const icons = { likes: '🎁', avoids: '🚫', colors: '🎨', hobbies: '⚽', interests: '✨', foods: '🍰', notes: '💬' };
  return Object.entries(prefs)
    .filter(([, value]) => value && value.trim())
    .map(([key, value]) => h('div', { class: `pref-item ${key === 'avoids' ? 'avoid' : ''}` },
      h('h3', null, `${icons[key] || '•'} ${result.labels[key] || key}`), multiline(value)));
}

function renderResult(result) {
  const prefsBlock = result.preferences
    ? h('div', { class: 'stack' },
      h('div', { class: 'row between' }, h('h2', null, 'Lo que le gusta'),
        result.preferences_changed_since_last_visit
          ? h('span', { class: 'badge red pulse' }, '✨ ¡Actualizó sus gustos!')
          : result.preferences_updated_at ? h('span', { class: 'badge gray' }, `Actualizado: ${formatDate(result.preferences_updated_at)}`) : null),
      result.preferences_changed_since_last_visit && result.preferences_updated_at
        ? h('p', { class: 'small muted' }, `Cambió sus preferencias el ${formatDate(result.preferences_updated_at)}, después de tu última visita.`) : null,
      h('div', { class: 'pref-grid' }, preferenceItems(result)))
    : h('div', { class: 'empty-prefs' },
      h('div', { class: 'big-emoji', 'aria-hidden': 'true' }, '🕐'),
      h('strong', null, 'Todavía no ha registrado sus gustos'),
      h('p', { class: 'small muted' }, 'Vuelve en unos días: cuando los complete, aparecerán aquí y te avisaremos si los actualiza.'));

  mount(root,
    h('section', { class: 'card result-card' },
      h('p', { class: 'eyebrow' }, 'Tu Angelito es'),
      h('div', { class: 'reveal-name' }, h('span', { class: 'sparkle', 'aria-hidden': 'true' }, '🎅'), h('h1', null, result.recipient.name)),
      h('p', { class: 'secret' }, '🤫 ¡Es un secreto hasta el día de la entrega!'),
      h('div', { class: 'budget-pill' }, `💰 Presupuesto: ${formatMoney(me.event.budget, me.event.currency)}`)),
    h('section', { class: 'card' }, prefsBlock),
    me.event.description
      ? h('section', { class: 'card flat' }, h('h3', null, '📜 Instrucciones del evento'), multiline(me.event.description)) : null,
    h('div', { class: 'row center-row mt' },
      h('a', { class: 'btn gold', href: `${eventPath()}#preferencias` }, '✏️ Mis preferencias'),
      h('button', { class: 'btn ghost-light', type: 'button', onclick: () => renderWheel(true) }, '🎡 Ver la ruleta otra vez')));
}

async function loadResult() {
  mount(root, h('div', { class: 'loading' }, h('span', { class: 'spinner' }), h('span', null, 'Cargando tu resultado…')));
  try {
    const result = await participantApi.assignment();
    renderResult(result);
    participantApi.assignmentSeen().catch(() => {});
  } catch (err) {
    if (err instanceof ApiError && err.data && err.data.needs_reveal) { renderWheel(false); return; }
    handleError(err);
  }
}

function handleError(err) {
  if (err instanceof ApiError && err.status === 401) {
    showMessage('🔐', 'Inicia sesión para continuar', 'Tu sesión terminó o aún no has entrado.',
      h('a', { class: 'btn', href: eventPath() }, 'Ir a mi Angelito'));
  } else if (err instanceof ApiError && err.status === 403) {
    showMessage('🔒', 'Este Angelito está cerrado', err.message, h('a', { class: 'btn', href: '/' }, 'Ir al inicio'));
  } else {
    toast(err.message, 'error');
    showMessage('😕', 'Algo salió mal', err.message, h('button', { class: 'btn', type: 'button', onclick: () => location.reload() }, 'Reintentar'));
  }
}

async function init() {
  try {
    me = await participantApi.me();
    setCsrf(me.csrf);
  } catch (err) {
    handleError(err);
    return;
  }
  renderSessionActions();
  if (me.event.status === 'closed') {
    handleError(new ApiError(403, { error: 'El organizador cerró el acceso a este evento.' }));
    return;
  }
  if (me.event.status === 'draft') {
    showMessage('⏳', 'El sorteo aún no se ha realizado', 'Vuelve cuando el organizador te avise.', []);
    return;
  }
  if (me.participant.revealed && location.hash !== '#ruleta') loadResult();
  else renderWheel(false);
}

init();
