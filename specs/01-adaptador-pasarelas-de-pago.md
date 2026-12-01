# SPEC 01 — Adaptador de pasarelas de pago en el CMS

> **Estado:** Implementada
> **Depende de:** —
> **Fecha:** 2026-12-01
> **Objetivo:** Sacar todo el código de Stripe de la lógica de órdenes del CMS a un adaptador detrás de una interfaz común, y dejar el modelo de datos listo para más de una pasarela, sin cambiar el comportamiento actual.

## Por qué existe este spec

Hoy `src/campus-cms/sales/services.py`, `sales/views.py` y `reconcile_orders` llaman directo al SDK de Stripe y leen sus payloads. Además, `Order` y `PaymentEvent` tienen campos con nombre de Stripe. Es probable que después se integren otras pasarelas (PayPal, Mercado Pago…) y que convivan varias al mismo tiempo. Este spec aplica el patrón adaptador para que una pasarela nueva sea solo un archivo nuevo en `sales/gateways/` más su registro. Cómo se elige la pasarela en cada compra cuando haya varias se define en otro spec.

## Alcance

**Entra:**

- Paquete `sales/gateways/` con la interfaz común (`base.py`), el adaptador de Stripe (`stripe.py`) y el registro de pasarelas (`__init__.py`).
- Eventos de webhook normalizados (`GatewayEvent`). `services.py` deja de leer payloads de Stripe.
- Excepción genérica `GatewayError`. Las vistas y `services.py` ya no conocen `stripe.StripeError`.
- `Order`: campo nuevo `gateway`, `stripe_checkout_session_id` → `gateway_checkout_id`, `stripe_payment_intent_id` → `gateway_payment_id`, con migración de datos.
- `Order.Origin.STRIPE` (`"stripe"`) → `Order.Origin.PURCHASE` (`"purchase"`), con migración de datos.
- `PaymentEvent`: campo nuevo `gateway`, `stripe_event_id` → `external_id`, unicidad compuesta `(gateway, external_id)`.
- Vista de webhook genérica en `/api/v1/webhooks/<gateway>/`. Para Stripe la URL sigue igual: `/api/v1/webhooks/stripe/`.
- Setting `PAYMENT_GATEWAY` (variable de Tutor `CAMPUS_CMS_PAYMENT_GATEWAY`, default `"stripe"`) para elegir la pasarela de los checkouts nuevos.
- `reconcile_orders` usa el adaptador de la pasarela de cada orden.
- Ajuste de `admin.py`, `stats.py` y las pruebas existentes a los nombres nuevos.
- Pruebas nuevas con un `FakeGateway` que demuestran que `services.py` funciona sin Stripe.
- En `front-campus`: solo el tipo `origin` de `layers/admin/shared/types/sales.ts` (`'stripe'` → `'purchase'`).
- README de `campus-cms`: secciones de pagos, webhook y variables.

**Fuera de alcance (para specs futuros):**

- Usar más de una pasarela a la vez y elegir la pasarela por compra, por usuario o por curso (spec de multipasarela).
- Integrar PayPal, Mercado Pago u otra pasarela real.
- Mover `MIN_CHARGE` y `RESERVATION` de `promotions/pricing.py` al adaptador. Siguen siendo reglas fijas pensadas para Stripe.
- Cambiar textos de la interfaz que mencionan Stripe ("Pago único con Stripe", aviso del mínimo de $10).
- Reembolsos iniciados desde el admin de Campus.
- Renombrar las variables `CAMPUS_CMS_STRIPE_SECRET_KEY` y `CAMPUS_CMS_STRIPE_WEBHOOK_SECRET`.

## Modelo de datos

### `sales/models.py`

```python
class Order(models.Model):
    class Origin(models.TextChoices):
        PURCHASE = "purchase", "Compra en línea"        # antes STRIPE = "stripe"
        AGREEMENT = "agreement", "Código de convenio"
        PROMOTION = "promotion", "Código de descuento del 100%"

    origin = models.CharField(max_length=16, choices=Origin.choices, default=Origin.PURCHASE, db_index=True)
    # Pasarela que cobró la orden ("stripe"). Vacío en convenios y promociones del 100%.
    gateway = models.CharField(max_length=32, blank=True, db_index=True)
    # Antes stripe_checkout_session_id (Stripe: cs_...). Ya no es unique por sí solo.
    gateway_checkout_id = models.CharField(max_length=255, null=True, blank=True)
    # Antes stripe_payment_intent_id (Stripe: pi_...).
    gateway_payment_id = models.CharField(max_length=255, blank=True, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "product", "paid_lock"], name="sales_one_paid_order_per_product"),
            models.UniqueConstraint(fields=["gateway", "gateway_checkout_id"], name="sales_one_order_per_checkout"),
        ]


class PaymentEvent(models.Model):
    gateway = models.CharField(max_length=32)           # "stripe"
    external_id = models.CharField(max_length=255)      # antes stripe_event_id (Stripe: evt_...)
    event_type = models.CharField(max_length=100, db_index=True)  # tipo crudo de la pasarela
    # payload, order, processed_at, created: sin cambios

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["gateway", "external_id"], name="sales_one_event_per_gateway_id"),
        ]
```

