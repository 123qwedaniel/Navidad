/* Utilidades de interfaz: creación segura de elementos, avisos, diálogos, confeti y nieve. */

/* Crea un elemento. Los textos se insertan como nodos de texto (nunca como HTML). */
export function h(tag, props, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === 'class') el.className = value;
    else if (key === 'dataset') Object.assign(el.dataset, value);
    else if (key.startsWith('on') && typeof value === 'function') el.addEventListener(key.slice(2).toLowerCase(), value);
    else if (key === 'value') el.value = value;
    else if (value === true) el.setAttribute(key, '');
    else el.setAttribute(key, value);
  }
  appendChildren(el, children);
  return el;
}

export function appendChildren(el, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

export function mount(root, ...children) {
  root.replaceChildren();
  appendChildren(root, children);
}

export const qs = (selector, root = document) => root.querySelector(selector);

/* ------------------------------------------------------------ formato */
export function formatMoney(amount, currency) {
  if (amount === null || amount === undefined || amount === '') return 'Sin presupuesto definido';
  const n = Number(amount);
  const text = n.toLocaleString('es-DO', { minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2 });
  return `${currency} ${text}`;
}

export function formatDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return d.toLocaleDateString('es-DO', { day: 'numeric', month: 'long', year: 'numeric' }) +
    ', ' + d.toLocaleTimeString('es-DO', { hour: '2-digit', minute: '2-digit' });
}

/* ------------------------------------------------------------- avisos */
function toastHost() {
  let host = document.getElementById('toasts');
  if (!host) {
    host = h('div', { id: 'toasts', 'aria-live': 'polite' });
    document.body.append(host);
  }
  return host;
}

export function toast(message, type = 'info', ms = 4200) {
  const el = h('div', { class: `toast ${type}`, role: type === 'error' ? 'alert' : 'status' }, message);
  toastHost().append(el);
  setTimeout(() => {
    el.classList.add('out');
    setTimeout(() => el.remove(), 320);
  }, ms);
}

/* ----------------------------------------------------------- diálogos */
export function openModal(content, { onClose } = {}) {
  const previous = document.activeElement;
  const modal = h('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true' }, content);
  const backdrop = h('div', { class: 'modal-backdrop' }, modal);
  const close = (result) => {
    document.removeEventListener('keydown', onKey);
    backdrop.remove();
    if (previous && previous.focus) previous.focus();
    if (onClose) onClose(result);
  };
  const onKey = (e) => { if (e.key === 'Escape') close(false); };
  backdrop.addEventListener('mousedown', (e) => { if (e.target === backdrop) close(false); });
  document.addEventListener('keydown', onKey);
  document.body.append(backdrop);
  const focusable = modal.querySelector('input, textarea, select, button');
  if (focusable) focusable.focus();
  return { close, modal };
}

export function confirmDialog({ title, message, confirmText = 'Confirmar', cancelText = 'Cancelar', danger = false }) {
  return new Promise((resolve) => {
    const dlg = openModal(
      [
        h('h3', null, title),
        typeof message === 'string' ? h('p', { class: 'muted' }, message) : message,
        h('div', { class: 'actions' },
          h('button', { class: 'btn ghost', type: 'button', onclick: () => dlg.close(false) }, cancelText),
          h('button', { class: `btn ${danger ? '' : 'green'}`, type: 'button', onclick: () => dlg.close(true) }, confirmText)),
      ],
      { onClose: (result) => resolve(result === true) },
    );
  });
}

/* Cuadro de texto simple (renombrar, etc.). Devuelve el texto o null. */
export function promptDialog({ title, label, value = '', confirmText = 'Guardar', maxlength = 60 }) {
  return new Promise((resolve) => {
    const input = h('input', { class: 'input', type: 'text', value, maxlength, 'aria-label': label });
    const submit = () => dlg.close(input.value);
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); submit(); } });
    const dlg = openModal(
      [
        h('h3', null, title),
        h('div', { class: 'field' }, h('label', null, label), input),
        h('div', { class: 'actions' },
          h('button', { class: 'btn ghost', type: 'button', onclick: () => dlg.close(null) }, 'Cancelar'),
          h('button', { class: 'btn green', type: 'button', onclick: submit }, confirmText)),
      ],
      { onClose: (result) => resolve(typeof result === 'string' ? result : null) },
    );
    input.select();
  });
}

/* ---------------------------------------------------------- portapapeles */
export async function copyText(text, okMessage = '¡Copiado!') {
  try {
    await navigator.clipboard.writeText(text);
  } catch (err) {
    const area = h('textarea', { 'aria-hidden': 'true', readonly: true });
    area.value = text;
    document.body.append(area);
    area.select();
    try { document.execCommand('copy'); } catch (e) { /* sin soporte */ }
    area.remove();
  }
  toast(okMessage, 'success', 2200);
}

