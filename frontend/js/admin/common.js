/* Piezas y utilidades compartidas por las pantallas del panel. */
import { h } from '../ui.js';

export const CURRENCIES = ['RD$', 'US$', '€', 'MX$', 'COP$', 'ARS$', 'CLP$', 'PEN S/', '£', 'Q', 'L', 'C$', 'B/.', '₡', 'Bs'];

export const STATUS = {
  draft: { label: 'En configuración', cls: 'gold' },
  active: { label: 'Activo', cls: 'green' },
  closed: { label: 'Cerrado', cls: 'gray' },
};

export const statusBadge = (status) => h('span', { class: `badge ${STATUS[status].cls}` }, STATUS[status].label);

export const shareUrl = (token) => `${location.origin}/e/${token}`;

export const loadingView = (text = 'Cargando…') =>
  h('div', { class: 'loading' }, h('span', { class: 'spinner' }), h('span', null, text));

export const navigate = (hash) => { location.hash = hash; };

export function currencySelect(selected = 'RD$', id = 'currency') {
  return h('select', { class: 'input', id, name: 'currency' },
    CURRENCIES.map((c) => h('option', { value: c, selected: c === selected }, c)));
}

/* Convierte un texto con nombres (una línea o coma por nombre) en una lista limpia. */
export function parseNames(text) {
  return String(text || '')
    .split(/[\n,;]+/)
    .map((n) => n.replace(/\s+/g, ' ').trim())
    .filter(Boolean);
}

export function findDuplicates(names) {
  const seen = new Set();
  const dups = new Set();
  for (const n of names) {
    const key = n.toLocaleLowerCase();
    if (seen.has(key)) dups.add(n);
    seen.add(key);
  }
  return [...dups];
}

export const initialOf = (name) => (name.trim()[0] || '?').toUpperCase();

export function avatar(name) {
  const colors = ['#c4262e', '#1f8450', '#d99a1c', '#2f6fb0', '#8e44ad', '#16897d'];
  let hash = 0;
  for (const ch of name) hash = (hash * 31 + ch.codePointAt(0)) % 997;
  const el = h('span', { class: 'avatar', 'aria-hidden': 'true' }, initialOf(name));
  el.style.background = colors[hash % colors.length];
  return el;
}

export function emptyState(emoji, title, text) {
  return h('div', { class: 'empty' },
    h('span', { class: 'big-emoji', 'aria-hidden': 'true' }, emoji),
    h('strong', null, title),
    text ? h('p', { class: 'small' }, text) : null);
}