La unicidad de `gateway_checkout_id` se apoya en que MySQL permite NULL repetidos en un índice único, igual que `paid_lock`.

### Migración `sales/migrations/0006_payment_gateways.py`

1. `RenameField` de `stripe_checkout_session_id`, `stripe_payment_intent_id` y `stripe_event_id`.
2. `AddField` de `Order.gateway` y `PaymentEvent.gateway`.
3. `RunPython` (con reversa):
   - `origin="stripe"` → `origin="purchase"`, `gateway="stripe"`.
   - Todos los `PaymentEvent` existentes → `gateway="stripe"`.
4. Cambiar las restricciones únicas: quitar las de campo y agregar las compuestas.

### `sales/gateways/base.py`

```python
class GatewayError(Exception): ...          # la pasarela falló o rechazó la operación
class InvalidSignature(GatewayError): ...   # webhook con firma inválida

@dataclass(frozen=True)
class Checkout:
    id: str                 # gateway_checkout_id
    url: str | None         # a dónde se manda al comprador
    state: str              # "open" | "paid" | "awaiting_payment" | "expired"
    payment_id: str = ""    # gateway_payment_id, cuando ya está pagado

@dataclass(frozen=True)
class GatewayEvent:
    external_id: str        # id del evento en la pasarela (deduplicación)
    type: str               # tipo crudo ("checkout.session.completed")
    kind: str               # "paid" | "awaiting_payment" | "failed" | "refunded" | "ignored"
    order_id: int | None
    checkout_id: str = ""
    payment_id: str = ""
    payload: dict = field(default_factory=dict)

class PaymentGateway(ABC):
    name: str                                                # "stripe"
    def create_checkout(self, order, *, title, description, customer_email,
                        success_url, cancel_url, expires_at, metadata) -> Checkout: ...
    def get_checkout(self, checkout_id) -> Checkout: ...
    def refund(self, payment_id, *, idempotency_key) -> None: ...
    def parse_webhook(self, body: bytes, headers) -> GatewayEvent: ...   # verifica firma
```

### `sales/gateways/__init__.py`

```python
GATEWAYS = {"stripe": StripeGateway}

def get_gateway(name=None) -> PaymentGateway: ...   # None → settings.PAYMENT_GATEWAY; desconocida → KeyError
```

### Correspondencia de eventos de Stripe

| Tipo de Stripe                                                      | `kind`             |
| ------------------------------------------------------------------- | ------------------ |
| `checkout.session.completed` con `payment_status="paid"`            | `paid`             |
| `checkout.session.completed` sin pagar (ficha OXXO)                 | `awaiting_payment` |
| `checkout.session.async_payment_succeeded`                          | `paid`             |
| `checkout.session.async_payment_failed`, `checkout.session.expired` | `failed`           |
| `charge.refunded` con `refunded=true`                               | `refunded`         |
| `charge.refunded` parcial y cualquier otro tipo                     | `ignored`          |

`order_id` sale de `metadata.order_id` o de `client_reference_id`, como hoy.

### Configuración

- `campus_cms/settings.py`: `PAYMENT_GATEWAY = env("CAMPUS_CMS_PAYMENT_GATEWAY", default="stripe")`.
- `tutor/campuscms.py`: default `("CAMPUS_CMS_PAYMENT_GATEWAY", "stripe")` y su línea en el entorno del contenedor.

## Plan de implementación

Todo ocurre en `src/campus-cms`, salvo el paso 3 (también `src/front-campus`) y el paso 9 (repo padre). Cada paso deja las pruebas de `sales` en verde.