export const whatsappUrl = (text) => `https://wa.me/?text=${encodeURIComponent(text)}`;

/* ----------------------------------------------------------- botones */
export async function withBusy(button, task) {
  if (button.getAttribute('aria-busy') === 'true') return undefined;
  button.setAttribute('aria-busy', 'true');
  button.disabled = true;
  try {
    return await task();
  } finally {
    button.removeAttribute('aria-busy');
    button.disabled = false;
  }
}

export function formError(form, message) {
  let box = form.querySelector('.form-error');
  if (!message) { if (box) box.remove(); return; }
  if (!box) {
    box = h('div', { class: 'form-error', role: 'alert' });
    form.prepend(box);
  }
  box.textContent = message;
  box.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}

/* ------------------------------------------------------------ decoración */
export function addGarland(host = document.querySelector('.garland')) {
  if (!host || host.childElementCount) return;
  const colors = ['#ff4d4d', '#f2c14e', '#4ade80', '#60a5fa', '#f472b6'];
  const count = Math.max(8, Math.floor(window.innerWidth / 70));
  for (let i = 0; i < count; i++) {
    const bulb = h('span', { class: 'bulb' });
    bulb.style.left = `${(i + 0.5) * (100 / count)}%`;
    bulb.style.setProperty('--c', colors[i % colors.length]);
    bulb.style.setProperty('--d', `${(i % 5) * 0.4}s`);
    host.append(bulb);
  }
}

export function startSnow() {
  const canvas = document.getElementById('snow');
  if (!canvas || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const ctx = canvas.getContext('2d');
  let flakes = [];
  let w = 0;
  let hgt = 0;
  const resize = () => {
    w = canvas.width = window.innerWidth;
    hgt = canvas.height = window.innerHeight;
    const target = Math.min(70, Math.floor(w / 18));
    while (flakes.length < target) flakes.push(newFlake(true));
    flakes.length = target;
  };
  const newFlake = (anywhere) => ({
    x: Math.random() * w, y: anywhere ? Math.random() * hgt : -10,
    r: Math.random() * 2.6 + 0.8, s: Math.random() * 0.8 + 0.3, d: Math.random() * Math.PI * 2,
  });
  const frame = () => {
    ctx.clearRect(0, 0, w, hgt);
    ctx.fillStyle = 'rgba(255,255,255,.8)';
    for (const f of flakes) {
      f.y += f.s; f.d += 0.01; f.x += Math.sin(f.d) * 0.4;
      if (f.y > hgt + 10) Object.assign(f, newFlake(false), { x: Math.random() * w });
      ctx.beginPath();
      ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
      ctx.fill();
    }
    requestAnimationFrame(frame);
  };
  window.addEventListener('resize', resize);
  resize();
  frame();
}

export function confetti(duration = 3200) {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const canvas = h('canvas', { class: 'confetti', 'aria-hidden': 'true' });
  document.body.append(canvas);
  const ctx = canvas.getContext('2d');
  const w = (canvas.width = window.innerWidth);
  const hgt = (canvas.height = window.innerHeight);
  const colors = ['#c4262e', '#f2c14e', '#1f8450', '#ffffff', '#dc3a3f', '#f8da86'];
  const pieces = Array.from({ length: 140 }, () => ({
    x: w / 2 + (Math.random() - 0.5) * 120, y: hgt * 0.45,
    vx: (Math.random() - 0.5) * 16, vy: -Math.random() * 15 - 4,
    size: Math.random() * 8 + 5, rot: Math.random() * 6, vr: (Math.random() - 0.5) * 0.4,
    color: colors[Math.floor(Math.random() * colors.length)],
  }));
  const start = performance.now();
  const tick = (now) => {
    const elapsed = now - start;
    ctx.clearRect(0, 0, w, hgt);
    ctx.globalAlpha = Math.max(0, 1 - Math.max(0, elapsed - duration + 800) / 800);
    for (const p of pieces) {
      p.vy += 0.38; p.vx *= 0.99; p.x += p.vx; p.y += p.vy; p.rot += p.vr;
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rot);
      ctx.fillStyle = p.color;
      ctx.fillRect(-p.size / 2, -p.size / 4, p.size, p.size / 2);
      ctx.restore();
    }
    if (elapsed < duration) requestAnimationFrame(tick);
    else canvas.remove();
  };
  requestAnimationFrame(tick);
}

/* Texto con saltos de línea → párrafos seguros */
export function multiline(text) {
  return String(text || '').split('\n').filter((l) => l.trim()).map((l) => h('p', null, l));
}
