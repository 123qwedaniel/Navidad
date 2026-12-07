/* Código común a todas las páginas + lógica de la página de bienvenida. */
import { addGarland, startSnow, toast } from './ui.js';

addGarland();
startSnow();

const year = document.getElementById('year');
if (year) year.textContent = new Date().getFullYear();

/* "Tengo un enlace": acepta el enlace completo o solo el código del enlace */
const linkForm = document.getElementById('link-form');
if (linkForm) {
  linkForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const raw = new FormData(linkForm).get('link').toString().trim();
    let token = raw;
    try {
      const url = new URL(raw);
      const match = url.pathname.match(/\/e\/([^/]+)/);
      token = match ? match[1] : '';
    } catch (err) {
      const match = raw.match(/\/e\/([^/?#\s]+)/);
      if (match) token = match[1];
    }
    if (!/^[A-Za-z0-9_-]{10,100}$/.test(token)) {
      toast('Ese enlace no parece válido. Pega el enlace completo que te compartió el organizador.', 'error');
      return;
    }
    window.location.href = `/e/${encodeURIComponent(token)}`;
  });
}
