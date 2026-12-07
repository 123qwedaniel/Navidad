# 🎁 Angelito — Plataforma de intercambio de regalos secreto

Aplicación web completa para organizar un **Angelito** (intercambio de regalos secreto) de forma digital: desde la creación del evento, grupos familiares y sorteo automático, hasta el registro individual de participantes, ruleta interactiva y consulta/edición de preferencias de regalos.

---

## Tecnologías utilizadas

- **Frontend:** HTML5, CSS3 y JavaScript nativo (módulos ES, sin frameworks ni compiladores).
- **Backend:** Python 3 + Flask.
- **Base de datos:** SQLite (`database/angelito.db`) con integridad referencial, transacciones atómicas y disparadores que protegen la inalterabilidad del sorteo.

---

## Funcionalidades principales

### Administrador
- Cuenta protegida con contraseña hasheada (`scrypt`/`pbkdf2`), clave de recuperación de un solo uso y protección contra fuerza bruta.
- Creación y edición de eventos (nombre, presupuesto, moneda con `RD$` por defecto e instrucciones).
- Gestión de participantes (agregar individualmente o por lista, editar y eliminar antes del sorteo).
- Configuración de **grupos familiares / parejas** (nadie del mismo grupo se asigna entre sí) y **exclusiones individuales** (unidireccionales o recíprocas).
- **Verificación previa del sorteo** (emparejamiento máximo en grafo bipartito): detecta sorteos imposibles antes de ejecutarlos y explica exactamente qué restricción impide la combinación.
- **Sorteo automático y secreto:** asignaciones aleatorias criptográficamente seguras (`secrets`), válidas e inalterables en base de datos. El administrador **no puede ver** quién le tocó a quién desde su panel.
- Enlace único difícil de adivinar para compartir, con copiado rápido y envío directo por **WhatsApp**.
- Códigos individuales de un solo uso por participante, seguimiento de quién se registró y quién completó sus preferencias, restablecimiento de acceso y control de estado del evento (`Activo` / `Cerrado`).

### Participantes
- Vista de bienvenida del evento con presupuesto e instrucciones.
- **Primera entrada en 3 pasos:** selección de nombre + código individual de un solo uso → creación de PIN/contraseña personal → registro de preferencias de regalo.
- **Ruleta interactiva animada** que revela la asignación ya almacenada en la base de datos (nunca vuelve a sortear ni altera el resultado).
- **Accesos posteriores** con nombre y PIN para consultar a quién le tocó, revisar sus preferencias (con aviso cuando el destinatario las actualiza) y editar sus propios gustos.
- **Recuperación de acceso** mediante código de restablecimiento emitido por el organizador, conservando la asignación y las preferencias previas.

---

## Estructura del proyecto

```text
angelito/
├── frontend/
│   ├── index.html             # Página de bienvenida
│   ├── admin.html             # Panel administrativo
│   ├── participante.html      # Acceso, registro, preferencias y recuperación
│   ├── ruleta.html            # Ruleta interactiva y resultado del sorteo
│   ├── 404.html               # Página de error 404
│   ├── css/
│   │   ├── styles.css         # Estilos base, tema navideño y diseño responsive
│   │   ├── admin.css          # Estilos del panel administrativo
│   │   ├── participante.css   # Estilos de acceso y preferencias
│   │   └── ruleta.css         # Estilos de la ruleta y pantalla de resultado
│   ├── js/
│   │   ├── api.js             # Comunicación con el backend y token CSRF
│   │   ├── ui.js              # Utilidades seguras de DOM, modales, toasts, confeti y nieve
│   │   ├── main.js            # Lógica común y bienvenida
│   │   ├── admin.js           # Enrutador del panel administrativo
│   │   ├── admin/             # Módulos del panel (auth, events, event, participants, exclusions, draw, common)
│   │   ├── participante.js    # Flujo de registro, ingreso, recuperación y preferencias
│   │   └── ruleta.js          # Ruleta SVG animada y consulta de asignación
│   └── assets/
│       └── logo.svg
├── backend/
│   ├── app.py                 # Servidor Flask, cabeceras de seguridad (CSP) y servicio del frontend
│   ├── config.py              # Configuración mediante variables de entorno
│   ├── database.py            # Esquema SQLite, transacciones y triggers de inalterabilidad
│   ├── models.py              # Consultas y validaciones de entidades
│   ├── auth.py                # Hashes de contraseñas/PIN, sesiones, CSRF y límite de intentos
│   ├── lottery.py             # Algoritmo de verificación y sorteo secreto
│   ├── utils.py               # Validadores y manejo de errores
│   └── routes/
│       ├── admin.py           # Rutas de administración (/api/admin/...)
│       └── participants.py    # Rutas de participantes (/api/e/... y /api/me/...)
├── database/
│   └── angelito.db            # Base de datos SQLite (creada automáticamente al iniciar)
├── tests/
│   ├── test_lottery.py        # Pruebas del algoritmo del sorteo
│   └── test_api.py            # Pruebas de integración, seguridad y persistencia
├── requirements.txt
└── README.md
```

---

## Instalación y ejecución

### Requisitos
- **Python 3.10 o superior** (incluye `sqlite3`).

### 1. Crear el entorno virtual e instalar dependencias

En **Windows (PowerShell)**:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

En **macOS / Linux**:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Iniciar la aplicación

```bash
python -m backend.app
```

Al iniciar, la base de datos `database/angelito.db` se crea automáticamente. Abre tu navegador en:

- **Inicio:** `http://127.0.0.1:5000`
- **Panel administrativo:** `http://127.0.0.1:5000/admin`

### 3. Variables de entorno opcionales

| Variable | Valor por defecto | Descripción |
|---|---|---|
| `DB_ENGINE` | `sqlite` | Motor de base de datos: `sqlite` (local) o `mysql` (servidor Ubuntu) |
| `MYSQL_HOST` | `127.0.0.1` | Host del servidor MySQL (si `DB_ENGINE=mysql`) |
| `MYSQL_PORT` | `3306` | Puerto de MySQL |
| `MYSQL_USER` | `angelito_user` | Usuario de MySQL |
| `MYSQL_PASSWORD` | *(vacío)* | Contraseña del usuario de MySQL |
| `MYSQL_DATABASE` | `angelito` | Nombre de la base de datos en MySQL |
| `ANGELITO_HOST` | `127.0.0.1` | Dirección de escucha local |
| `ANGELITO_PORT` | `5000` | Puerto del servidor |
| `ANGELITO_DB` | `database/angelito.db` | Ruta al archivo SQLite (si `DB_ENGINE=sqlite`) |
| `ANGELITO_HTTPS` | `0` | Pon `1` detrás de HTTPS para marcar las cookies como `Secure` |
| `ANGELITO_ALLOW_ADMIN_SIGNUP` | `1` | Pon `0` en producción tras crear tu cuenta de administrador |
| `ANGELITO_TRUST_PROXY` | `0` | Pon `1` detrás de Nginx u otro proxy inverso |
| `ANGELITO_DEBUG` | `0` | Pon `1` solo para desarrollo local |

Consulta [.env.example](.env.example) como plantilla para producción en Ubuntu con MySQL.

---

## Ejecutar las pruebas

```bash
python -m unittest discover -s tests -v
```
