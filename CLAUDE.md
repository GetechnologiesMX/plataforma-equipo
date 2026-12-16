# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Qué es este repo

Es el repo padre de toda la plataforma "Campus". Fija la versión de Tutor (`requirements.txt`) y reúne los plugins de Tutor, la configuración y el código propio del equipo (como submódulos de Git). Open edX corre con Tutor. Todo se maneja con `make`, que usa el venv y la carpeta de Tutor de este repo, así que no hace falta activar ningún venv. El README es el manual completo de operación. La documentación, los commits y los textos de la interfaz van en español.

| Ruta | Qué es |
| --- | --- |
| `src/campus-cms` | Submódulo. "CMS del contador" en Django + DRF: catálogo, precios, órdenes y cobros con Stripe. Corre en su propio contenedor de Tutor, `campus-cms` (puerto 8010) |
| `src/front-campus` | Submódulo (repo `campus-web`). Sitio público "Campus" en Nuxt 4, con el área `/admin` para contadores. Está dividido en capas de Nuxt dentro de `layers/` (admin, auth, courses…) |
| `src/openedx-course-payments` | Submódulo. App de Django instalada dentro del LMS: bloquea las inscripciones sin pago y manda las páginas "About" del LMS a Campus |
| `tutor-plugins/` | Plugins de Tutor del equipo. Cada `.py` o `.yml` que esté aquí se activa solo. `campuscms.py` y `coursepayments.py` son enlaces a la carpeta `tutor/` de sus submódulos |
| `config/` | `plugins.txt` (plugins de la comunidad), `mounts.txt` (código montado dentro del LMS), `tutor.env` (configuración compartida sin secretos) e `images.<ambiente>.env` (etiquetas de imagen de cada servidor) |
| `scripts/` | Lo que hace cada target de `make`. La lógica común está en `scripts/common.sh` |
| `src/frontend-app-*` | Copias locales de MFEs para pruebas. Git las ignora |

Cada submódulo tiene su propio README con el detalle.

## Arquitectura entre repos

- **Quién es dueño de qué datos:**
  - El CMS manda en todo lo comercial: qué cursos se venden, precio, imágenes, descripción, órdenes y pagos.
  - Open edX manda en usuarios y login, contenido, inscripciones y progreso.
  - Los dos se enlazan por la clave del curso (`course-v1:Campus+CODIGO+PERIODO`).
  - Un curso creado directo en Studio no aparece en Campus hasta que se "toma" en `/admin/cursos/nuevo`.
- **Login:** nadie tiene contraseña en el CMS. La gente inicia sesión en el LMS. El servidor de Campus junta las dos cookies `edx-jwt` en el encabezado `Authorization: JWT` y reenvía `/api/admin/*` al CMS. El rol "Contador" se da en el CMS (es un grupo de Django que se asigna con el comando `contador`), no con el staff de Open edX.
- **Cómo habla el CMS con Open edX:**
  - Usa la cuenta de servicio `campus_cms_worker`, con credenciales de cliente OAuth. `make setup` y `make update` la crean mediante `CLI_DO_INIT_TASKS`.
  - Crea los cursos con la API de Studio.
  - Cuando llega el webhook de Stripe (`/api/v1/webhooks/stripe/`), da el acceso con la API de inscripciones del LMS.
  - Si dar un acceso falla, `reconcile_orders` lo vuelve a intentar.
- **Plugin del LMS:** un filtro de inscripción bloquea las inscripciones sin pago. Si algo falla, bloquea (fail-closed). Sí deja pasar al equipo del curso y las inscripciones que pide un staff global. Un reembolso da de baja al alumno.
- **Editar contenido desde Campus** (`/admin` → *Contenido*): llama a Studio con el usuario que inició sesión, así que solo pueden editar los autores del curso y el staff. Los videos que se suben los guarda y los sirve Campus (en local, en `src/front-campus/.data/videos`).
- **Look de Open edX:**
  - `campusmenu.py` (header, footer y menú) y `campusidioma.py` (cookie de idioma es-419 y arreglos en `tutor-plugins/traducciones/es_419.json`) se compilan en la imagen `mfe`.
  - `campustheme.py` pone los colores de Paragon desde `src/front-campus/public/theme/campus-paragon.css`. Es solo configuración del LMS, no va en ninguna imagen.
  - `campuslms.py` reemplaza las plantillas de Indigo en las páginas clásicas del LMS (`tutor-plugins/campuslms/indigo/`).