1. Crear `sales/gateways/base.py` con `GatewayError`, `InvalidSignature`, `Checkout`, `GatewayEvent` y `PaymentGateway`. Crear `sales/gateways/__init__.py` con `GATEWAYS` y `get_gateway`. Nadie los usa todavía.
2. Crear `sales/gateways/stripe.py` con `StripeGateway`. Mueve ahí las llamadas a `stripe.checkout.Session.create/retrieve`, `stripe.Refund.create` y `stripe.WebhookSignature.verify_header`, y la tabla de eventos de arriba. Convierte `stripe.StripeError` en `GatewayError`. Agregar `sales/tests/test_stripe_gateway.py` con la traducción de cada tipo de evento y la firma inválida. `services.py` todavía no lo usa.
3. Migración `0006_payment_gateways` y cambios en `models.py`. Actualizar los nombres nuevos en `services.py`, `views.py`, `admin.py`, `stats.py`, `reconcile_orders.py`, `sales/tests/` y `agreements/tests/test_agreements.py`. `services.py` pone `gateway="stripe"` al crear órdenes de compra. Cambiar `'stripe'` → `'purchase'` en `front-campus/layers/admin/shared/types/sales.ts`. El comportamiento no cambia.
4. `create_checkout` y `_open_checkout` de `services.py` usan `get_gateway()` y `Checkout.state`. `views.checkout` atrapa `GatewayError` en lugar de `stripe.StripeError` (misma respuesta 502 `payment_unavailable`).
5. Los manejadores de webhook de `services.py` reciben `GatewayEvent`: `fulfill_checkout_session` → `record_paid(event)`, `fail_checkout_session` → `record_failed(event)`, `refund_charge` → `record_refund(event)`. La orden se busca por `(gateway, gateway_payment_id)` en reembolsos. El reembolso automático de pagos duplicados usa `gateway.refund()`.
6. Reemplazar `stripe_webhook` por `payment_webhook(request, gateway)` en `views.py`, con ruta `webhooks/<str:gateway>/` en `urls.py`. Pasarela desconocida → 404. `InvalidSignature` → 400. Deduplica por `(gateway, external_id)`. Despacha según `kind` y manda `ignored` sin manejador.
7. `reconcile_orders.settle_pending` usa `get_gateway(order.gateway).get_checkout(...)`. Agregar `PAYMENT_GATEWAY` a `settings.py` y la variable a `tutor/campuscms.py`.
8. Agregar `sales/tests/test_gateway_contract.py` con un `FakeGateway` registrado en `GATEWAYS` durante la prueba: checkout, pago, fallo, reembolso, duplicado y webhook por `/api/v1/webhooks/fake/`, sin parchear `stripe`. Actualizar el README de `campus-cms` (flujo de pago, tabla de endpoints, variables, "cómo agregar una pasarela").
9. En `plataforma-equipo`, actualizar los commits de los submódulos `src/campus-cms` y `src/front-campus` tras sus PR a `dev`.

## Criterios de aceptación

- [ ] `make tutor ARGS="dev exec campus-cms python manage.py test"` pasa completo, con las pruebas existentes de `sales` y `agreements` incluidas. (Pendiente: 171 de 173 pasan. Fallan `test_open_edx_down_keeps_the_payment_and_reconcile_fixes_access` y `catalog…test_upload_and_replace_image`, que ya fallaban en `dev` antes de este spec.)
- [x] `grep -rn "import stripe" sales/ --include=*.py` (en `src/campus-cms`) solo encuentra `sales/gateways/stripe.py` y sus pruebas.
- [x] `sales/services.py`, `sales/views.py` y `reconcile_orders.py` no contienen la palabra `stripe` en código (ignorando comentarios y docstrings).
- [x] `test_gateway_contract.py` cubre checkout, pago, fallo, reembolso total y pago duplicado con `FakeGateway`, sin parchear el módulo `stripe`.
- [x] Tras `python manage.py migrate`, toda orden que tenía `origin="stripe"` tiene `origin="purchase"` y `gateway="stripe"`, y conserva sus ids de checkout y pago.
- [x] Tras la migración, todo `PaymentEvent` tiene `gateway="stripe"` y `external_id` igual a su antiguo `stripe_event_id`.
- [x] `python manage.py migrate sales 0005` revierte la migración sin errores.
- [x] Una compra de prueba en local con `make stripe` corriendo termina con la orden `paid` / `granted` y `gateway="stripe"`.
- [x] Reenviar el mismo evento de Stripe (`stripe events resend`) no cambia la orden y no crea otro `PaymentEvent`.
- [x] Un reembolso total desde el Dashboard de Stripe deja la orden `refunded` / `revoked`. (Verificado con `stripe refunds create`, la misma operación que el botón del Dashboard.)
- [x] `POST /api/v1/webhooks/noexiste/` responde 404 y un webhook de Stripe con firma inválida responde 400.
- [x] El dashboard de estadísticas (`/api/v1/stats/`) da las mismas cifras antes y después de la migración, con los mismos datos.
- [x] Con `CAMPUS_CMS_PAYMENT_GATEWAY` sin definir, los checkouts nuevos se crean con Stripe.
- [x] `front-campus` compila sin errores de tipos con `origin: 'purchase' | 'agreement' | 'promotion'`.

