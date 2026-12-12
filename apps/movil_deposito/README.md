# Otter Depósito — app Android del empleado de los depósitos

El empleado de Leo maneja los depósitos que el negocio tiene en la ciudad: entra con **su** PIN, elige
a qué depósito va, carga lo que llega con el escáner y da de alta los productos nuevos. Lo que hace
repercute en todo el sistema (un producto nuevo se cobra en la Caja al instante, y lo que pasa al
local suma al stock de la Caja). Ve el **precio de venta** de cualquier producto (botón **Consultar
precios**, escaneando o buscando, sin cargar nada; y en cada renglón del depósito). Cuando Leo cambia
un precio, al empleado le aparece un aviso **solo con la app abierta**.

Desde la versión 1.1.0 (12/12/2026) puede anotar **cuándo vence** lo que llegó (opcional, nunca
obligatorio): la app le avisa cuando faltan 14 días o menos (Leo cambia ese número en su Panel) y otra
vez el día que vence. Ver la sección 6 bis.

Habla con la **misma API del celular** que la app de Leo (`ApiCelular`, puerto 8766, solo por
Tailscale), con un rol propio: el token del empleado no entra a nada de Leo (ventas, costos, precios,
Telegram, facturas). La lógica está en `pos_core/depositos.py`; las rutas, en `services/api_celular.py`
(todas bajo `/api/deposito/`).

**Cómo se relaciona con el stock de siempre:** el stock de cada producto en el sistema es el **del
local** (el que descuenta la Caja). Lo que hay en cada depósito va aparte y llega a la Caja cuando el
empleado lo **pasa al local**. Los depósitos arrancan vacíos: el empleado carga lo que hay en cada uno.

**El despliegue paso a paso, con los comandos copiables, está en `scripts/desplegar_depositos_PASOS.txt`.**
Esta guía explica qué es cada cosa y qué hacer cuando algo falla.

## 1. Lo que hace falta antes

- **La PC del local actualizada** con el build completo que trae esto (el que compila GitHub, pasado
  al pendrive con `scripts/pasar_build_al_pendrive.sh`, y el Actualizador, como siempre: con la Caja
  y el Panel cerrados). Las tablas nuevas las crea el
  servicio de stock al arrancar; no se toca ninguna tabla existente. Si la PC no está actualizada,
  la app del depósito lo dice ("hay que correr el Actualizador") y la de Leo sigue andando igual.
- **La API del celular instalada** en la PC del local (ver `apps/movil_dueno/README.md`, sección 3).
- **Las ACLs de Tailscale escritas** (punto 2). Sin ellas, el celular del empleado ve la laptop de
  Leo, el 8765 y el SSH de soporte.

## 2. ACLs de Tailscale (antes de sumar el celular)

El empleado no es el dueño: su celular tiene que llegar **solo** al 8766 de la PC del local.

1. En la consola web de Tailscale, **guardá la política actual** (copiá el texto a un archivo de tu
   laptop) para poder volver atrás.
2. Sumá a la política que ya tenés (la de la sección 3.1 de la guía de la app de Leo) el tag del
   depósito, su regla y sus pruebas. La IP real de la PC va solo en la consola de Tailscale, nunca en
   el repo ni en un chat:

   ```json
   {
     "tagOwners": {
       "tag:galpon-celular":  ["autogroup:admin"],
       "tag:galpon-deposito": ["autogroup:admin"]
     },
     "hosts": {"galpon-pc": "100.X.Y.Z"},
     "acls": [
       {"action": "accept", "src": ["autogroup:member"],    "dst": ["*:*"]},
       {"action": "accept", "src": ["tag:galpon-celular"],  "dst": ["galpon-pc:8766"]},
       {"action": "accept", "src": ["tag:galpon-deposito"], "dst": ["galpon-pc:8766"]}
     ],
     "tests": [
       {"src": "tag:galpon-deposito", "accept": ["galpon-pc:8766"],
        "deny": ["galpon-pc:22", "galpon-pc:8765"]},
       {"src": "tag:galpon-celular", "accept": ["galpon-pc:8766"], "deny": ["galpon-pc:22", "galpon-pc:8765"]}
     ]
   }
   ```

   Tailscale **no guarda** una política cuyos tests fallan. Conservá las pruebas que ya tenías (la
   laptop de Leo al 8765, tus aparatos a todo).

   **La regla de fábrica que deja pasar todo se borra**: `"grants": [{"src": ["*"], "dst": ["*"],
   "ip": ["*"]}]` o `{"action": "accept", "src": ["*"], "dst": ["*:*"]}`. Con esa adentro, el
   celular del empleado llegaría a todo (y los tests no te dejarían guardar). Lo demás (`ssh`, otros
   `grants`) se conserva.