## Ambientes

`CAMPUS_ENV` en `.env` elige el ambiente, y `scripts/common.sh` saca todo lo demás de ese valor:

- `local` usa `tutor dev` (`MODE=dev`). Su Tutor vive en `.tutor-dev/` y el código se monta desde `src/`.
- `dev`, `qa` y `prod` usan `tutor local` (`MODE=local`) en un servidor. Su Tutor vive en `.tutor/`. Usan imágenes ya construidas que bajan del registro privado (`CAMPUS_DOCKER_REGISTRY`) y no montan código.

Cuidado: `MODE` es el comando de Tutor (`dev` o `local`), no el nombre del ambiente.

`.env` es una copia de la plantilla `.env.<ambiente>` con las llaves llenas. La configuración se junta en este orden y gana el último: `config/tutor.env`, luego `config/images.<ambiente>.env` (solo en servidores) y al final `.env`. Se aplica con `tutor config save --set`. Las claves `NUXT_*` no son configuración de Tutor: `make front` se las pasa a Nuxt.

`.gitignore` tiene `.env*`. Por eso las plantillas `.env.<ambiente>` hoy no están en Git, aunque el README diga que sí (`git ls-files` solo muestra los `config/*.env`).

Los comandos se detienen si `.env` y la carpeta de Tutor instalada no son del mismo ambiente.

URLs en local:

- LMS: http://local.openedx.io:8000
- Studio: http://studio.local.openedx.io:8001
- Campus: http://www.local.openedx.io:3000
- CMS: http://campus-cms.local.openedx.io:8010/api/health/

Campus tiene que estar en `www.` + `LMS_HOST`, porque lee las cookies de sesión del LMS.

## Comandos

```bash
make                       # ver la lista de targets
make setup                 # instalación desde cero (venv, plugins, config, imágenes, init)
make update                # git pull + submódulos + plugins/config + reconstruye openedx y CMS + migraciones/init + reinicio
make start | stop | restart
make config                # aplica cambios de config/tutor.env o .env
make front                 # servidor de desarrollo de Campus (Node >= 22.5), en otra terminal
make stripe                # reenvía al CMS local los webhooks de prueba de Stripe
make logs | cms-logs | web-logs
make contador USER_NAME=u [REMOVE=1]
make tutor ARGS="..."      # cualquier comando de Tutor sobre la carpeta de Tutor de este repo
make backup | restore BACKUP=backups/...
make build                 # en tu máquina, con .env de dev/qa/prod: construye y sube las imágenes cuya etiqueta no está en el registro
make deploy                # en el servidor
```

Pruebas:

```bash
# CMS (test runner de Django). Para correr solo una parte, agrega una etiqueta con puntos: "... manage.py test sales"
make tutor ARGS="dev exec campus-cms python manage.py test"
# Plugin del LMS (pytest dentro del contenedor del LMS). Agrega ::nombre_del_test o la ruta de un archivo para correr una sola prueba
make tutor ARGS='dev exec lms bash -c "cd /openedx/edx-platform && pytest -c setup.cfg --rootdir=. --ds=lms.envs.tutor.test -p no:cacheprovider /mnt/openedx-course-payments/course_payments/tests"'
```

Otros comandos de manejo del CMS: `check_openedx`, `reconcile_orders` y `contador`.

Migraciones:

- CMS: `make tutor ARGS="dev exec campus-cms python manage.py migrate"`
- Plugin del LMS: `make tutor ARGS="dev exec lms ./manage.py lms migrate"`

### Qué correr después de un cambio