## Decisiones

- **Sí:** patrón adaptador con una clase por pasarela en `sales/gateways/`. Una pasarela nueva es un archivo y una línea en `GATEWAYS`.
- **No:** app de Django nueva `payments/`. Movería modelos entre apps sin ganar nada mientras haya una sola pasarela.
- **Sí:** campos genéricos en `Order` (`gateway`, `gateway_checkout_id`, `gateway_payment_id`) con migración de datos. El modelo ya acepta órdenes de varias pasarelas.
- **No:** dejar los campos `stripe_*` y agregar genéricos al lado. Duplica datos y obliga a otra limpieza.
- **No:** tabla aparte `PaymentAttempt`. Más flexible, pero cambia mucho para un caso que hoy no existe. Se puede reconsiderar en el spec de multipasarela.
- **Sí:** `origin` describe cómo se obtuvo el curso (`purchase`, `agreement`, `promotion`). La pasarela va en `gateway`. Así no hace falta un `origin` por pasarela.
- **Sí:** unicidad `(gateway, external_id)` en `PaymentEvent`. Dos pasarelas pueden repetir ids sin chocar.
- **No:** prefijo en el id (`stripe:evt_...`). Menos claro y más difícil de consultar.
- **Sí:** eventos normalizados (`GatewayEvent.kind`). `services.py` no sabe de payloads de ninguna pasarela.
- **No:** manejadores por adaptador que pasen el payload crudo a `services.py`. Mantiene el acoplamiento.
- **Sí:** `GatewayError` genérico. Las vistas responden igual sin importar la pasarela.
- **Sí:** una sola vista `/api/v1/webhooks/<gateway>/`. La URL de Stripe no cambia, así que no se toca el Dashboard ni `make stripe`.
- **Sí:** setting `PAYMENT_GATEWAY` con default `"stripe"`. Basta mientras haya una pasarela activa. La elección por compra va en el spec de multipasarela.
- **No:** mover `MIN_CHARGE` y `RESERVATION` al adaptador. Se revisan cuando exista otra pasarela con otros límites.
- **Sí:** las variables `CAMPUS_CMS_STRIPE_*` conservan su nombre. Son configuración propia del adaptador de Stripe.
- **Sí:** en el front solo cambia el tipo `origin`. Los textos que mencionan Stripe siguen siendo ciertos.

## Riesgos

| Riesgo                                                                         | Mitigación                                                                                                                                                                   |
| ------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| La migración de datos corre en un servidor con órdenes reales y algo sale mal  | La migración tiene `RunPython` con reversa y se prueba `migrate sales 0005`. Hacer `make backup` antes de desplegar.                                                         |
| Llega un webhook de Stripe mientras se despliega y la migración no ha corrido  | Stripe reintenta los eventos que reciben 500. `reconcile_orders` resuelve los pendientes de más de 24 h.                                                                     |
| Algún consumidor de la API compara `origin == "stripe"`                        | Solo `front-campus` usa el valor (tipo en `sales.ts`). Se cambia en el mismo paso.                                                                                           |
| La interfaz se ajusta demasiado a Stripe y no sirve para PayPal o Mercado Pago | La interfaz usa conceptos comunes (checkout con redirección, consulta de estado, reembolso, webhook firmado). Se valida contra la pasarela real en el spec de multipasarela. |
| `RenameField` rompe código desplegado que aún use los nombres viejos           | Imagen nueva de `campus-cms` con código y migración juntos, igual que cualquier otro cambio de modelo.                                                                       |

## Lo que **no** entra en este spec

- Usar varias pasarelas al mismo tiempo y elegir cuál usar en cada compra.
- Integrar PayPal, Mercado Pago u otra pasarela real.
- Mover `MIN_CHARGE` y `RESERVATION` al adaptador.
- Cambiar textos de la interfaz que mencionan Stripe.
- Reembolsos desde el admin de Campus.
- Renombrar las variables `CAMPUS_CMS_STRIPE_*`.

Cada uno, si llega, va en su propio spec.
