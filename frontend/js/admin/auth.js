/* Pantalla de acceso del administrador: entrar, crear cuenta y recuperar contraseña. */
import { adminApi } from '../api.js';
import { copyText, formError, h, mount, openModal, toast, withBusy } from '../ui.js';

function showRecoveryKey(key, title, intro) {
  return new Promise((resolve) => {
    const dlg = openModal(
      [
        h('h3', null, title),
        h('p', { class: 'muted' }, intro),
        h('div', { class: 'copy-box' }, h('code', { class: 'recovery-key' }, key),
          h('button', { class: 'btn small gold', type: 'button', onclick: () => copyText(key, 'Clave copiada') }, 'Copiar')),
        h('p', { class: 'small muted mt' }, 'Es la única forma de recuperar tu cuenta si olvidas la contraseña. Solo funciona una vez.'),
        h('div', { class: 'actions' },
          h('button', { class: 'btn green', type: 'button', onclick: () => dlg.close(true) }, 'Ya la guardé')),
      ],
      { onClose: () => resolve() },
    );
  });
}

function field(label, id, attrs = {}, hint) {
  return h('div', { class: 'field' },
    h('label', { for: id }, label),
    h('input', { class: 'input', id, name: id, ...attrs }),
    hint ? h('span', { class: 'hint' }, hint) : null);
}

export function renderAuth(root, onAuthenticated, initialMode = 'login') {
  let mode = initialMode;

  const loginForm = () => {
    const form = h('form', { class: 'stack', novalidate: true },
      field('Usuario', 'username', { type: 'text', autocomplete: 'username', required: true, maxlength: 64 }),
      field('Contraseña', 'password', { type: 'password', autocomplete: 'current-password', required: true }),
      h('button', { class: 'btn block', type: 'submit' }, 'Entrar a mi panel'),
      h('p', { class: 'center small' }, h('a', { href: '#', onclick: (e) => { e.preventDefault(); setMode('recover'); } }, '¿Olvidaste tu contraseña?')));
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const btn = form.querySelector('button[type=submit]');
      formError(form, '');
      await withBusy(btn, async () => {
        try {
          await adminApi.login({ username: form.username.value.trim(), password: form.password.value });
          onAuthenticated();
        } catch (err) { formError(form, err.message); }
      });
    });
    return form;
  };

  const signupForm = () => {
    const form = h('form', { class: 'stack', novalidate: true },
      field('Tu nombre', 'display_name', { type: 'text', autocomplete: 'name', maxlength: 60, placeholder: 'Ej. Carmen Pérez' }),
      field('Usuario', 'username', { type: 'text', autocomplete: 'username', required: true, maxlength: 32 }, '3 a 32 caracteres: letras, números, punto, guion.'),
      field('Contraseña', 'password', { type: 'password', autocomplete: 'new-password', required: true, minlength: 8 }, 'Mínimo 8 caracteres.'),
      field('Repite la contraseña', 'password2', { type: 'password', autocomplete: 'new-password', required: true }),
      h('button', { class: 'btn block', type: 'submit' }, 'Crear mi cuenta'));
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      formError(form, '');
      if (form.password.value !== form.password2.value) { formError(form, 'Las contraseñas no coinciden.'); return; }
      await withBusy(form.querySelector('button[type=submit]'), async () => {
        try {
          const res = await adminApi.signup({
            username: form.username.value.trim(),
            display_name: form.display_name.value.trim() || undefined,
            password: form.password.value,
          });
          await showRecoveryKey(res.recovery_key, '🔑 Guarda tu clave de recuperación', 'Anótala en un lugar seguro. La necesitarás si olvidas tu contraseña.');
          onAuthenticated();
        } catch (err) { formError(form, err.message); }
      });
    });
    return form;
  };

  const recoverForm = () => {
    const form = h('form', { class: 'stack', novalidate: true },
      h('p', { class: 'muted' }, 'Usa la clave de recuperación que recibiste al crear tu cuenta para elegir una contraseña nueva.'),
      field('Usuario', 'username', { type: 'text', autocomplete: 'username', required: true }),
      field('Clave de recuperación', 'recovery_key', { type: 'text', autocomplete: 'off', required: true, placeholder: 'XXXX-XXXX-XXXX-XXXX', class: 'input code' }),
      field('Nueva contraseña', 'new_password', { type: 'password', autocomplete: 'new-password', required: true, minlength: 8 }),
      h('button', { class: 'btn block', type: 'submit' }, 'Restablecer contraseña'),
      h('p', { class: 'center small' }, h('a', { href: '#', onclick: (e) => { e.preventDefault(); setMode('login'); } }, 'Volver a entrar')));
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      formError(form, '');
      await withBusy(form.querySelector('button[type=submit]'), async () => {
        try {
          const res = await adminApi.recover({
            username: form.username.value.trim(),
            recovery_key: form.recovery_key.value,
            new_password: form.new_password.value,
          });
          await showRecoveryKey(res.recovery_key, '🔑 Tu nueva clave de recuperación', 'La anterior ya no funciona. Guarda esta nueva clave.');
          toast('Contraseña actualizada', 'success');
          onAuthenticated();
        } catch (err) { formError(form, err.message); }
      });
    });
    return form;
  };

  const body = h('div');
  const setMode = (next) => {
    mode = next;
    const titles = { login: 'Bienvenido, organizador', signup: 'Crea tu cuenta de organizador', recover: 'Recuperar acceso' };
    const makers = { login: loginForm, signup: signupForm, recover: recoverForm };
    const tabs = h('div', { class: 'tabs', role: 'tablist' },
      ['login', 'signup'].map((m) => h('button', {
        class: 'tab', type: 'button', role: 'tab', 'aria-selected': String(mode === m), onclick: () => setMode(m),
      }, m === 'login' ? 'Entrar' : 'Crear cuenta')));
    mount(body,
      mode === 'recover' ? null : tabs,
      h('h2', { class: 'mt' }, titles[mode]),
      makers[mode]());
    const first = body.querySelector('input');
    if (first) first.focus({ preventScroll: true });
  };

  mount(root, h('div', { class: 'container narrow' }, h('div', { class: 'card' }, h('div', { class: 'center' }, h('div', { class: 'gift-big small-gift', 'aria-hidden': 'true' }, '🎄')), body)));
  setMode(mode);
}