- **Código Python del CMS o del plugin del LMS, y páginas de Campus:** se recargan solos. Si el LMS no toma el cambio, `make restart`.
- **`config/tutor.env`, `.env`, `campustheme.py` o `campuslms.py` (en local):** `make config`.
- **`config/plugins.txt`, `config/mounts.txt`, `tutor-plugins/`, `requirements.txt`, o dependencias del CMS o del plugin:** `make update`.
- **`campusmenu.py`, `campusidioma.py` o las traducciones (van en la imagen MFE):** `make tutor ARGS="images build mfe"` y luego `make tutor ARGS="dev start -d mfe"`. Usa `start -d` y no `restart`: `restart` se queda con la imagen vieja.
- **`nuxt.config.ts`, variables de entorno o `package.json` de Campus:** reinicia `make front`.

## Agregar cosas

- **Plugin de Tutor de la comunidad:**
  1. Si no viene en `tutor[full]`, agrégalo a `requirements.txt`.
  2. Agrega una línea en `config/plugins.txt`.
  3. Corre `make update`.
- **App de Django dentro del LMS:**
  1. Agrégala como submódulo en `src/`.
  2. Agrega su ruta a `config/mounts.txt`.
  3. Tutor solo instala solas las carpetas montadas que se llaman `openedx-*` o `platform-plugin-*`, o que contienen `xblock`. Si tu carpeta se llama de otra forma, agrega `hooks.Filters.MOUNTED_DIRECTORIES.add_item(("openedx", "<nombre>"))` en un archivo de `tutor-plugins/`.
- **Servicio aparte (como `campus-cms`):**
  1. Su repo trae un Dockerfile y un plugin de Tutor. Ese plugin se enlaza en `tutor-plugins/`. El servicio **no** va en `mounts.txt`.
  2. Conéctalo también en:
     - `scripts/update.sh` (`dev dc build`)
     - `scripts/config.sh` (`dev start -d`)
     - `scripts/backup.sh` y `scripts/restore.sh`
     - el target `restart` del Makefile
     - `SERVER_IMAGES` e `image_key` en `scripts/common.sh`, si el servicio publica una imagen

## Ramas y submódulos

Los cuatro repos trabajan igual:

- Tu trabajo va en una rama `feat/...` o `fix/...` que sale de `dev` y regresa a `dev` con un pull request.
- `main` solo recibe `dev` cuando todo funciona junto.
- `.gitmodules` pone `branch = dev` en cada submódulo.

Al clonar, los submódulos quedan en HEAD separado (sin rama): cámbiate a una rama antes de editar.

Lo que subes a un submódulo no le llega al equipo hasta que el `dev` de este repo actualiza el commit guardado. Para eso, corre `git submodule update --remote src/<x>` y haz commit en este repo.

`make update` regresa cada submódulo al commit guardado. Sube primero lo que tengas a medias en un submódulo.

## Publicar en servidores

1. En `config/images.dev.env`, sube solo la etiqueta de la imagen que cambió y también `CAMPUS_VERSION` (la versión de la plataforma en ese ambiente, MAYOR.MENOR.PARCHE).
   - Las etiquetas de `openedx` y `campus-cms` son iguales en todos los ambientes. Se promueven de dev a qa y de qa a prod copiando la etiqueta.
   - `openedx-mfe` y `campus-web` guardan los dominios dentro, así que cada ambiente necesita una etiqueta distinta.
   - Una etiqueta ya publicada no se reconstruye: cada cambio lleva etiqueta nueva.
2. En tu máquina:
   1. Copia la plantilla del ambiente a `.env` por un momento (`cp .env.<ambiente> .env`).
   2. Corre `make build`. Para una máquina con poca memoria, puedes agregar `IMAGES="openedx mfe"` y `BUILD_PARALLELISM=1` (sirve para construir `mfe`).
   3. Regresa tu `.env` de local.
   4. Haz commit del archivo de etiquetas.
3. En el servidor, corre `make deploy`.

Los commits de despliegue siguen la forma `deploy(<ambiente>): <imagen> <etiqueta> ... (versión X.Y.Z, resumen)`.