## 3. El PIN del empleado (en la PC del local)

- Menú Inicio → **Otter** → **«Otter - PIN del depósito»** (o el botón **"Definir PIN del celular del
  depósito"** del Actualizador). Se escribe dos veces, 6 a 12 números.
- **Lo escribe Leo, o el empleado con Leo al lado.** Nadie lo anota, no va por chat ni en una captura
  (regla 4).
- **Tiene que ser distinto del PIN de Leo.** Si es igual, la ventana dice "Ese PIN no se puede usar"
  sin decir de quién es el otro (con el mismo PIN, el empleado podría entrar a la app de Leo).
- Para cambiarlo, el mismo acceso directo: el celular del empleado vuelve a pedir el PIN, el de Leo no
  se entera.

Por consola es `ApiCelular.exe definir-pin-deposito` (nunca con el PIN como argumento). El
`ApiCelular.exe diagnostico` tiene la fila **"PIN del celular del depósito"**.

## 4. En el celular del empleado

1. Instalar **Tailscale** y sumarlo a la red **sin ninguna cuenta**, con una clave de un solo uso:
   en la consola, *Settings → Keys → Generate auth key*: *Reusable* no, *Ephemeral* no (si no, el
   celular sale de la red cada vez que se queda sin señal), *Tags* → `tag:galpon-deposito`,
   *Pre-approved* sí si aparece. En el celular, sin iniciar sesión: *Settings → Accounts → ⋮ → Use an
   auth key* y pegarla. En *Machines* tiene que figurar con el tag y *Expiry disabled* (Tailscale no
   le vence la clave a un aparato etiquetado).
   - **No lo invites como usuario**: un usuario de la red es `autogroup:member` y llega a todo (la
     primera regla de la política), aunque después etiquetes su celular, y desde cualquier otro
     aparato que sume.
   - **Nunca inicies tu sesión de Tailscale en su celular**: tu cuenta es la llave de la red de todos
     los clientes (regla 5).
   - **Prueba de las ACLs**, desde su celular: `http://<IP de la PC>:8765/health` **no tiene que
     cargar**. Si muestra algo (aunque sea "token inválido"), el celular llega de más: sacarlo de
     *Machines* y revisar el punto 2.
2. Instalar el APK desde el Release `deposito-v…` (el repo es público: se baja desde el navegador
   del celular sin iniciar sesión), o desde GitHub → *Actions* → la última corrida → *Artifacts* →
   **`otter-deposito-apk`** (un .zip, en tu laptop, y al celular por cable). La primera vez Android
   pide permitir "instalar apps de origen desconocido". El ícono es la nutria con una **"D"**.
   **Sin los secrets de firma del repo** (ver la sección 10 de la guía de la app de Leo), el CI firma
   con una clave de prueba distinta cada vez y la versión siguiente obliga a desinstalar.
3. En la app de Tailscale, mantener apretada la PC del local → *Copy IP* → pegarla en el campo de la
   dirección de la app → **Probar**. Tiene que decir **el nombre del negocio** y "Listo: escribí el
   PIN del depósito".
4. El empleado escribe su PIN → **Entrar**. Lo primero que ve es **"¿A qué depósito entrás?"**.

## 5. Prueba antes de irse (con el empleado al lado)

Todo esto escribe en la base real. La prueba de `scripts/desplegar_depositos_PASOS.txt` (paso 12) usa
un depósito PRUEBA y lo deja todo como estaba. Ojo con dos cosas: **un producto dado de alta no se
puede borrar** (para probar el alta, usá uno de verdad que falte en el sistema, con su precio de
verdad), y el precio que se cambia para ver el aviso **se vuelve a poner** después.

1. **Nuevo depósito** (por ejemplo, el nombre que le dicen en el negocio).
2. Adentro: **Escanear lo que llegó** → "De a uno" → pasar un producto → tiene que sumar 1.
   "Con cantidad" → escanear y escribir 12 → suma 12.
3. Un código que no está en el sistema → **Dar de alta** → nombre, precio, cantidad → la **Caja**
   tiene que encontrarlo al instante (con stock 0 en el local: lo que hay está en el depósito).
4. Tocar un producto → **Pasar al local** → la pestaña **Stock** del Panel tiene que mostrar el stock
   nuevo.
5. **Con datos móviles** (Wi-Fi apagado): la app entra. Si no entra estando en el local, tampoco va a
   entrar desde un galpón.
6. Desde el Panel (o la app de Leo), cambiar el precio de un producto: con la app del depósito
   abierta, en menos de 20 segundos aparece el aviso arriba (producto, precio de antes y nuevo, si
   subió o bajó).
7. En el Panel, pestaña **Depósitos**: se ve lo que hizo el empleado.
8. **Consultar precios** (en la pantalla de los depósitos) → escanear un producto → tiene que mostrar el
   mismo precio que la Caja. No carga nada en ningún depósito.
9. **Vencimientos** (desde 1.1.0): tocar un producto → **Anotar fecha de vencimiento** → una fecha de
   dentro de 10 días → al rato (o al volver a abrir la app) **no** tiene que salir el aviso de esa
   fecha (la anotó él). En el Panel de Leo, pestaña **Vencimientos**, tiene que aparecer en amarillo.
   Darla por resuelta desde la app (**Vencimientos** → tocarla → "Se anotó mal") y en el Panel deja
   de estar en "Para revisar".

## 6. Qué puede hacer el empleado (y qué no)

| Puede | No puede |
|---|---|
| Crear, renombrar y eliminar depósitos (solo vacíos) | Ver ventas, costos, márgenes ni el dashboard |
| Escanear lo que llega (de a uno o con cantidad) | Cambiar precios de productos que ya existen |
| Sacar mercadería (rotura, vencido), contar, sacar de la lista | Tocar Telegram, facturas, ARCA, ofertas o filtros |
| Pasar al local o a otro depósito | Entrar a la app de Leo |
| Dar de alta un producto nuevo, con su precio (mayor a 0) | Dar de baja productos del sistema |
| Ver el precio de venta de cualquier producto (Consultar precios) | Ver el costo ni la ganancia de nada |

**Si se corta la señal:** cada cosa que manda lleva su número de operación. El escáner reintenta
solo y en lo demás la app pregunta "¿Reintentar?": es seguro, la PC no suma dos veces. La app
necesita señal para cargar (no guarda nada para mandar después); en los depósitos hay buena señal.

## 6 bis. Vencimientos (opcional)

Anotar la fecha es **opcional**: nada pide una fecha para cargar, pasar o dar de alta. Dónde se anota:

- Tocando un producto del depósito → **Anotar fecha de vencimiento**.
- Después de **Llegaron más**: el mensaje de abajo trae **Anotar vencimiento** (con la cantidad que
  llegó); si no se toca, se va solo.
- En el escáner, cada lectura que entró tiene un botón con un calendario.
- Al dar de alta un producto: el campo **Vence el (opcional)**.
- En la pantalla **Vencimientos** (botón debajo de "Consultar precios"): **Anotar fecha**, eligiendo
  el producto y dónde está (un depósito o el local).

La fecha se escribe como en el envase: `20/12/2026`, `20/12/26`, `20/12` (sin año: la próxima) o
`03/2027` (solo mes y año: el último día de ese mes). Debajo del campo se ve cuánto falta, para que un
error de tipeo salte antes de anotarla. Si se anota otra tanda del mismo producto con la misma fecha
en el mismo lugar, se suma a la anterior (un solo aviso).

**El aviso:** igual que el de precio, **solo con la app abierta** (sin notificaciones de Android).
Pregunta al entrar, al volver a la app y cada 5 minutos. Cada fecha se avisa una vez cuando entra en
los días de aviso y otra el día que vence; mientras siga sin resolver se ve en el botón
**Vencimientos** ("1 vencido · 2 por vencer"), no en un cartel cada vez. Lo que anotó él mismo no se
le avisa. Cuando ya no hace falta mirarla: tocarla en la lista → "Se vendió o pasó al local", "Se tiró
o se devolvió" o "Se anotó mal". No se borra: Leo ve quién la resolvió y por qué.

**Leo** lo ve solo en la pestaña **Vencimientos** de su Panel (y del Dueño Remoto), sin Telegram:
ahí también anota, resuelve y elige con cuántos días de anticipación avisar (14 si no toca nada; el
empleado solo lo ve). Anotar una fecha **no toca ningún stock**.

## 7. El día que el empleado se va (o pierde el celular)

1. En la PC del local: menú Inicio → Otter → **«Otter - Quitar acceso del depósito»**. Su celular
   queda afuera en el pedido siguiente; Leo no se entera. (Por consola:
   `ApiCelular.exe quitar-acceso-deposito`.)
2. En la consola de Tailscale: *Machines* → su celular → **Remove**.
3. Para un empleado nuevo: otro PIN (punto 3) y su celular (punto 4).

**Ojo con restaurar una copia de la base:** trae el PIN del depósito de ese día. Si se le había
quitado el acceso después, volvé a quitarlo.

## 8. Problemas frecuentes

| Qué dice la app | Qué pasa | Qué hacer |
|---|---|---|
| "Todavía no hay PIN para el celular del depósito" | No se definió | Punto 3 |
| "A este celular le quitaron el acceso" | Se corrió «Quitar acceso» | Si fue un error, PIN nuevo (punto 3) |
| "La PC del local todavía no tiene lo de los depósitos" | La PC no se actualizó (o el servicio de stock no arrancó después) | Actualizador; `Get-Service SistemaDualStockService` |
| "No se pudo conectar con la PC del local" | Sin señal, Tailscale apagado en el celular o la PC dormida | La guía de la app de Leo, sección 8 |
| "Esa dirección no es de Tailscale" | Pegaron la IP del Wi-Fi del local | Copiarla de la app de Tailscale (empieza con 100.) |
| "La PC del local tiene una versión sin lo de los vencimientos" | La app es 1.1.0 y la PC tiene un `ApiCelular` anterior | Actualizador en la PC (lo demás de la app anda igual) |
| "La PC del local todavía no tiene lo de los vencimientos" | `ApiCelular` nuevo, pero el servicio de stock no arrancó después de actualizar (es el que crea las tablas) | `Get-Service SistemaDualStockService` |

## 9. Desarrollo

```bash
cd apps/movil_deposito
flutter pub get
flutter analyze
flutter test          # contrato (respuestas reales de la API), avisos, escáner y pantallas
```

- **Lo común con la app de Leo** (tema, formato, escáner, red, modelos de depósito) está en
  `apps/movil_comun`: se cambia ahí y vale para las dos.
- **El contrato** (`test/fixtures/contrato_deposito_v1.json`) son respuestas reales de la API. Si una
  ruta cambia a propósito: `venv/bin/python tests/test_contrato_deposito.py --escribir` desde la raíz
  del repo, y después `flutter test` hasta que los modelos lo lean.
- **Versión:** `version:` del `pubspec.yaml`. Subir el número de atrás (`+2`, `+3`…) en cada APK que
  se instale, o Android no lo pone encima del anterior.
- **Firma:** la misma que la app de Leo (los secrets del repo); son apps distintas
  (`com.sistemadual.otter_deposito`), así que conviven en el mismo celular.
