# Contexto del proyecto — Otter

> Este archivo es la memoria del proyecto. Claude Code lo carga solo al abrir el repo.
> La **arquitectura** está en `README.md` (detallada, con diagramas) — no se repite acá.
> Esto es lo otro: quién es el cliente, en qué estado está todo, qué se decidió y por qué,
> qué falta, y qué **nunca** hay que hacer.

## Quién es quién

- **Matías** — el desarrollador. Es con quien hablás. **Respondele siempre en español, corto y concreto.**
- **Leo** — el dueño del negocio, el cliente. No es técnico. No toca el código ni Tailscale.
- **El negocio** — kiosco/almacén "El Galpón Del Nono", San Luis 2892, Casilda (Santa Fe).

Esto no es un ejercicio: es un sistema que está cobrando plata real, todo el día, con un
cajero que no sabe de computadoras y sin nadie cerca para arreglarlo. Cuando haya que elegir,
elegí lo que falla menos, no lo que es más elegante.

## Qué es Otter

POS + control de stock en Python/Tkinter/SQLite que compila a **11 ejecutables Windows portables**
(PyInstaller `--onedir`), más dos apps Android (Flutter; los APK los compila GitHub Actions): "Panel
Dueño" (`apps/movil_dueno/`, la de Leo) y "Otter Depósito" (`apps/movil_deposito/`, la del empleado de
los depósitos). Lo que comparten está en `apps/movil_comun/`. Ver `README.md` para el detalle. En una
línea cada uno:

| Ejecutable | Dónde va | Para qué |
|---|---|---|
| `MaestroCaja` | PC del local | La caja. Vende, imprime ticket, descuenta stock. |
| `MaestroDueno` | PC del local | Panel del dueño: stock, precios, reportes, ARCA, ofertas. |
| `StockService` | PC del local | Servicio de Windows: alertas Telegram + API remota. |
| `ApiCelular` | PC del local | Servicio de Windows aparte: API de la app Panel Dueño (Android), puerto 8766. Opcional. |
| `DuenoRemoto` | Laptop de Leo | El mismo panel, contra la PC del local por Tailscale. Necesita que el local esté prendido — no reemplaza a `USB_Dueno` (ver más abajo). |
| `USB_Caja` | Pendrive | Caja de emergencia si se rompe la PC del local. Base propia, se concilia después. |
| `USB_Dueno` | Pendrive | Panel de emergencia del dueño si se rompe la PC del local. Base propia, se concilia después. |
| `USB_Mantenimiento` | Pendrive de Matías | Diagnóstico y reparación en el local. |
| `OtterInstalador` | Pendrive de instalación | Hace toda la instalación en un botón. |
| `OtterActualizador` | Pendrive | Pone al día una instalación que ya anda, sin tocar datos ni config. |
| `OtterBlindaje` | Pendrive de Matías | Un botón: deja la PC del local a prueba de las caídas conocidas (energía, servicio, red, watchdog, Tailscale) y opcionalmente el soporte remoto por SSH. |

**Build:** lo hace GitHub: el job `exe-windows` corre `build\build_all.bat` en Windows y deja `dist\`
como artefacto, y `scripts/pasar_build_al_pendrive.sh` lo pasa al pendrive desde la laptop de Matías
(Linux, la única que usa). Ver "Cómo trabajar en este repo".

## Reglas duras — no romper ninguna

1. **La API remota (`services/remote_api.py`, 8765) y la API del celular (`services/api_celular.py`,
   8766) NUNCA se exponen a internet ni con port forwarding.** Toda su seguridad se apoya en que solo
   se llegue al puerto por la VPN (Tailscale). Además del firewall, la API del celular filtra en el
   código que origen y destino sean de Tailscale (y rechaza origen == destino).
2. **La laptop de Leo recibe `DuenoRemoto.exe`, jamás `MaestroDueno.exe`.** El segundo abre
   perfecto y sin dar ningún error, pero se crea su propia base vacía y nunca muestra una venta
   del negocio. Es el error más caro posible y el instalador existe en parte para evitarlo.
3. **Nunca copiar `dist\database\` ni `dist\config.ini` al cliente** — tienen datos de prueba.
4. **El token `galpon-nono-686dd219a7d742b8` quedó expuesto en un chat: no se usa nunca más.**
   El instalador genera uno nuevo solo. El token y la IP de Tailscale **reales** del cliente viven
   únicamente en su `config.ini` — nunca se los pide ni se los repite en un chat; se transfieren
   copiando y pegando directo en la PC (nunca tipeados: `l`/`I`/`1` y `O`/`0` se confunden).
   **Una captura de pantalla de la consola es un chat igual**: en septiembre volvieron a quedar
   expuestos así el token de `[remoto]` y el del bot de Telegram, y hay que rotar los dos (está en
   los pendientes). Al mandar capturas de esa pantalla, tapar esas líneas. Y al rotar un token,
   generarlo **sin caracteres confundibles** si va a haber que tipearlo en un celular.
   **El PIN del celular lo tipea solo Leo, en la PC** (botón del Actualizador o acceso directo
   "Otter - PIN del celular"), nunca por SSH ni en un chat. El del **empleado del depósito** igual:
   en la PC ("Otter - PIN del depósito"), lo escribe Leo o el empleado con Leo al lado, y **tiene que
   ser distinto del de Leo** (con el mismo, el empleado entraría a la app de Leo; el sistema no lo deja). El `bot_token` nunca viaja al celular;
   `ApiCelular.exe diagnostico` no imprime IPs y la app muestra la IP de la PC tapada. **Las claves de la
   voz** (la de la IA y la de Microsoft, 31/12/2026) cuestan plata: se cargan en la PC con
   `ApiCelular.exe definir-clave-ia` / `definir-voz-microsoft` (por SSH se puede: llegan por la entrada,
   nunca como argumento) y viven solo en `api_celular\voz.json`. Nunca van a un chat, a `config.ini` (la
   API remota lo entrega entero) ni al celular.
5. La cuenta de Tailscale es de Matías y es la llave de la red de todos los clientes:
   **2FA activado**, y **escribir las ACLs antes de sumar un segundo cliente** — si no, los
   clientes se ven entre sí. Lo mismo antes de sumar **el celular del empleado del depósito**
   (`tag:galpon-deposito`, solo al 8766 de la PC), y **nunca se inicia la cuenta de Matías en el
   celular del empleado**: entra con una clave de un solo uso con su tag.
6. **Ante la duda, la caja abre.** Ninguna validación, candado o chequeo nuevo puede impedir que
   el sistema arranque a las 8 de la mañana. Cuando algo falle raro, que falle abriendo.

## Estado actual

**Instalación y cobro cerrados (septiembre 2026).** El sistema está instalado y funcionando en el
local: PC del local (`MaestroCaja` + `MaestroDueno` + `StockService`) y laptop de Leo con
`DuenoRemoto`, conectadas por Tailscale. **Matías ya cobró los USD 800 de instalación.** Todo
verificado en Windows real, no solo en sandbox.

Todo está en `main`, commiteado y pusheado. La rama `claude/dual-pos-portable-emergency-dvt5ym`
quedó vieja (tiene solo dos subidas manuales de archivos por la web): **el trabajo va a `main`**.
Ver "API del celular (octubre 2026)" más abajo: sobre esa rama vieja se armó un `ApiDueno` que se
corrió contra la base real y está descartado.

### EN CURSO (5/12/2026): el build de GitHub al local y a la laptop — leer esto primero

| Dónde | Qué tiene hoy |
|---|---|
| PC del local | **El build `738adde` (lo de Leo del 24/12 + modo oscuro), desde el 26/12, con el pendrive y el Actualizador en persona** (Matías: "ya hicimos la caja"; la revisión final no se reportó). Antes, el `3025818` desde el 13/12 (por SSH) y el `3a93e40` desde el 5/12 |
| Laptop de Leo | `DuenoRemoto` del 28/11 (**confirmado el 22/12: el 13/12 no se actualizó**). Va directo el build `e4b9a35` por pendrive: desde `3025818` solo cambió cómo se conecta el Dueño Remoto (sin proxy), nada del local |
| Pendrives `USB_Caja` y `USB_Dueno` | anteriores a la auditoría del 13/11 |

- **Lo que va:** el build de GitHub `3a93e40` (el código de `main` de hoy: depósitos, revisión de
  precios del 1/12 y la Caja nueva), al pendrive `OTTER` con `scripts/pasar_build_al_pendrive.sh`.
  Su artefacto vence el **18/12** (lo ya bajado queda en `~/otter_builds`; si no llegó a bajarse,
  "Run workflow" arma otro). Ningún build de GitHub anduvo todavía en el local.
- **El pendrive `OTTER`:** Matías dijo (5/12) que el script ya lo había corrido y siguió; no mandó
  el `ls` de las 8 carpetas. La vuelta atrás tiene 3 de 8: la Caja, el Panel y el servicio se sacan
  del local en el paso 7, antes del Actualizador.
- **Hecho en casa el 5/12 (pasos 4, 5 y 6 de la guía de los depósitos):** los 4 secrets de firma
  (la clave en `~/firma-otter/panel-dueno.jks` de la laptop; **la primera contraseña la pegó en el
  chat y se rehízo todo con otra antes de firmar nada**); los Releases `deposito-v1.0.0` y
  `movil-v2.2.0` sobre `2e67c88`, firmados (sin "Sin secrets de firma" en el CI); y las ACLs de
  Tailscale guardadas con `tag:galpon-celular` y `tag:galpon-deposito` (los tests pasaron).
- **Hecho en el local el 5/12 (pasos 7 a 12, con el empleado):** la vuelta atrás quedó completa
  (`~/otter_builds/guardado`: la Caja del 1/12 y el resto del 28/11; sin Actualizador ni USB de
  Mantenimiento, que no hacen falta); el Actualizador con el `3a93e40` (**el primer build de GitHub
  que anda en el local**); el PIN del empleado; su celular en Tailscale (`deposito-celular`, con
  `tag:galpon-deposito`, sin llegar al 8765); la app instalada; y la prueba del paso 12 entera en
  bien (datos móviles y avisos de precio incluidos). Lo que costó, para la próxima:
  - **El instalador de Samsung (Android 13) rechazó el APK: "parece que el paquete no es válido"**,
    con el archivo completo (68,20 MB, igual al de GitHub). El APK se revisó acá a fondo y está
    bien (firma v2 válida, alineado, minSdk 24, recursos sin codificaciones nuevas); **no se sabe
    por qué**. Entró por cable con `adb install` desde la laptop (`android-tools`, Depuración USB
    prendida y apagada al terminar). Si pasa con una actualización o con el celular de Leo, ir
    directo a eso.
  - **La IP de `galpon-pc` en las ACLs de Tailscale estaba mal** (se cargó el 5/12 en casa): los
    tests de la política pasan igual, porque prueban el nombre y no la IP. Síntoma: la app dice "la
    PC del local tardó demasiado" y en el celular el 8766 no carga. Se corrigió con la IP de
    `tailscale ip -4 caja`. El celular de Leo depende del mismo dato.
  - **El Tailscale de la laptop puede quedar en `network is down`** (lo dice al final de
    `tailscale status`): no llega a nadie y parece que la PC está caída. Se arregla con `sudo
    systemctl restart tailscaled`. Mirar eso antes de sacar conclusiones desde la laptop.
  - **El PIN del empleado y la IP de la PC salieron en una foto mandada al chat** (el ojito del
    campo del PIN estaba abierto): se le pidió cambiar el PIN en la PC.
- **El SSH de soporte anda desde afuera (5/12, laptop con datos móviles, por el relevo DERP de
  Tailscale):** contraseña nueva de `otter_soporte`; un comando suelto (`ssh otter_soporte@(tailscale
  ip -4 caja) whoami`) entra como administrador (`High Mandatory Level`); `scp` pasa archivos; y
  `ssh -T` abre una consola **cmd** (no PowerShell: el `DefaultShell` no está o no es ese). **Lo que
  NO anda es la consola con terminal** (`ssh` a secas): autentica y muere con `shell request failed
  on channel 0`, aunque los comandos sueltos anden. No se miró por qué (falta el log
  `OpenSSH/Operational`); para mantener y actualizar alcanza con comandos sueltos y `scp`, y se
  puede investigar desde casa. **La PC del local es Windows 11 22H2 (10.0.22621)**, no Windows 10
  como se venía diciendo. **La contraseña que puso primero la pegó en el chat**: se le pidió
  cambiarla otra vez, una al azar y sin confundibles. Para las actualizaciones desde casa va con
  llave (`administrators_authorized_keys`), no con contraseña.
- **Lo que sigue:** los pasos 13 y 14 en la laptop de Leo, de `scripts/desplegar_depositos_PASOS.txt`.
  **Y desde el 12/12 el local se puede actualizar desde casa por SSH** (ver "Actualizar la PC del
  local desde casa"): el build con los vencimientos puede ir así, sin viajar.
- **Los vencimientos (12/12, ver su sección) cambian `pos_core`, `services` y el Panel:** una vez en
  `main`, `scripts/pasar_build_al_pendrive.sh` ya no acepta el `3a93e40` y pide el build nuevo. Para
  los pasos 13 y 14 se usa el pendrive `OTTER` como está (el `3a93e40`, lo mismo que tiene el local);
  el build con los vencimientos va primero al local.
- El detalle (MANT001 dañado, el 403 de `gh`, la bajada cortada, el CI en rojo por una librería):
  primer pendiente de "Lo que falta hacer".
- **La laptop nueva, controlada el 5/12:** programas (con `keytool` para la firma de los APK),
  Tailscale con la PC del local, el clon en `main`, `pull.ff only`, el build `3a93e40` bajado entero
  en `~/otter_builds` y la vuelta atrás con sus 3 de 8. Ese día se armó `~/otter-lista` (faltaba).
  **Hecho el mismo 5/12:** el `gh` usaba un token clásico pegado a mano (`ghp_`) **con todos los
  permisos** (borrar repos incluido): pasó a `gh auth login` por navegador (`gh auth status` dio
  `gho_` con `repo` y `workflow`, lo que hace falta para bajar los builds) y Matías borró el
  clásico; antes se revocaron en GitHub las sesiones de la laptop vieja ("Authorized OAuth Apps").
  `desktop-1l87k2k` (Windows) **era la laptop vieja**: Matías no la usa más y la sacó de Tailscale.
  (El código del login por navegador lo muestra la consola, no el navegador: "First copy your
  one-time code".)

### AUDITORÍA DE TODO EL SISTEMA (13 y 14/11/2026) — leer esto primero

Matías pidió buscar fallas en todo el sistema y arreglarlas. El 13/11 se leyó el núcleo, las cajas,
el Panel, la conciliación de emergencia, el Actualizador, el Instalador y el Mantenimiento; el
14/11, lo que había quedado por arriba: el servicio que corre 24/7, la API remota, el bot de
Telegram, el Dueño Remoto, el acceso del celular y los scripts de blindaje. **Todo lo de abajo está
arreglado en `main`, con prueba que falla sin el arreglo (hoy 34 pruebas, verdes en Linux y en
Windows). **Desplegado en la PC del local y en la laptop de Leo el 27/11/2026** (ver "Despliegue del
26 y 27/11", abajo); faltan los pendrives de emergencia.

**Lo que NO se leyó entero** (para no dar por revisado lo que no lo está): `services/api_celular.py`
y la app Flutter (tienen sus propias pruebas y su trabajo de CI en Windows; solo se miraron el
acceso por PIN y la lectura de números), y `soporte_remoto.ps1` / `watchdog_celular.ps1` (solo los
puntos de seguridad).

**Para mirar YA en el local, sin esperar a actualizar (precios que pudieron quedar mal el 11/11):**

- **12 códigos de barras que en el sistema viejo usan DOS productos.** La reimportación les aplicó
  el precio de la primera fila por abecedario, que puede ser el del OTRO producto, y el informe
  decía "no se tocan". Escanearlos en Precios y ver si el precio es el del producto que dice:
  `7798434460028` (BARRIGON BLANCO), `763571733462` (BUCKINGHAM SAL MARINA), `0707273535528`
  (KB PERFUME ROPA), `7793551001895` / `7793551001888` / `7793551001840` (MARVAVIC ACEITUNAS),
  `7622300631574` / `7622300990213` / `7622300844943` (MILKA; el `...990213` lo comparte con
  "MILKA 155G. ( precio oferta )" de $10000), `7798349010028` (OZ), `7790742358608` (SERENISIMA
  PROTEIN 1L.), `7791519002649` (SHARK ENCENDEDOR).
- **PUGLISI CABALLA** (`7790748235095`): pasó de $3500 a $7300 emparejado por nombre contra una
  de dos filas que se llaman igual. Puede no ser ese producto.

Con la versión nueva, el Ensayo muestra para cada uno las filas en disputa con sus precios, que es
con lo que se decide a mano.

**Lo que se arregló, por lo que le pasa al negocio:**

| Qué pasaba | Dónde |
|---|---|
| Reimportar la lista: un código de dos productos tomaba el precio del otro; dos productos viejos del mismo nombre se disputaban uno de Otter | `actualizacion_precios.planificar` |
| El ajuste masivo cobraba $100 de más en precios redondos (3000 + 10 % daba 3400) | `bulk_edit.calcular_nuevo_precio` |
| Repetir un aumento que "no contestó" desde el Dueño Remoto lo sumaba dos veces; el botón parecía muerto | Panel (`_aplicar_bulk`), `dueno_backend` |
| Doble F5/F12 podía registrar la venta dos veces; "Reintentar facturación" sobre una venta ya facturada emitía otra factura | `caja_carrito._cobro_unico`, `sales.facturar_venta_arca` |
| Una factura PDF con tabla sumaba el stock dos veces; "3.500" se leía 3,5 | `pdf_import` |
| Emergencia: las ventas del pendrive no llegaban todas al Maestro; el stock se duplicaba al conciliar | `sync_export`, `reconciliation` |
| Tras restaurar la copia, la Caja abría contra una base VACÍA una carpeta más arriba | `paths.set_base_override_to_parent_dir` |
| Una base ocupada ("locked") se ofrecía restaurar como si estuviera dañada | `arranque`, `mantenimiento` |
| Un `config.ini` guardado con el Bloc de notas (BOM) dejaba a Leo sin panel | `config._leer_texto` |
| El botón "Probar" de Telegram no andaba | `dueno_backend` |
| El USB de Mantenimiento le copiaba el Maestro a la laptop del dueño (regla 2) | `mantenimiento.tipo_de_instalacion` |
| Si la copia del Actualizador se cortaba, quedaba un programa a medias y el reintento borraba el `config.ini` del Dueño Remoto | `actualizador.reemplazar_programa` |
| El Instalador guardaba la dirección y el token del Dueño Remoto donde el programa no los lee | `instalador._instalar_remoto` |
| Una oferta de $ fijo mayor que el precio hacía cobrar $0; un COMMIT que fallaba dejaba la Caja sin cobrar | `ofertas`, `db.transaction` |
| Un producto de código corto no se encontraba por su código; un Excel con el código como número | `sales.buscar_productos`, `excel_import.texto_de_codigo` |

**Segunda pasada (14/11), lo que corre solo y lo que usa Leo desde su casa:**

| Qué pasaba | Dónde |
|---|---|
| **Conciliar un pendrive de emergencia bajaba el stock DOS veces**: el servicio veía las ventas recién grabadas "sin descontar" y las descontaba, y después llegaba el movimiento del pendrive (3 vendidas, 6 menos). Hoy no se nota porque el catálogo está en stock 0: aparece el día del inventario | `reconciliation.aplicar_export_caja`, `stock_service`, `stock_daemon_windows` |
| La API remota no dejaba NADA escrito: "No se pudo iniciar la API remota" y el error de cada función se perdían (su logger no tenía archivo) | `stock_daemon_windows` |
| Un `config.ini` mal formado mostraba el TEXTO de la línea rota en el cartel de arranque y en el log (puede ser la del token) | `config.cargar_config` |
| El mismo aviso de Telegram podía llegar dos veces (lo revisan el servicio y el Panel abierto); el monitor fallaba mudo | `telegram_bot` |
| El cartel de "no se pudo conectar" del Dueño Remoto traía la IP de Tailscale y el puerto, en inglés | `dueno_backend.RemoteBackend` |
| Si el Dueño Remoto fallaba al abrir no había cartel ni log; lo mismo la Caja y el Panel si fallaba ARMAR la ventana | `arranque.construir_avisando`, `apps/dueno_remoto` |
| El Dueño Remoto no abría con su `config.ini` ilegible, y se quedaba en "Probando conexión..." si no podía guardarlo | `apps/dueno_remoto` |
| En el Panel, una cantidad mal tipeada mostraba el error de Python, y el porcentaje "10,5" no se aceptaba | `apps/master_dueno` |
| Si el servicio estuvo parado más de 14 días (pasó en septiembre; pasa en vacaciones), al volver hacía la copia de hoy y **borraba todas las anteriores de un saque** | `respaldo.limpiar_viejas` |
| **Códigos que la caja daba por "no registrados" y el sistema viejo conocía** (16/11): el código interno de casi todos los productos viejos ES su código de barras, y el generador del Excel lo dejaba afuera apenas Leo le agregaba otro código al producto. Al reimportar, Otter le cambiaba el código y el envase de siempre dejaba de escanear (PUGLISI CABALLA el 11/11). **Necesita el Panel nuevo en el local.** El Excel regenerado trae el código del envase, pero el que lo crea es el `planificar()` del 13/11: con el Panel del 11/11, que es el que tiene el local, esos códigos van a SIN RESOLVER ("el producto con ese nombre ya lo tomó otra fila del Excel") y siguen sin escanear. Se probó el 26/11 corriendo el Excel nuevo contra el código del 11/11. El 16/11 se le dijo a Matías que no hacía falta compilar, y era un error. Con el Panel nuevo, regenerar el Excel y correr Ensayo + Aplicar: lo que se perdió vuelve como "código que le faltaba a un producto" | `scripts/generar_lista_precios.codigos_para_otter` |

El detalle de cada uno está en su commit y en la prueba que lo cuida (`tests/README.md`).

**Decisiones que estaban ABIERTAS y esta auditoría cerró** (si Matías las quiere distintas, se
revierten solas, cada una es un commit): el redondeo del ajuste masivo (ahora 3000 + 10 % = 3300),
leer `config.ini` con `utf-8-sig`, el botón "Probar", las facturas PDF con "3.500", y el USB de
Mantenimiento por descarte.

**Lo que se encontró y NO se tocó** (está en "Lo que falta hacer"): ARCA sin probar contra
Homologación, la conciliación de PRECIOS del USB del Dueño, la carpeta `tickets\` que crece sin
tope, y el `remove` + `install` del StockService en el Actualizador. Del 14/11: `[remoto]
escuchar_en` distinto de `0.0.0.0` haría que el watchdog y la revisión final den el puerto por
muerto (prueban `127.0.0.1`; hoy nadie lo usa, quedó escrito en `remote_api.iniciar_servidor`), y
las pantallas "de hoy" (Dashboard, historial, ARCA) recorren la tabla de ventas entera: con tres
años de ventas el Dashboard tarda medio segundo en una PC rápida. No es una falla hoy.

**Al desplegar esto:** los pendrives de emergencia ya grabados siguen sirviendo con el Maestro
nuevo (saltea la carga del catálogo aunque venga en el archivo), pero para que "Preparar
sincronización" exporte TODO hay que regrabarlos con el `USB_Caja` / `USB_Dueno` nuevos.

### DESPLIEGUE DEL 26 y 27/11/2026 — leer esto primero

**La auditoría quedó desplegada en la PC del local y en la laptop de Leo.** Build completo en la
laptop de Matías el 26/11 (34 pruebas en verde en Windows, las 11 apps compiladas), Actualizador en
el local y en la laptop el 27/11. Con eso llegaron también lo de este día: **Enter pasa de campo en
Precios** y **los costos del sistema viejo**.

| Dónde | Qué versión | Cómo llegó |
|---|---|---|
| PC del local: todo (`MaestroCaja`, `MaestroDueno`, `StockService`, `ApiCelular`, `OtterBlindaje`) | `main` del 26/11 | Actualizador, 27/11. **La revisión final no se reportó** (se pidió que diera todo SI; Matías siguió adelante). |
| Laptop de Leo: `DuenoRemoto` | `main` del 26/11 | Actualizador, 27/11. Conecta y muestra los costos. |
| Pendrives `USB_Caja` y `USB_Dueno` | anteriores a la auditoría | **Pendiente** (pasos 16 y 17 de la guía). |

**La reimportación del 27/11, con los números reales** (Excel de `D:\lista2`):
- 2646 productos viejos → 4886 filas. **285 cambian de precio**, 4536 iguales, 0 cambios de código,
  **27 nuevos (14 eran códigos que le faltaban a un producto)**, **35 sin resolver**, 0 errores, y
  **costos cargados a 4640**. Matías confirmó después que los costos se ven en la laptop.
- **La primera copia de las bases salió VIEJA**: 2637 productos y 1 solo precio cambiado. Matías
  vio que no podía ser. Se cerró el sistema viejo y se copió con `robocopy /IS`: `MAS_STO.DBF`
  figuró "Más reciente", 2646 productos y 198 modificados desde el 11/11 (`ULT_ACT`). Probable
  causa: con `mmarket` abierto, la fecha del archivo no refleja los últimos cambios y robocopy lo
  saltea. **La guía ya lo dice (paso 4: cerrar mmarket y `/IS`; paso 8: mirar `ULT_ACT` antes de
  generar).** Un ensayo con muy pocos cambios es la señal: frenar y mirar la copia.
- Se esperaban ~86 "códigos que le faltaban" y salieron 14. Explicación probable, **no
  verificada**: en esas dos semanas Leo cargó a mano los que la caja le daba "no registrado".
- **No se reportó** el resultado de Aplicar ("Errores al aplicar"), ni si COLON SELECTO DULCE
  FRESCO escanea, ni si se corrigieron a mano los códigos compartidos (paso 11), ni el paso 13
  (exportar la lista para los pendrives). Preguntarlo antes de dar algo por cerrado.
- **Los compartidos de este ensayo son 11, no 12**: BUCKINGHAM salió de la disputa y entró NUCETE
  ACEITUNAS (`7792070004523`). Lista: `7798434460028 0707273535528 7793551001895 7793551001888
  7793551001840 7622300631574 7622300990213 7622300844943 7792070004523 7798349010028
  7790742358608`.

**ITAMARATY (28/11), y por qué quedan "no registrados" después de reimportar.** En septiembre era
UN producto viejo (interno `1571`) con 6 códigos de barras; Otter tiene 6 productos sueltos llamados
igual. Después Leo le cambió los códigos en el sistema viejo: hoy son 4, uno de los de antes y tres
nuevos (`7891340365682`, `7891340365675`, `7891340365668`). El que siguió igual se actualizó y entró
al grupo ITAMARATY (por eso el filtro tiene uno solo); los 3 nuevos fueron a SIN RESOLVER ("hay 5
productos en Otter con ese mismo nombre": los 5 códigos viejos, libres) y **la caja los da "no
registrado"**. Los 5 viejos quedaron sueltos con el precio de antes. **Se resuelve a mano desde el
Dueño Remoto**: alta de los 3 códigos + sumarlos al filtro (guía para Leo en
`docs/guia_leo_productos_y_filtros.md`). Al guardar el filtro a mano pasa a ser de Leo y la
reimportación ya no lo toca. Lo mismo les pasa a los "el producto con ese nombre ya lo tomó otra
fila": ROSAMONTE SUAVE 1KG, RAPIDITAS CLASICAS, RAID MMM SIN OLOR, NESTLE BIDON, MORTIMER GUANTES,
FANTOCHE PANETTONE, ALWAYS PROTECTORES, MILKA RELLENO `...844967`, MARVAVIC `...001857`; y DON YEYO.
- **Arreglo propuesto, NO hecho (Matías no contestó):** en `planificar()`, si una fila del MISMO
  código interno ya reclamó un producto de Otter con ese nombre, el código es uno nuevo del mismo
  producto y se crea (como los "agregados"), aunque queden productos libres con ese nombre (los
  códigos viejos, que siguen intactos). Solo para ese caso: con un producto de UN código que cambió
  (PUGLISI) sigue el recodificado de siempre. Necesita build + actualizar el local.
- **También ofrecido y no pedido:** que doble clic / Enter sobre la lista "Stock actual" abra el
  producto arriba en Precios con sus costos. Hoy solo se abre buscando o escaneando, y Matías al
  principio no encontraba los costos por eso.

**Dos lecciones de las pruebas en Windows (26/11):**
- **Un `print` con un caracter fuera de cp1252 (`→`) hace fallar la prueba en la consola de
  Windows**, con todo lo que probaba en verde. En los mensajes de las pruebas, `->`.
- **En Windows Tk no deja simular `<KP_Enter>` con `event_generate`** (no llega a ningún lado). La
  tecla de verdad la entrega como `Return` o `KP_Enter` según la versión de Tk, y el Panel atiende
  las dos: la prueba comprueba que el binding exista. Y cada chequeo de teclado reenfoca, para que
  una falla no arrastre a las siguientes.

- **La Caja nueva convive con el resto viejo, y no es casualidad.** Entre el 11/11 y `ed4b8eb` la
  base no cambió de forma (ni `sql/` ni las migraciones de `db.py`), y la Caja graba las ventas igual
  que antes: de `sales.py` solo cambiaron facturar y buscar, no `cerrar_ticket`. Como se compila del
  `main` entero, la Caja del local ya tiene los arreglos de la auditoría que corren adentro de ella:
  el doble F5/F12, la oferta que cobraba $0, el COMMIT que la dejaba sin cobrar, el código corto que
  no se encontraba, la base ocupada que se ofrecía restaurar, el `config.ini` con BOM y la base vacía
  después de restaurar la copia.
- **Lo que no llegó y se nota es la reimportación.** El Panel del local sigue siendo el del 11/11,
  así que los códigos que la caja da por "no registrados" siguen sin entrar (COLON SELECTO DULCE
  FRESCO, AQUARIUS 1,5L. y unos 86 más; ver la fila del generador en la auditoría, arriba). El 16/11
  Matías vio que los precios cambiados entraban bien y esos códigos no: es lo que hace ese Panel.
- **COLON SELECTO DULCE FRESCO no está en los `.DBF` de septiembre**: ahí solo están "COLON SELECTO"
  (interno `1722`, con 3 códigos) y "COLON SELECTO MALB". No se sabe si es el código que el generador
  dejaba afuera o un código agregado a un producto que ya existía; los dos se arreglan con el
  despliegue. Si después sigue sin escanear, el paso 12 de la guía dice qué pedir.
- En `C:\SistemaDual\` quedan `MaestroCaja.antes_precio` y, si no se borraron, `.antes_azul` y
  `.antes_letra`. Son las Cajas anteriores, solo programa: la base, el config, los logs y los tickets
  viven en la carpeta padre. Se pueden borrar (el paso 12 de la guía lo hace) y el Actualizador no
  las mira.

### DÓNDE QUEDÓ EL TRABAJO (11/11/2026)

**La lista de precios + los grupos quedaron APLICADOS en la PC del local** (11/11/2026, 22:23,
con el Actualizador ya corrido y la revisión final entera en SI). Falta solo **actualizar la
laptop de Leo** (Actualizador → Dueño Remoto) y probar en la caja un par de precios nuevos y un
grupo (SAPHIRUS TEXTIL 250ML. con sus 53). Pasos en `scripts/lista_precios_PASOS.txt`.

**La decisión abierta se resolvió con el ensayo: Otter SÍ tiene un producto por código de barras.**
Excel regenerado de los `.DBF` de ese día: 2622 productos viejos → 4833 filas. Resultado real:

- 1292 precios cambiados, 3298 iguales, **2 cambios de código** (ENTRE AMIGOS y PUGLISI CABALLA,
  este último de $3500 a $7300: mirarlo en góndola), **142 productos nuevos** (cargados en el
  sistema viejo después de septiembre), 0 errores.
- **Grupos: 603 creados** (587 por producto + 16 por rubro). **124 respetados**: Leo ya había
  armado a mano filtros con el mismo nombre que el producto viejo (ALA 300ML., COCA COLA 1,5L.,
  QUENTO SNACK MEDIANO…). No se tocan, como estaba decidido.
- **99 SIN RESOLVER.** OJO, corregido el 13/11: de los tres tipos, los 12 códigos que en el
  sistema viejo usan dos productos (BUCKINGHAM, MILKA OREO, OZ…) **pudieron tocarse**: se aplicó
  la PRIMERA fila de ese código por abecedario —que puede ser la del otro producto— y el informe
  solo listaba la segunda como "no se toca". Hay que mirarlos (ver la auditoría, arriba). Los
  otros dos tipos sí quedaron como estaban: códigos NUEVOS
  agregados a un producto que ya existe (AQUARIUS 1,5L., BELDENT, COCA COLA 1,5L.…: hoy no se
  escanean y siguen sin escanearse, no se crean porque el nombre ya está tomado); y DON YEYO
  LACTAL, con 2 productos de ese nombre en Otter.
- **Leo reportó (13/11) que la caja daba "no registrado" con códigos que el sistema viejo sí
  conocía: eran los del segundo tipo (~86).** Arreglado en `planificar()`: si el producto con ese
  nombre lo reclamó una fila del **mismo código interno** del sistema viejo, el código es uno que
  le agregaron a ese producto y se crea, con su precio y en su grupo. Si el código interno es otro,
  sigue sin resolver. El informe los cuenta aparte en "Productos nuevos". **Falta: recompilar,
  actualizar el local y volver a correr ensayo + aplicar con un Excel regenerado** (es idempotente:
  lo ya aplicado no cambia; pasos 1 a 10 de `scripts/desplegar_auditoria_PASOS.txt`). Un grupo que
  armó Leo a mano (AQUARIUS 1,5L.…) no los suma: es suyo.
- 31 productos de Otter no vienen en el Excel y quedaron intactos.
- **Los COSTOS también vienen del sistema viejo (26/11/2026)**: Leo abría un producto en Precios y
  el Costo S/IVA, el Precio Costo y el % Ganancia estaban vacíos. El generador ahora escribe
  `Costo S/IVA`, `Precio Costo` y `% Ganancia` (de `COS_SIV`, `COS_STO`, `POR_STO`), y la
  reimportación los **pisa como al precio** (Leo los cambia allá, y el precio del Excel sale de esos
  costos). Un costo vacío o en 0 en el viejo no borra el de Otter, y un Excel sin esas columnas no
  toca costos. Con los `.DBF` de septiembre: 2414 de 2500 productos tienen costo, los tres números
  son coherentes con el precio y **todos llevan IVA 21 %**, el mismo de Otter
  (`IVA_POR_DEFECTO`); si aparece otro IVA, la cadena del Panel lo recalcularía con 21. Dio 4398
  costos cargados y 0 errores. Ojo con la pantalla: **un campo solo recalcula si se cambió**
  (`_texto_precio_visto`). Con los costos cargados, pasar por un campo con Enter/Tab sin tocarlo
  recalculaba la cadena y el precio quedaba con centavos que nadie puso ($4601 → $4600,73, en 2380
  de 2414 productos): el viejo guarda el precio redondo. **La app del celular NO lo hace** (mirado el
  1/12/2026: solo recalcula el campo que Leo editó, `_sinRecalcular`). Antes decía: **No se miró si la app del celular hace
  lo mismo.** Lo cuida `tests/test_costos_lista.py`.
- **Leo ya cambia los precios en OTTER, no en el sistema viejo** (confirmado por Matías el
  30/12/2026; hasta noviembre era al revés). **La reimportación no se repite más de rutina**: pisaría
  los precios y los costos que Leo cambió acá. Si hiciera falta, preguntarle antes a Matías.
- Generar el Excel necesita `pip install dbfread` aparte (no está en `requirements.txt`).

Últimos commits relevantes:
- **Respaldo diario verificado + cartel de arranque** — el sistema no tenía NINGUNA copia
  automática y con la base rota no abría en silencio. Ver la sección del riesgo más grande, abajo.
  **Falta recompilar y actualizar la PC del local: hasta entonces no está andando allá.**
- `blindar_local` — reescrito: ahora vigila el PUERTO y no el estado del servicio, guarda la
  evidencia antes de tocar nada, y cubre batería. **Falta correrlo en la PC del local.**
- Revisión de los 3 USBs antes de grabarlos: tres fallos encontrados y arreglados, con `tests/`
  traído al repo (hoy 32 pruebas, todas en verde).
- `16d9652` — memoria del proyecto en `CLAUDE.md`.
- `3799aae` — pantalla de precios sin depender del Excel, ventanas que entran en pantallas chicas,
  scroll del carrito con barra + flechas.
- `15de1a6` — la edición masiva de precios no se veía (la fila de "Aplicar %" quedaba tapada abajo
  del corte de `MarcoDesplazable`).
- `ff32d8a` — **el carrito de la Caja quedaba en blanco** al escanear o cargar a mano (ver detalle
  abajo, en "Decisiones que ya se tomaron"). Encontrado y arreglado en producción, en vivo, con el
  negocio ya anduviendo.

### Bugs encontrados y arreglados durante la instalación real

Estos son gotchas de infraestructura que van a volver a aparecer si se reinstala o se depura de
nuevo — documentados para no perder tiempo re-descubriéndolos:

- **`sc` en PowerShell NO es el comando de servicios de Windows.** Es un alias de `Set-Content`
  (escribir archivos). `sc query NombreServicio` no tira ningún error de servicio: silenciosamente
  intenta escribir un archivo llamado `query`. Para consultar servicios reales, usar
  `Get-Service -Name NombreServicio` o `sc.exe query NombreServicio` (con el `.exe` explícito).
- **El `StockService` puede quedar `Stopped`** después de una instalación o de que el
  `OtterActualizador` lo pare para actualizar (no lo relanza si algo falla, a propósito, para no
  frenar la actualización). Sin el servicio corriendo, `DuenoRemoto` da "no se pudo conectar"
  aunque IP, token y Tailscale estén perfectos. Diagnóstico: `Get-Service SistemaDualStockService`
  → si dice `Stopped`, `Start-Service SistemaDualStockService` (como administrador) y confirmar con
  `netstat -ano | findstr 8765` que algo quedó en `LISTENING`.
- **PowerShell abre en `C:\Windows\system32` cuando se lo ejecuta "como administrador"**, no en la
  carpeta donde se lo abrió antes — hay que volver a `cd` a la carpeta del proyecto.
- **PyInstaller puede fallar con `PermissionError` al recompilar un ejecutable que sigue corriendo**
  (o cuyo `.exe` quedó bloqueado por un proceso colgado/servicio activo). Antes de recompilar:
  cerrar la app y, si es un servicio, pararlo (`Get-Service` / `Start-Service` / `sc.exe`).
- **Copiar `dist\` entera a un pendrive con `Copy-Item` tarda más de una hora.** Son decenas de
  miles de archivos chicos (10 apps en `--onedir`) y `Copy-Item` los manda de a uno, sin mostrar
  progreso: en el local se perdió una hora mirando una consola quieta. Dos cosas: **el Actualizador
  solo mira 5 de las 10 carpetas** (`OtterActualizador`, `MaestroCaja`, `MaestroDueno`,
  `StockService`, `DuenoRemoto` — ver `buscar_origen` y `APPS_LOCAL`/`APPS_REMOTO`; desde octubre
  2026 también `ApiCelular`, opcional, y para el local se lleva además `OtterBlindaje`), así que la
  mitad de los bytes se copiaban al pedo; y **`robocopy /E /MT:16` es varias veces más rápido** con
  archivos chicos y va diciendo en cuál va. Ojo: `robocopy` devuelve 1, 2 o 3 cuando salió todo
  bien — el error recién empieza en 8.
- **`OtterActualizador` frena limpio ante un archivo bloqueado** (`PermissionError`) sin borrar la
  instalación anterior — es el comportamiento correcto, ante la duda no rompe nada. Solución:
  cerrar el `.exe` que está bloqueando (Task Manager si hace falta) y volver a apretar
  "ACTUALIZAR".
- **`Write-Host "Listo"` después de un `robocopy` SIEMPRE dice Listo**, haya copiado o no: no mira
  el resultado. El 9/11/2026 las 7 copias fallaron con `ERROR 3` (el pendrive no estaba enchufado)
  y la consola terminó en verde igual. El chequeo va **adentro** del bucle, con
  `if ($LASTEXITCODE -ge 8)` — y 1, 2 y 3 son éxito en robocopy.
- **El pendrive no siempre agarra `E:`.** Mirarlo con
  `Get-Volume | Where-Object DriveLetter | Select-Object DriveLetter, FileSystemLabel` antes de
  copiar, en vez de dar la letra por sentada.
- **`robocopy /E` deja los archivos que ya no existen en la versión nueva.** Para una carpeta de
  PyInstaller eso puede dejar un `.pyd` viejo al lado del nuevo. Va `/MIR`, que espeja exacto —
  apuntando a `E:\<app>` carpeta por carpeta, **nunca a `E:` suelto**.
- **Git en la laptop de Matías no tenía identidad configurada**, así que `git merge` fallaba con
  "Committer identity unknown" dejando el merge **a medias** (con `MERGE_HEAD`). Se arregla con
  `git config --global user.name/user.email`. Y si ya quedó a medias, **no se vuelve a mergear**:
  `git status --short` muestra los archivos ya staged y se termina con `git commit -m "..."`.
- **El editor por defecto de git ahí es Vim**, y salir sin guardar **aborta el commit del merge**
  (parece que el merge no se hizo, pero quedó a medias). Salir es `Esc` y después `:wq`. Para que
  no vuelva a aparecer: `git config --global core.editor notepad`, o mergear con `-m`.
- **`git pull` en la laptop de Matías puede preguntar `Unlink of file '.git/objects/pack/pack-….idx'
  failed. Should I try again? (y/n)`** (23/11/2026). Se contesta `n` todas las veces: el código ya
  bajó, lo dice la línea `Fast-forward`. Es git ordenando sus archivos internos (el auto-gc), y uno
  de ellos lo tiene abierto otro programa (VS Code, el antivirus). Contestar `y` solo lo hace
  preguntar de nuevo. Se confirma con `git log --oneline -1`.
- **Actualizar SOLO la Caja, sin build completo** (16, 20 y 23/11/2026, para cambios que solo
  tocaban cómo se ve la Caja). Se copia solo `MaestroCaja`, a mano, sin el Actualizador. Vale
  **solo para `MaestroCaja` y `MaestroDueno`**, que guardan todo en la carpeta padre:
  - **Nunca para `DuenoRemoto`.** Su `config.ini`, con el token real, vive ADENTRO de su carpeta:
    apartarla lo deja sin conexión, y recuperarlo obliga a tipear el token (regla 4). **Tampoco para
    `StockService` ni `ApiCelular`**: un servicio se para y se actualiza con `update`, y eso lo hace
    el Actualizador.
  - **Lleva todo el `pos_core` de `main`, no solo el cambio que se quería.** Antes, mirar
    `git diff <versión del local>..HEAD -- sql pos_core/db.py pos_core/sales.py`: si cambió la forma
    de la base o cómo se graba una venta, la Caja nueva no puede convivir con el servicio y el Panel
    viejos, y va el build completo.
  - **El pendrive de emergencia no se entera**: `USB_Caja` queda como estaba hasta el próximo build
    completo.
  - **Se revisa el ORIGEN antes de tocar el destino.** El 16/11 los primeros pasos apartaban la Caja
    con `Rename-Item` y recién después copiaban. En la PC del local el pendrive era `D:` y no `E:`:
    robocopy falló con `ERROR 3` y la Caja quedó sin carpeta hasta que se volvió a la anterior. El
    bloque de abajo no toca nada si no encuentra la Caja nueva en el pendrive, y si la copia falla
    vuelve solo a la anterior. En la PC del local el pendrive entró como **`D:`** las dos veces.
  - **Desde el 3/12/2026 (laptop Linux) la Caja no se compila suelta**: sale del build de GitHub del
    código de hoy, y al pendrive va sola con `scripts/pasar_build_al_pendrive.sh MaestroCaja` (desde
    `~/SistemaDual-src`; frena si el build no es el de `main`, copia a `MaestroCaja.copiando`, la
    renombra al final y expulsa el pendrive). En Windows era la línea 1/11 de `build_all.bat` y un
    `robocopy dist\MaestroCaja E:\MaestroCaja /MIR`.
  - En el local, PowerShell como administrador y la Caja cerrada. `$resp` es el nombre de la copia
    de la Caja anterior, uno nuevo cada vez: si ya existe, el bloque no toca nada.
    ```
    $u = "D:"; $resp = "MaestroCaja.antes_<algo>"
    if (-not (Test-Path "$u\MaestroCaja\MaestroCaja.exe")) { Write-Host "En $u no esta MaestroCaja (no se toco nada)" -ForegroundColor Red } elseif (Test-Path "C:\SistemaDual\$resp") { Write-Host "Ya existe $resp (no se toco nada)" -ForegroundColor Red } else {
        Rename-Item C:\SistemaDual\MaestroCaja $resp -ErrorAction Stop
        robocopy "$u\MaestroCaja" C:\SistemaDual\MaestroCaja /E /XD database logs tickets backups SYNC_DATA /XF config.ini | Out-Null
        if ($LASTEXITCODE -ge 8 -or -not (Test-Path C:\SistemaDual\MaestroCaja\MaestroCaja.exe)) {
            Remove-Item C:\SistemaDual\MaestroCaja -Recurse -Force -ErrorAction SilentlyContinue
            Rename-Item "C:\SistemaDual\$resp" MaestroCaja
            Write-Host "FALLO la copia: se dejo la Caja de antes" -ForegroundColor Red
        } else { Write-Host "OK: Caja nueva copiada" -ForegroundColor Green }
    }
    ```
    Si la Caja nueva no abre, se vuelve a la anterior con `Remove-Item C:\SistemaDual\MaestroCaja
    -Recurse -Force; Rename-Item C:\SistemaDual\<la de $resp> MaestroCaja`.
  - **En un bloque para pegar en la consola, `} else {` va en la misma línea.** Al pegar, un
    `if {…}` que cierra al final de la línea se ejecuta ahí mismo, y el `else` de la línea siguiente
    da error. Y no se puede escribir `"$resp:"`: PowerShell lee `$resp:` como una variable con
    ámbito (como `$env:`). Va `"$resp (…)"`.

### El Dueño Remoto se cayó dos veces en el mismo día (septiembre 2026)

Leo llegó a su casa y no pudo conectar, con Tailscale **en verde de las dos puntas** y la PC del
local encendida. Pasó dos veces el mismo día. Lo que se aprendió:

- **Tailscale en verde solo dice que la VPN está bien.** No dice que haya algo escuchando. Todo el
  tiempo que se pierde mirando IPs y tokens es tiempo perdido: el problema está más arriba.
- **"La PC está encendida" no alcanza.** Suspendida, hibernada o con la sesión cerrada es, para la
  red, lo mismo que apagada.
- **La causa de fondo, confirmada el 9/9/2026 leyendo `sc.exe qc` en la PC del local: el servicio
  estaba en `DEMAND_START` (Manual), no en `Automatic`.** No hacía falta que nadie lo parara: **cada
  vez que se reiniciaba la PC, el servicio no volvía**. En los eventos de esa misma máquina se ven
  reinicios el 8/9 a las 00:44, el 8/9 a las 16:18 y el 9/9 a las 08:15 — cada uno dejó a Leo sin
  conexión. Cuando se corrió el blindaje, el servicio estaba parado otra vez (tercera vez).
- **Es un bug del instalador, no de esa máquina.** `win32serviceutil.HandleCommandLine` con
  `install` y sin `--startup auto` registra el servicio en Manual: es el default de pywin32. **No
  se nota nunca el día de la instalación**, porque uno lo arranca a mano y queda corriendo; se nota
  al primer reinicio, cuando ya no hay nadie mirando. Le habría pasado igual a todos los clientes
  siguientes. Arreglado en tres lugares: el instalador pasa `--startup auto` y configura los
  reintentos de Windows, el propio `StockService.exe install` fuerza `--startup auto` si no se lo
  dan, y el USB de Mantenimiento **detecta el arranque Manual y lo corrige solo**
  (`_verificar_arranque_automatico`). El instalador además ahora verifica el TIPO DE ARRANQUE y no
  solo que el servicio esté corriendo: que corra hoy no dice nada de mañana, y "mañana" era
  justamente cuando fallaba.
- **Pararlo para recompilar y no relanzarlo es una causa REAL pero secundaria** (el `.bat` no lo
  relanza, y el `OtterActualizador` solo lo hace si estaba corriendo antes). Sigue valiendo el
  gotcha documentado arriba.

**El diagnóstico que separa las causas en dos pasos** (se puede hacer entero desde el celular):

1. App de Tailscale: ¿el nodo del local figura **online**? Si dice offline, la PC está dormida o
   Tailscale se cayó ahí — no se arregla en remoto.
2. Navegador: `http://<ip>:8765/health`. Si contesta **algo**, aunque sea
   `{"ok": false, "error": "token inválido"}`, **el servicio está vivo** (rechaza porque el
   navegador no manda el token) y el problema es del lado del Dueño Remoto. Si no carga nada, el
   servicio está caído.

Desde una PC el equivalente es `Test-NetConnection <ip> -Port 8765`: **`PingSucceeded: True` con
`TcpTestSucceeded: False` significa exactamente "la red llega, no hay nada escuchando"**.

**El blindaje quedó en `scripts/blindar_local.ps1`** (con sus pasos en texto plano al lado, en
`scripts/blindar_local_PASOS.txt`). Se corre una vez, como administrador, en la PC del local, y
cierra las tres causas: servicio en `Automatic` + reintentos, una tarea programada `OtterWatchdog`
cada 5 minutos (deja registro en `C:\SistemaDual\watchdog\watchdog.log`, que ahora rota al MB),
la PC que no se suspende más, y Tailscale en modo *unattended* — sin esto último Tailscale se
desconecta al cerrar la sesión de Windows, que es el sospechoso principal del caso "prendida pero
no responde". **El script no está probado en Windows real todavía.**

**La primera versión del blindaje no alcanzaba, y se reescribió.** Lo que estaba mal:

- **Vigilaba el estado del servicio, no el puerto.** La API remota se levanta ADENTRO del servicio
  con `iniciar_si_esta_habilitado()`, que loguea y sigue si falla. O sea que el servicio puede
  decir `Running`, el watchdog darlo por bueno, y que no haya nadie escuchando en el 8765: para
  Leo eso es "no me puedo conectar" y para el watchdog era todo normal. **Ahora abre el puerto**,
  que es lo único que le importa al Dueño Remoto. Con dos frenos: no reinicia si `[remoto]
  habilitado` no es `true` (si no, reiniciaría cada 5 minutos para siempre), y se planta después
  de 3 reinicios en 24 hs — si el puerto sigue muerto, reiniciar no es la solución.
- **`tailscale up --unattended` casi seguro fallaba.** Tailscale contesta que hay que repetir
  TODOS los flags no-default y no aplica nada. Va con `tailscale set --unattended=true`, que
  cambia una sola preferencia, y `up` queda de respaldo.
- **`powercfg` solo cubría enchufado.** Si es notebook, se dormía igual apenas se corta la luz,
  que es justo cuando más importa. Se corrigió a AC y DC — **y aun así siguió sin alcanzar**, ver
  el punto siguiente.
- **La PC se siguió suspendiendo DESPUÉS de correr el blindaje** (10/9/2026). `powercfg /change`
  toca **solo el plan de energía activo**: si Windows cambia de plan (una actualización, el
  software del fabricante, alguien que toca el icono de la batería), los tiempos vuelven y la PC
  se duerme igual. Ahora se recorren **todos los planes** con `setacvalueindex`/`setdcvalueindex`
  sobre `SUB_SLEEP`, se apaga la hibernación (`powercfg /hibernate off`), y **se verifica leyendo
  la config de vuelta** en vez de darla por aplicada.
- **La placa de red se apaga sola "para ahorrar energía", y eso no se ve en `powercfg`.** La PC
  queda despierta pero desaparecida de la red: es exactamente el síntoma "está prendida y no
  responde", y no lo tapa ninguno de los otros arreglos. El blindaje ahora corre
  `Disable-NetAdapterPowerManagement` en cada placa física. Ojo: reinicia el adaptador, así que
  corta la red un instante — el script avisa antes.
- **Que la pantalla esté negra NO es que la PC duerma.** El blindaje deja el monitor apagándose a
  los 10 minutos a propósito. Antes de perseguir una suspensión, mirar si el `/health` sigue
  contestando: si contesta, la PC está viva y solo se apagó la pantalla. Los eventos
  **Kernel-Power Id 42** (se durmió) y **107** (despertó) lo confirman sin adivinar, y el paso 0
  del blindaje ahora los guarda junto con `powercfg /a` y `powercfg /lastwake`.
- **Se perdía la evidencia.** El paso 0 guarda `sc.exe qc`, el estado del servicio, la cola del
  log y 7 días de errores del sistema en
  `C:\SistemaDual\watchdog\estado_antes_del_blindaje.txt` **antes** de cambiar nada. Es la
  última chance de saber por qué se paró la segunda vez: después el `StartupType` queda en
  `Automatic` y esa pista desaparece. **Ese archivo hay que mirarlo.**

### Soporte remoto: que la próxima no obligue a viajar (septiembre 2026)

Cada causa nueva obligaba a manejar hasta Casilda. **`scripts/soporte_remoto.ps1`** deja la PC del
local reparable a distancia por **SSH sobre Tailscale**: reiniciar el servicio, leer logs, correr
el blindaje otra vez, todo desde casa o desde el celular.

- **Windows 10 Home no tiene RDP**, pero **sí trae el servidor OpenSSH de Microsoft** como
  característica opcional. No es software de terceros: en la PC que cobra la plata del negocio no
  se instala cualquier cosa.
- **El firewall se limita a `100.64.0.0/10`** (el rango de Tailscale). Esto NO es "abrir el
  puerto 22": desde internet no se llega, igual que la API remota (regla 1).
- **Se crea un usuario aparte, `otter_soporte`**, y al del cajero NO se le toca nada. Ponerle
  contraseña al usuario que abre la caja a las 8 de la mañana sería romper la regla 6. El usuario
  de soporte además se oculta de la pantalla de inicio de sesión.
- **El servicio `sshd` va en `Automatic` con reintentos**, por la misma razón que el
  `StockService`: un soporte remoto que no levanta tras un reinicio no sirve para nada.
- **Hay que fijarle el shell a OpenSSH (`HKLM:\SOFTWARE\OpenSSH\DefaultShell`).** Sin eso la
  conexión **autentica bien** y después muere con `shell request failed on channel 0`: parece un
  problema de contraseña o de red y no es ninguno de los dos — ya estás adentro, lo que falta es
  qué consola abrir. Pasó en la PC del local y costó un rato entenderlo.
- **Probarlo con datos móviles antes de irse del local.** Si no entra estando ahí, tampoco va a
  entrar desde casa.
- **Es una decisión de Matías con su cliente**, no algo que se instale sin avisar: Leo tiene que
  saber que su proveedor puede entrar a esa PC a reparar.
- Para ver la pantalla (la GUI de la Caja) SSH no alcanza. Si algún día hace falta, RustDesk
  apuntado a la IP de Tailscale, nunca a sus servidores.

**Dos cosas que se aprendieron corriéndolo en la PC del local (10/9/2026):**

- **Un chequeo que depende del idioma de Windows no es un chequeo.** La verificación de que la PC
  no se suspende buscaba la palabra `Index` en la salida de `powercfg`; el Windows del local está
  en español y dice `Índice`, así que daba **siempre** cero coincidencias y la tabla marcaba NO
  **aunque los cambios hubieran entrado perfecto**. Ahora se buscan los valores hexadecimales, que
  son iguales en cualquier idioma. `tests/test_blindaje.py` falla si vuelve a aparecer un
  `Select-String 'Index'` (o 'Running', 'Enabled'…) sobre la salida de un comando de Windows.
- **Una verificación que no verifica es peor que ninguna.** La fila "Usuario de soporte" de la
  tabla dijo **SI** con el usuario `otter_soporte` **inexistente**: se marcaba OK apenas terminaba
  el bloque sin tirar error, no porque el usuario estuviera creado. Matías se enteró recién al
  querer entrar por SSH, ya con el blindaje "terminado". Ahora se comprueba con `Get-LocalUser` y,
  si el módulo `LocalAccounts` no está, con `net user` — que está en Windows desde siempre. El
  test falla si alguna fila de la tabla se gana el SI sin comprobar nada.
- **`Add-WindowsCapability` baja OpenSSH de Windows Update**, no lo saca del disco. En la PC del
  local el servicio de Windows Update estaba deshabilitado (común en máquinas donde alguien "apagó
  las actualizaciones") y la instalación moría con `0x8024001e` sin que se entendiera por qué.
  Ahora el script lo prende, reintenta, y **lo vuelve a dejar como estaba**: si el dueño lo
  deshabilitó a propósito, no somos quién para cambiárselo. Si aun así falla, el `.msi` oficial de
  `github.com/PowerShell/Win32-OpenSSH/releases` (es de Microsoft) no depende de Windows Update.

**`OtterBlindaje.exe` es la forma cómoda de correr todo esto**: un botón que ejecuta
`blindar_local.ps1` y, si se tilda, `soporte_remoto.ps1`. **Ejecuta los `.ps1`, no los
reimplementa** — duplicar esa lógica sería garantizar que en tres meses una mitad esté arreglada
y la otra no. Los `.ps1` siguen sirviendo solos (se bajan de GitHub y se corren en una consola);
el `.exe` es para no tener que pegar comandos con el negocio esperando. Guarda una copia de la
pantalla en el Escritorio, para poder mandarla. Lo cuida `tests/test_blindaje.py`, que además
falla si alguien copia los comandos de PowerShell adentro del `.py`.

### El riesgo más grande no era ese: no había NINGÚN respaldo (septiembre 2026)

Buscando por qué se cayó el Dueño Remoto apareció algo peor, que nunca habíamos mirado: **el
sistema no tenía copias de seguridad automáticas**. La base se copiaba solo cuando corría
`OtterActualizador` o cuando el USB de Mantenimiento la encontraba corrupta — o sea casi nunca. Y
el rescate de último recurso del USB (`_restaurar_backup_mas_reciente`) buscaba justamente esas
copias, así que el día que hiciera falta no iba a encontrar nada. El disco que falla se lleva las
ventas, el stock y los 4587 productos que costó migrar del sistema viejo.

Peor todavía, la otra mitad: con la base dañada los `.exe` **están compilados sin consola**, así
que el cajero hacía doble clic a las 8 de la mañana y no pasaba absolutamente nada. Ni un cartel,
ni un archivo. Verificado, no supuesto.

Lo que quedó hecho:

- **`pos_core/respaldo.py`** — copia diaria adentro del `StockService`, que es lo único que ya
  corre 24/7 y arranca con Windows (no depende de que nadie se acuerde). Usa la API de backup de
  SQLite y no una copia de archivo (con WAL, copiar el `.db` suelto puede llevarse una base a
  medio escribir), **la verifica con `integrity_check` antes de darla por buena**, escribe a un
  temporal para no dejar una copia incompleta con nombre de copia buena, conserva 14 días y no
  corre con menos de 300 MB libres. Van en `backups\`, fuera de `database\`.
- **`pos_core/arranque.py`** — envuelve el arranque de las cuatro apps. Si algo falla antes de que
  exista la ventana, **lo dice en un cartel**, lo escribe en `logs/arranque.log`, y si el problema
  es la base ilegible ofrece restaurar la copia mostrando de qué día es y qué se perdería. La base
  dañada no se borra: queda al lado como `stock.db.danada_<sello>`. Antes de reemplazar el archivo
  llama a `db.cerrar_conexion()` — en Windows, pisar un archivo abierto falla, y eso rompía la
  restauración justo cuando tiene que funcionar.
- **El USB de Mantenimiento**, tres cosas del mismo tipo que el bug del `config.ini`: ya no puede
  pisar `backups\` del cliente con los del espejo; el informe ahora **dice si el negocio está
  respaldado y desde cuándo** (una copia de tres semanas es casi lo mismo que ninguna, y si está
  atrasada lo más probable es que el servicio esté parado); el rescate de último recurso mira
  también las copias diarias; y **cada paso va aislado**, porque con la base rota y sin ninguna
  copia el mantenimiento moría con un traceback y sin informe, justo cuando el informe es lo único
  que queda.
- **El `OtterActualizador` borraba el `config.ini` del Dueño Remoto.** Reemplaza la carpeta de
  cada app entera (`os.rename` de la vieja + `copytree` de la nueva). En el Maestro eso no
  importaba porque el config y la base viven en la carpeta padre, pero **el config del Dueño
  Remoto vive ADENTRO de su carpeta** — con la IP de Tailscale y el token reales. Actualizar la
  laptop de Leo lo dejaba sin panel, y recuperarlo obliga a tipear el token a mano, que es
  justamente lo que prohíbe la regla 4. Ahora el `copytree` ignora los datos del cliente y se
  reponen después desde la carpeta anterior; de paso, tampoco se cuelan el `config.ini` y la
  `database\` de prueba que quedan en `dist\` al probar los `.exe`. Lo cuida
  `tests/test_actualizador.py`.
- **Restaurar la copia fallaba EN WINDOWS, y solo se vio corriendo las pruebas ahí.** La
  restauración hacía `os.replace()` para apartar la base dañada: en Linux eso funciona con el
  archivo abierto, en Windows NO — el intento de arranque que acaba de fallar todavía tiene su
  handle, el rename tira "el archivo está en uso" y **la restauración entera abortaba**, dejando
  la caja sin abrir. Justo lo que este código existe para evitar. Ahora la base dañada se **copia**
  a un lado en vez de moverse, y la copia sana se escribe **encima** con `shutil.copyfile` (abrir
  en modo escritura sí se puede sobre un archivo abierto) con reintentos, por si el antivirus o el
  indexador están mirando el archivo en ese instante. Si ni siquiera se puede guardar la dañada,
  **se restaura igual y se avisa**: sin restaurar el negocio no abre, que es peor (regla 6).
- **Correr `tests/correr_todos.py` en Windows es obligatorio antes de compilar** (desde el 3/12/2026
  lo impone el CI: el job que compila los `.exe` depende de las pruebas en Linux y en Windows). Ese bug no
  aparecía en Linux, y `tests/test_usb_mantenimiento.py` ni siquiera arrancaba allá: tenía
  `sys.path.insert(0, "/home/user/1")` — la ruta absoluta del sandbox— hardcodeada. Las pruebas
  que solo se corren en Linux dan una seguridad que no es real.
- **Los logs rotan.** `stock_daemon.log` y el del watchdog escribían para siempre. Un disco lleno
  es una de las formas de corromper una base SQLite en uso: el remedio no puede causar la
  enfermedad.

**Un susto que no era**: `PRAGMA synchronous` nunca se toca en el código, pero el default de
SQLite es `FULL` (verificado, no supuesto), así que un corte de luz **no** pierde ventas ya
cobradas. No hay nada que hacer ahí.

Un detalle que confundió el diagnóstico: **cada app guarda su `config.ini` al lado de su propio
`.exe`** (las tres del Maestro son la excepción: comparten el de la carpeta padre). En la laptop
de Leo el config vive en `C:\Otter\DuenoRemoto\`, no en `C:\SistemaDual\` — y **el Dueño Remoto
solo lo escribe cuando logra conectar por primera vez**, así que "no existe" puede significar "esta
instalación nunca conectó", no que se haya borrado algo.

### Revisión previa a armar los 3 USBs (septiembre 2026)

Antes de que Matías grabara los pendrives se revisó todo el circuito USB y se encontraron
tres cosas, las tres arregladas y con test que las cuida (ver `tests/`):

- **El USB de Mantenimiento pisaba el `config.ini` real del cliente.** La lista de exclusiones
  de `reparar_archivos_app` solo se aplicaba a las CARPETAS, no a los archivos sueltos: la
  base (`database\`) estaba protegida, pero el `config.ini` de la raíz —donde viven el token
  y la IP de Tailscale reales— se reemplazaba por el del espejo. Y el espejo trae el de
  prueba, porque `build_all.bat` copiaba `dist\<App>\` entero y ahí queda todo lo que las
  apps se crean al probarlas (`config.ini`, `database\`, `logs\`, `tickets\`). Resultado:
  conectar el USB para reparar dejaba al Dueño Remoto sin conexión, sin decir nada.
  Ahora el filtro corre también archivo por archivo Y el `.bat` limpia los datos del espejo.
- **Un pendrive reusado rompía la pantalla de precios.** `init_db()` hace `CREATE TABLE IF NOT
  EXISTS`: sobre una base que ya existe NO agrega las columnas nuevas. Con una base anterior
  a septiembre y el ejecutable nuevo encima, la caja vendía bien pero Precios tiraba
  `no such column: subrubro`. Ahora las cuatro apps arrancan con `pos_core.db.preparar_base()`
  (init + migración), y si la migración falla **no** se propaga el error: la app abre igual.
- **Reparar a mano la carpeta de un USB lo trataba como Maestro** y le copiaba adentro
  `MaestroCaja\`, `MaestroDueno\` y `StockService\`. Ahora el tipo se deduce del contenido
  (`tipo_de_instalacion`).

### El USB de Mantenimiento apuntado a mano a la laptop de Leo (21/9/2026)

Después del mantenimiento en el local, Matías abrió el USB en la laptop de Leo y usó
"reparar una única carpeta a mano" sobre `C:\Otter`. **`tipo_de_instalacion()` solo sabe
distinguir USB de Maestro**: si no encuentra `USB_Caja.exe` ni `USB_Dueno.exe`, devuelve
`MAESTRO` por descarte. Resultado: copió `MaestroCaja\`, `MaestroDueno\` y `StockService\`
adentro de `C:\Otter` (2642 archivos) — o sea **`MaestroDueno.exe` en la laptop de Leo, que
es exactamente la regla 2**. Se borraron las tres carpetas a mano y listo.

- **`DuenoRemoto\` no se tocó** y su `config.ini` (token e IP reales) quedó intacto: no está
  en `_MAPA_ESPEJO`, así que el espejo no tiene nada que copiarle.
- Es el **mismo bug** que el del USB reusado, un escalón más arriba: ahí se arregló que una
  carpeta de USB no se tratara como Maestro, pero cualquier otra carpeta sigue cayendo en
  `MAESTRO` por descarte. **En la laptop no hay nada que correr con este USB**: se mantiene con
  el `OtterActualizador`.
- Arreglo pendiente (Matías lo postergó el 21/9): que `tipo_de_instalacion` reconozca una
  instalación de Dueño Remoto —o directamente cualquier carpeta que no tenga las apps del
  Maestro— y **no copie nada** en vez de asumir el Maestro. El default por descarte, acá, es el
  error más caro posible.

Además: **un USB de emergencia por pendrive, con el `.exe` en la raíz.** La detección
automática busca `USB_Caja.exe` / `USB_Dueno.exe` en la raíz de cada unidad, no en subcarpetas,
y dos apps en la misma raíz chocarían sus carpetas `_internal\` de PyInstaller. El README decía
que se podían poner las dos en un mismo pendrive: se corrigió.

### Reimportar la lista de precios sin romper los filtros (septiembre 2026)

Matías pidió poder volver a sacar la lista de precios del sistema viejo y que, después de
importarla, **los filtros que el dueño tiene armados sigan armados pero con los precios
nuevos**. Revisando el circuito aparecieron tres cosas que lo rompían:

- **El código de Otter NO es estable entre extracciones.** Sale del PRIMER código de barras
  del producto (`scripts/generar_lista_precios.py`, `armar()`). Si en el sistema viejo le
  agregaron, borraron o reordenaron un código de barras, la lista nueva trae otro código
  para el MISMO producto. `excel_import.cargar_masivo` empareja solo por código: no lo
  encontraba y **creaba un producto nuevo al lado**. El viejo quedaba con el precio de antes
  y, como **los filtros guardados son listas de códigos**, el filtro seguía señalándolo. El
  dueño veía el filtro armado, con el precio desactualizado, y el producto con el precio
  bueno afuera de todo filtro. El desempate `-2` de las colisiones tiene el mismo problema:
  cuál de los dos se lo lleva depende del orden del `.DBF`.
- **El Excel le borraba el proveedor a los 4587 productos.** `escribir_importacion` escribe
  la columna Proveedor vacía (a pedido de Matías) y el UPDATE hacía `proveedor=?`. Cada
  reimportación lo vaciaba, en silencio.
- **Un filtro se encoge solo y se puede perder.** `aplicar_filtro` ignora sin decir nada los
  códigos que ya no existen, y el Panel, al abrir un filtro guardado, se queda solo con los
  que encontró: si el dueño después aprieta "Guardar", **la pérdida queda escrita**.

Lo que se hizo, en **`pos_core/actualizacion_precios.py`** (decidido con Matías, no
re-litigar):

- **Solo se pisa el precio.** El nombre y el proveedor cargados en Otter se conservan, y el
  stock no se toca.
- **Si el código no existe pero hay UN producto activo con el mismo nombre**, es el mismo
  producto con el código cambiado: se le actualiza el precio Y el código, y ese código se
  arrastra a **`Filtros_Guardados`, `Ofertas`, `Configuracion_Alertas` y `Alertas_Enviadas`**.
  El historial (`Detalle_Ventas`, `Movimientos_Stock`, `Lineas_Eliminadas`) **no se toca**:
  ya pasó, y guarda su propio snapshot de nombre y precio.
- **Si hay varios productos con ese nombre, o el nombre ya lo tomó otra fila, no se adivina**:
  va al informe. Misma regla que el emparejado de facturas PDF — equivocarse acá le cambia el
  precio al producto equivocado y lo cobra la caja.
- La comparación de nombres es **exacta** sobre `matching.normalizar` (sin acentos, sin
  puntuación, minúsculas). Nada de parecidos ni porcentajes: el nombre sale del mismo campo
  del mismo `.DBF` en las dos extracciones, así que cuando el producto es el mismo coincide
  igual.
- **Dos pasadas, y el orden importa.** Primero las filas cuyo código ya existe (reclaman su
  producto), después las que buscan por nombre entre los no reclamados. Al revés, cuando el
  código viejo de un producto pasa a ser el de otro, los dos se pelean por el mismo registro.
- **Lo que está en disputa no se aplica (13/11/2026).** Un código que viene en dos filas con
  precios distintos (en el sistema viejo ese código de barras lo usan dos productos) no se toca:
  antes se aplicaba la primera fila por abecedario y solo la segunda iba al informe. Y si dos
  filas del mismo nombre son productos viejos DISTINTOS (otro código interno) y en Otter hay uno
  solo libre con ese nombre, ninguna se lo lleva. El 11/11 pasó con 12 códigos y con PUGLISI
  CABALLA. Si las filas repetidas traen el mismo precio, se aplica una vez.
- **Los productos de Otter que no vienen en el Excel quedan intactos**, y el informe dice
  cuántos son (los 8 de colisión cargados a mano, o los que el dueño creó en el Panel).
- **Hay un ENSAYO que no escribe nada**, y es el botón 1 de la pantalla. `analizar()` y
  `aplicar()` usan la MISMA función de planificación a propósito: un ensayo que se calcula
  distinto de lo que después se ejecuta es peor que no tener ensayo. Y `aplicar()` vuelve a
  planificar sobre la base de ahora, porque el ensayo pudo correrse hace rato.
- El informe se muestra en pantalla **y se guarda en el Escritorio**: lista productos uno por
  uno y no entra en una foto, pero el archivo se puede mandar.
- **Cada producto va en su propia transacción**: con 4587 filas, que una falle no puede tirar
  abajo las 4586 que estaban bien.
- **Es idempotente**: reimportar el mismo Excel no cambia nada.
- `_escritorio()` del Actualizador se mudó a **`pos_core.paths.carpeta_escritorio()`**, porque
  el Panel la necesita igual y tenerla copiada en los dos garantizaba que en tres meses una
  mitad estuviera arreglada y la otra no.
- **La carga masiva de siempre ("Subir Excel/CSV") no se tocó**: sigue siendo la carga
  INICIAL, la que crea productos. Lo nuevo va en un bloque aparte arriba.
- Lo cuida `tests/test_lista_precios.py`, que **abre el filtro guardado y lee los precios que
  salen** en vez de mirar la tabla `Productos` — el filtro podría estar bien y el producto
  correcto afuera, que es exactamente el bug. Lo prueba por los tres caminos: la función, la
  pantalla del Panel y la API remota levantada de verdad.
- **El orden de despliegue es el de siempre: PRIMERO la PC del local, DESPUÉS la laptop.**
  `actualizacion_precios.analizar` y `.aplicar` son entradas nuevas de la allowlist, que vive
  en el `StockService` del local. Con el local viejo, los botones contestan "función no
  permitida".

**Los GRUPOS (noviembre 2026).** Matías pidió que los "grupos" con los que el dueño cambia
precios en masa en el sistema viejo existieran también en Otter. **Hay dos cosas distintas y
quedaron las dos.** La primera vez se entendió mal (se hicieron los rubros, y Matías aclaró que
se refería a los otros): si vuelve a aparecer la palabra "grupo", son los de PRODUCTO.

**1. Por PRODUCTO — 683, son los que pidió.** En el sistema viejo un producto es UNA entrada de
`MAS_STO` con **varios códigos de barras** (`BAR_STO`): "SAPHIRUS TEXTIL 250ML." son **53 códigos
que valen todos $4601**, y el dueño les cambia el precio una vez. **En Otter cada código es un
producto suelto** (así entró el catálogo), así que para subirle el precio a ese producto había que
cambiar 53 precios a mano. Los más grandes: SAPHIRUS TEXTIL 250ML 53, QUENTO SNACK MEDIANO 48,
SAPHIRUS AEROSOL 35, AMBAR SAHUMERIOS 27, SAPHIRUS DIFUSOR 26. De 704 productos con código de
barras, **683 tienen más de uno**; uno solo no forma grupo.

**2. Por RUBRO — 16.** Los de `ARC_RUB.DBF`: ALMACEN 676, LIMPIEZA 375, BEBIDAS 266, KIOSCO 239,
HIGIENE 226, VARIOS 184, LACTEOS 148, LA VIRGINIA 109, CONGELADOS 89, PERFUMERIA 89, SNACK 48,
CIGARRILLOS 17, TABACO 17, PUCHOS 11, GAONA 5, NAVIDAD 1. Sirven para otra cosa ("subile 10% a
toda la limpieza") y **Matías decidió dejarlos**. El SUBRUBRO no se trae: 16 de las 20
combinaciones son `<rubro> / GENERAL`, no agrupa nada.

**El `Otter_importar_*.xlsx` cambió, y esto era un bug aparte:** ahora emite **una fila por CÓDIGO
DE BARRAS** (4596) y no una por producto viejo (2500). Con una fila por producto, la actualización
de precios dejaba **~2000 códigos de Otter sin actualizar** — los que no son el "primero" de su
producto. Lleva tres columnas nuevas que la carga masiva de siempre ignora: `Rubro`, `Grupo` y
`Codigo interno`.

- Cada grupo queda como un **filtro guardado** con la marca `"origen"` adentro del JSON
  (`grupo_sistema_viejo` o `rubro_sistema_viejo`). Esa marca es lo que permite saber, en la
  importación siguiente, cuál se puede volver a armar solo y cuál lo armó el dueño.
- **El grupo por producto se reconoce por `cod_viejo`, no por el nombre.** Cuando dos productos
  viejos se llaman igual (pasa 8 veces: MATARAZZO FIDEOS, BC MERMELADA, ELVIVE 200ML...) al nombre
  se le agrega el precio para distinguirlos — y el precio cambia. Sin el código interno adentro,
  cada importación dejaría un filtro huérfano al lado del nuevo. Con él, **se renombra**.
- **Un filtro del dueño con el mismo nombre NO se pisa nunca**: va al informe diciendo por qué. Y
  si el dueño edita uno de los nuestros (desde el Panel o el celular, que lo guardan **sin** campos
  extra), pierde la marca y pasa a ser suyo — correcto, lo ajustó a mano.
- El rubro se carga también en la **columna Rubro del producto** (`categoria`), pero **solo si está
  vacía**: si el dueño puso una a mano, manda la suya.
- **Un Excel sin esas columnas no toca ningún grupo.** Es la compatibilidad con los archivos ya
  generados: un archivo viejo nunca borra los grupos.
- Los productos **ambiguos no entran a ningún grupo**: no se tocaron, así que meterlos diría que sí.
- **La lista de filtros del Panel pasó de un puñado a ~700, así que tiene buscador** (escribís
  "saphirus" y quedan los de Saphirus), dice cuántos de cuántos se están viendo, creció a 8 filas
  con barra, y el doble clic carga. Sin eso la pantalla era inusable.
- Verificado de punta a punta contra los `.DBF` REALES del cliente: **4588 productos y 698 filtros
  (682 por producto + 16 por rubro)**, SAPHIRUS TEXTIL con sus 53 todos a $4601, los 8 nombres
  repetidos separados con su precio, y reimportar no crea ni duplica nada.
- **Queda sin confirmar cuántos productos tiene la base del local.** Los 4588 salen de los `.DBF`
  y coinciden con los 4587 de la sección del catálogo, pero nunca se miró el número real en el
  Panel. Es lo primero que hay que verificar antes de aplicar: si fueran 2500, el emparejado por
  nombre daría ambiguos en masa (12 productos "ARCOR JUGOS") y habría que rehacer esto.

### Decisiones que ya se tomaron (no re-litigar)

- **El ticket queda con el formato que tiene.** El encabezado dice `OTTER` y el renglón dice
  `Cajero: El Galpón Del Nono` (antes decía el usuario de Windows). Matías pidió explícitamente
  que no se cambie nada más de ese ticket.
- **La caja se maneja entera con teclado** (flechas para navegar, Enter para confirmar, Suprimir
  para sacar una línea, Enter sobre una línea para editar la cantidad sin re-escanear). El mouse
  sigue funcionando, pero el diseño manda que se pueda vender sin tocarlo.
- **Cada línea del carrito lleva un `_id` propio** (`apps/caja_carrito.py`). NO se identifica por
  código: el código no es único en el carrito (todos los "artículo sin código" comparten uno
  reservado), y referenciar por código hacía que sacar un artículo suelto borrara todos los
  demás — un ticket de $2600 pasaba a $900.
- **Facturar ARCA va bajo un candado** (`pos_core/arca._candado_facturacion`). El número de
  comprobante sale de preguntarle a ARCA cuál fue el último y sumarle uno: dos facturas en
  paralelo pedían el mismo número y ARCA rechazaba la segunda.
- **Tk se toca solo desde el hilo de Tk.** El instalador y el cartel de conexión del Dueño Remoto
  hacían trabajo pesado en un hilo y escribían en pantalla desde ahí. Si aparece un hilo nuevo,
  que encole y que pinte el hilo principal.
- **Facturas PDF sin código de barras:** se emparejan por nombre (`pos_core/matching.py`) pero
  **nunca se aplican solas** — siempre las confirma una persona. Emparejar mal le suma el stock a
  otro producto y no se nota hasta que la góndola no cierra.
- **La pantalla de precios manda sobre el Excel.** El dueño escanea, ve lo cargado hoy y
  cambia lo que quiera (`pos_core/precios.py`). De los cuatro números encadenados —Costo
  S/IVA → Precio Costo → % Ganancia → Precio Venta Final— **solo el final es obligatorio**;
  lo que se recalcula depende de **qué campo tocó**, que es lo único que no obliga a
  adivinar su intención. `"1.500"` se lee como mil quinientos (convención argentina) y el
  campo se reescribe normalizado para que se note al instante si se entendió mal.
- **El carrito reusa sus celdas en vez de redibujarlas.** Antes destruía y recreaba las 150
  celdas de un ticket de 30 líneas por cada tecla (61 ms por escaneo, 103 ms por flecha).
  Si se toca `_refrescar_grilla_carrito`, mantener el criterio: la plata sale siempre de
  `self.carrito`, el dibujo es solo dibujo.
  - **Gotcha real que costó una venta a ciegas:** las celdas del carrito (`celda_texto` en
    `apps/theme.py`) son `tk.Entry` de **solo lectura**, no `Label` (para poder seleccionar/copiar
    texto). Un `Entry` no tiene la opción `text`: hacer `celda.config(text=...)` no actualiza nada
    (la celda queda vacía para siempre) y silenciosamente no vuelve a fallar, así que no saltaba en
    los tests anteriores porque nunca se probó releer el contenido real de la celda tras un
    refresco. Para escribirle texto a una celda hay que abrirla, escribir, volver a cerrarla —ver
    `_escribir_celda()` en `apps/caja_carrito.py`— y para cambiarle el color de fondo hay que tocar
    `readonlybackground`, no solo `bg` (es lo que Tk realmente pinta cuando el `Entry` está en modo
    `readonly`). El total cobrado nunca estuvo mal —sale de `self.carrito`, no de la pantalla— pero
    el cajero vendía sin ver el ticket, lo cual no es aceptable igual.
  - **Al testear el carrito, no uses `celda.cget("text")`** (siempre da `""` en un `Entry`) — leé
    `celda.get()`.
- **La Caja va con letra grande, para que se lea de lejos y la lea gente que ve poco** (20/11/2026,
  pedido de Matías; antes, el código y el precio unitario pasaron de gris a azul). Los tamaños viven
  todos al principio de `apps/caja_carrito.py` (`LETRA_*`) y valen para las dos Cajas, en estilos
  propios `Caja.*` que el Panel no usa. Al agrandarla aparecieron tres cosas que ya estaban mal y la
  letra grande empeoraba, arregladas juntas:
  - **La barra del total y de cobrar se arma ANTES que el resto** (`_armar_pie`): con `pack`, lo que
    se arma primero tiene su lugar asegurado. Antes se armaba al final y, con la ventana del tamaño
    que toma en el local, **el TOTAL A PAGAR salía cortado por la mitad**. Ahora lo que se achica es
    el carrito, que tiene barra. Los botones van en dos filas a la derecha: en una no entran.
  - **Cada columna del carrito tiene su ancho** (`_ANCHOS_CARRITO`): sin eso cada celda pedía las 20
    letras que trae Tk de fábrica y las de números se comían el nombre ("FIDEOS MATARAZZO TIRAI").
  - **La fila de arriba de la Caja del pendrive va en dos renglones**, como la del local: en uno,
    "Cargar productos (Excel)" no entraba.
  - **Abre maximizada** (`_maximizar`, al final del `__init__`, después de `ajustar_ventana`): sin
    maximizar, la parte de abajo quedaba detrás de la barra de tareas.
  - Lo cuida `tests/test_caja_legible.py`, que mira lo que se ve en 1366x768 y falla si la letra
    baja del tamaño elegido. Si se agranda más, que siga en verde: es lo que garantiza que el total y
    los botones de cobrar entran.
  - **El precio por unidad va en 15 y negrita, y el subtotal en 18** (23/11/2026, pedido de Matías:
    que el precio se lea sin confundirse con el subtotal, que es lo que se cobra). El subtotal tiene
    que seguir siendo el más grande de la fila y de otro color: la prueba lo controla. Para que no se
    pierda una línea a la vista, el relleno de cada fila bajó de 5 a 4 píxeles.
- **En Precios, Enter pasa al campo siguiente** (26/11/2026, pedido de Leo para el Dueño Remoto):
  Nombre → Rubro → Subrubro → los cuatro números → GUARDAR CAMBIOS, y Enter en el botón guarda
  (`_encadenar_enter_precios` en `apps/master_dueno/main.py`). Vale también el Enter del teclado
  numérico (`KP_Enter`, que Tk trata como otra tecla). Al pasar se recalcula y el campo siguiente
  queda seleccionado (tipear reemplaza). Al abrir un producto el foco sigue yendo al Precio Final: con
  eso, Enter y Enter se guarda. El botón con foco se oscurece y lleva anillo blanco (antes el anillo
  era del color del botón: invisible). Es dibujo puro: **no depende de la versión del local**, alcanza
  con actualizar la laptop. Lo cuida `tests/test_precios_con_enter.py`.
- **Al agregar una línea, el carrito baja solo a mostrarla; la selección NO se mueve.** El
  desplazamiento automático ya existía, pero solo seguía a la línea *seleccionada*, y escanear no
  mueve la selección: con el ticket lleno el cajero escaneaba el producto 30, el total subía y la
  pantalla seguía mostrando del 1 al 12 — vendía a ciegas, sin manera de saber si el lector leyó.
  Ahora `_refrescar_grilla_carrito(mostrar_linea_id=...)` recibe qué línea hay que dejar a la vista
  y esa manda sobre la seleccionada (una sola pasada, para no mover la pantalla dos veces).
  **La selección se deja como estaba a propósito: es la línea que borra `Supr`**, y que escanear la
  moviera haría que el cajero borre una línea distinta de la que está mirando. Vale igual cuando se
  re-escanea un producto cuya línea quedó arriba fuera de vista (hay que ver la cantidad subir) y
  para el artículo sin código. Lo cuida `tests/test_carrito_visible.py`, que le pregunta al canvas
  dónde está mirando en vez de mirar una bandera interna.
- **El código de un producto se copia solo, sin la fila entera.** Un `ttk.Treeview` no deja pintar
  texto con el mouse, así que en el Panel (y por lo tanto en el Dueño Remoto) lo único que había era
  "copiar la fila": pegar el código en otro lado obligaba a borrarle a mano el nombre y el precio.
  `habilitar_copiar_treeview` en `apps/theme.py` ahora da tres cosas sobre cualquier grilla —
  **Ctrl+C** y "Copiar código" (el código solo, uno por línea si hay varias filas elegidas),
  "Copiar solo «<columna>»" (la celda exacta donde se hizo clic derecho) y la de antes, "Copiar
  fila(s)". Cae solo en todas las grillas porque cada ventana ya llama a
  `habilitar_copiar_pegar_global(self)` después de armar las pestañas — si alguna pantalla nueva se
  arma DESPUÉS de esa llamada, no lo va a tener.
  - **La columna del código se busca por el id (`codigo`) y, si no, por el título que se ve.** El
    título es texto nuestro, no de Windows, así que esto no es el error de buscar `Index` en la
    salida de `powercfg`: no depende del idioma del sistema.
  - **En Auditoría el código no es la primera columna** (la primera es la fecha). Copiar "la primera
    columna" habría estado mal justo ahí; el test lo cubre.
  - Una grilla sin código (métodos de pago, ARCA) **no se queda muda**: `Ctrl+C` copia la fila.
  - Ofertas no tiene código para copiar porque **no muestra ninguno** (solo el nombre del producto).
  - Copiar al portapapeles no tiene señal en pantalla, así que aparece un cartelito junto al puntero
    con lo que se copió (`avisar_copiado`). Sin eso no hay manera de saber si agarró el código, la
    fila o nada.
  - Lo cuida `tests/test_copiar_codigo.py`, que **lee el portapapeles** en vez de mirar banderas.
    Ojo al escribir pruebas de teclado: bajo xvfb no hay gestor de ventanas y en el Panel el foco se
    lo queda el canvas del gráfico del Dashboard, así que la tecla no llega a la grilla — la tecla
    se prueba sobre una grilla suelta (con `root.focus_force()`, y verificando que el foco llegó
    antes de dar el resultado por bueno) y en el Panel se invoca la opción del menú.
- **Lo que hay que correr en la PC del local lo hace el Actualizador, no Matías.** Cada visita
  terminaba tipeando los mismos comandos en una consola con el negocio esperando, y el que se
  olvidaba era el que costaba el viaje siguiente. Al terminar de actualizar **la PC del local**
  (nunca la laptop de Leo) corre una **revisión final** que deja la instalación lista y muestra una
  tabla SI/NO, y la guarda en `Escritorio\otter_revision_final.txt` para poder mandarla sin tipearla:
  servicio en `Automatic` (se corrige si está en Manual), servicio corriendo (se arranca si está
  parado), **el puerto** contestando —que no es lo mismo que "el servicio dice Running"—, la carpeta
  excluida del antivirus, el respaldo diario al día, y la evidencia del blindaje copiada al
  Escritorio antes de que el próximo blindaje la pise.
  - **La revisión corre DESPUÉS de que la actualización terminó bien y va entera adentro de un
    `try`**: que algo de ahí falle no puede convertir en fracaso una actualización correcta
    (regla 6). Cada fila también va aislada: una que falle no se lleva a las demás.
  - **La exclusión del antivirus vive acá y no en el blindaje a propósito**: el momento en que hace
    falta es justo este, cuando se acaban de reemplazar TODOS los `.exe` sin firmar. Si algún día el
    blindaje toma ese paso, sacarlo de acá — no dejar los dos.
  - **El servicio ahora se arranca aunque no estuviera corriendo antes.** El paso 5 solo lo relanza
    si estaba corriendo; en la PC del local el servicio tiene que correr siempre, y quedar `Stopped`
    después de actualizar es exactamente lo que dejó a Leo sin panel.
  - **`pos_core/servicio_windows.py` es el único lugar donde se le pregunta a Windows por el
    servicio** (estado, tipo de arranque, ponerlo en automático, arrancarlo, y si el puerto
    escucha). Lo usan el USB de Mantenimiento y el Actualizador: tenerlo copiado en cada uno
    garantizaba que en tres meses una mitad estuviera arreglada y la otra no. Ninguna función de
    ese módulo lanza excepciones.
  - `arrancar()` **espera y confirma** que el servicio quedó corriendo: mandar `sc start` y darlo
    por hecho es una verificación que no verifica (sc vuelve enseguida y el servicio puede morir un
    segundo después).
  - `pos_core.servicio_windows` se importa adentro de una función, así que va declarado como
    `--hidden-import` del `OtterActualizador` en `build_all.bat` — si no lo agarra el análisis
    automático, el `.exe` compila igual y falla recién en el local.
- **Anotar el cooldown de una alerta NO puede configurar un umbral.** Le pasó a Leo en producción
  (16/9/2026): puso el umbral global en **20/20**, salieron las alertas, y después puso **0/0** para
  apagarlas y le siguieron llegando. No era culpa suya. `revisar_umbrales_y_alertar` anotaba el "no
  repetir por 4 horas" EN la fila de `Configuracion_Alertas`, y para un producto que usaba el umbral
  global eso obligaba a **crearle una fila propia con el valor del global congelado adentro**: desde
  ese momento el global dejaba de aplicarle y 0/0 cambiaba un número que ya nadie miraba. Con el
  catálogo real es peor: **entró entero con stock 0**, así que con mínimo 20 califican los 2529
  productos y quedaban 2529 umbrales propios que nadie puso.
  - El cooldown vive ahora en **`Alertas_Enviadas`**, su propia tabla. Anotar cuándo se mandó una
    alerta no configura nada.
  - La migración **muda** el dato viejo (para no disparar una tanda de alertas repetidas al
    actualizar) pero **no borra** los umbrales propios que ya existían: este código no puede
    distinguir los que se crearon solos de los que el dueño puso a mano, y borrar configuración del
    cliente en silencio no se hace.
  - **Hay dos botones, y hacen cosas opuestas — no confundirlos:**
    - **"Quitar el umbral global"** (`alerts.quitar_umbral_global`), al lado de los campos del
      global: borra el global y **NO toca ningún umbral por producto**. Después, los productos sin
      umbral propio dejan de avisar (el COALESCE cae a 0, y 0 es "no controlar") y los que tienen
      el suyo siguen avisando igual — el suyo nunca dependió del global. Borra las filas globales
      en plural a propósito: el UNIQUE no impide que haya varias, porque en SQLite cada NULL es
      distinto de cualquier otro NULL. **Es el que pidió Matías.**
    - **"Quitar TODOS los umbrales propios"** (`quitar_todos_los_umbrales_propios`), en la lista de
      abajo: el caso opuesto, borra los personalizados y deja a todos siguiendo el global. Con
      confirmación y diciendo cuántos son — de a uno no es viable con miles.
  - **Se probó una ventana que agrupaba los umbrales propios por valor, para borrar solo los que
    se habían creado solos, y Matías la descartó** (commit revertido). No re-proponerla.
  - **`0` significa "no avisar"** (el chequeo es `if row["stock_minimo"] and ...`, y 0 es falso), y
    ahora la pantalla lo dice: *"Poné 0 para no recibir ese aviso. Con 0 y 0 no llega ninguna
    alerta."* Antes había que saberlo.
  - **Apagar el bot entero** (destildar "Habilitado" en la sección de Telegram) es el corte de
    emergencia: no depende de ningún umbral, se relee en la vuelta siguiente sin reiniciar el
    servicio, y no borra el token ni el chat_id porque los campos se reescriben con lo que ya
    tenían.
  - **Los campos del umbral global abrían VACÍOS**, así que el dueño no podía ver qué estaba
    puesto, y apretar "Guardar umbrales globales" sin escribir nada lo dejaba en 0/0 —apagando
    todas las alertas— sin decir una palabra. Un campo vacío no puede significar "no sé" y "cero"
    a la vez. Ahora se llenan con `alerts.obtener_umbral_global()` al abrir y después de guardar,
    y el cartel de confirmación dice en castellano qué va a pasar ("No va a llegar ninguna alerta
    de stock", "Solo va a avisar por stock bajo…").
  - **El Bot Token va TAPADO en la pantalla de Alertas** (`show="•"` + una casilla "Mostrar").
    No es paranoia: el token del cliente **ya se filtró una vez por una captura de esa misma
    pestaña** (regla 4), y el dueño abre el Panel con gente al lado del mostrador. `show` solo
    cambia cómo se dibuja: el valor sigue entero adentro del campo, así que guardar no lo pierde —
    el test lo comprueba, porque enmascarar rompiendo el valor sería peor que no enmascarar.
  - **Botón "Probar (manda un mensaje)"** (`telegram_bot.probar_envio`). Antes, la única forma de
    saber si el bot estaba bien configurado era esperar a que un producto cruzara un umbral, y si
    no llegaba nada no se podía distinguir "el token está mal" de "no hay internet" o de "todavía
    ningún producto califica". Ahora lo dice en castellano: destildado, falta el token, falta el
    chat, Telegram rechazó el token (401), el chat no existe (hay que mandarle `/start` al bot
    primero), o sin internet. **Nada de lo que devuelve puede incluir el token**: va en la URL de
    Telegram, y ese texto termina en un cartel que se fotografía. El test lo verifica caso por caso.
  - Guardar la config de Telegram **dice si el bot quedó encendido o apagado**, en vez de un
    "Guardado" a secas que dejaba creer que iba a mandar aunque estuviera destildado o sin token.
  - "Quitar umbral propio" ya no falla en silencio (con el campo vacío o un código sin umbral
    propio no pasaba nada y no decía nada), y el título de la lista **muestra cuántos productos NO
    siguen el global** — ese número es la explicación de por qué el global no aplica.
  - Lo cuida `tests/test_umbral_global.py`, que corre el bot de verdad con el envío simulado y mira
    lo único que le importa al negocio: si siguen llegando alertas. **Lo prueba por los tres
    caminos**: la función directo, la pantalla del Panel (escribiendo en los campos y apretando el
    botón), y la **API remota levantada de verdad** — que es como lo hace Leo desde su laptop, y
    donde un argumento posicional que no viaje bien daría el mismo síntoma por otra causa.
- **Actualizar SOLO la laptop de Leo nunca alcanza para algo que use la API remota.** La lista de
  funciones permitidas (`_construir_allowlist` en `services/remote_api.py`) vive adentro del
  `StockService`, **en la PC del local**: el Dueño Remoto solo pide "ejecutá tal función" y el
  local decide si existe. Con el local en una versión vieja, cualquier botón nuevo del Panel
  contesta **"función no permitida: <nombre>"** aunque la laptop esté recién actualizada. Pasó el
  16/9/2026 con los botones de alertas.
  - **El orden correcto es: primero la PC del local, después la laptop.** Al revés, el Panel nuevo
    queda pidiendo cosas que el local no conoce.
  - **Cómo se reconoce sin apretar nada:** los campos del umbral global abren **vacíos**. La
    pantalla le pide el valor actual al local al abrirse (`obtener_umbral_global`), y si el local
    es viejo esa llamada falla y el campo queda en blanco. Es el mismo síntoma que el bug de los
    campos vacíos, por una causa distinta — mirar la versión del local antes de perseguir otra cosa.
  - Lo que NO depende del local sigue andando en la laptop igual: el `Ctrl+C` para copiar códigos
    y el token tapado son puro dibujo, no llaman a ninguna función remota.
- **Ninguna ventana se pide más grande que el área útil del escritorio** (`ajustar_ventana`
  en `apps/theme.py`, que le pregunta a Windows por el work area). En la PC del cliente
  (1366x768) el Panel del Dueño quedaba tapado por la barra de tareas. Las pestañas van
  adentro de `MarcoDesplazable`: en pantalla chica aparece barra, en grande se expanden
  igual que antes.
- **`StockService` (y desde octubre 2026 `ApiCelular`, por el mismo motivo) son los únicos
  ejecutables sin `--noconsole`, y es a propósito.** Con `--noconsole`
  se queda sin stdout, `install` falla al imprimir su primer mensaje y la instalación se aborta
  sin mostrar ningún error: el servicio simplemente nunca aparece. Está explicado en el .bat.
- **`USB_Dueno` sigue siendo necesario aunque ya funcione Tailscale + `DuenoRemoto`.** Son
  soluciones a problemas distintos: `DuenoRemoto` necesita que la PC del local esté viva y
  prendida (es una ventana remota a la base real); `USB_Dueno` es para cuando esa PC **se rompió**
  — trae su propia base y arranca en cualquier PC sin depender de que el local funcione. Sacarlo
  dejaría a Leo sin panel el día que la PC del local falle, que es exactamente el escenario para el
  que existe (misma lógica que `USB_Caja`).

- **La edición masiva pregunta: ¿costo o ganancia?** (28/11/2026, pedido de Matías). Desde que la
  lista del sistema viejo trae costo y % de ganancia, subir solo la venta dejaba esos dos números
  mintiendo. Al apretar "Aplicar %" / "Aplicar $" sale una ventanita (flechas + Enter, Esc cancela,
  arriba "Precio de costo"): **costo** sube el costo (y el sin IVA en la misma proporción) y la venta
  igual que el costo; **ganancia** deja el costo y recalcula el %. Sin costo cargado se ajusta la venta
  y el cartel lo dice. **Con "costo", el % de ganancia guardado NO se toca** (1/12/2026, lo reportó
  Leo: elegía costo y su 21 % pasaba a 21,91 %): la venta sale de costo nuevo x ese %, como en la hoja
  de Precios, y después el redondeo a la centena de siempre (la venta queda unos pesos arriba de la
  cuenta exacta, el % que ve Leo queda igual). Solo si el % guardado NO explica el precio (ninguno de
  los redondeos que usa el sistema lo lleva de costo x % a la venta: `bulk_edit._explica_la_venta`)
  se sube la venta en la proporción del costo y el % se corrige al real, y el cartel lo dice. Ver la
  revisión del 1/12/2026 más abajo (la primera versión de este arreglo, con 2 puntos de tolerancia,
  podía BAJAR la venta al subir el costo).
  La app del celular hasta la 2.2.0 no manda `sobre`: se ajusta la venta y desde el 1/12/2026 el % pasa
  a ser el real (antes quedaba mintiendo); la 2.3.0 elige costo o ganancia, como la laptop. **`sobre`, `costos_esperados` y la vista previa son nuevos: con el
  StockService viejo en el local, el Dueño Remoto da error al aplicar** — primero el local.
  En Precios, la lista de coincidencias muestra también el precio de costo ("—" si no hay).
- **Imprimir el ticket lo elige el cajero** (29/11/2026, pedido de Matías). El cartel de "Venta
  cobrada" pregunta "¿Imprimir el ticket?" (`CarritoTecladoMixin._preguntar_imprimir`, en las dos
  Cajas): flechas + Enter, S / N, Esc es no. **Arranca en NO a propósito**: el lector de códigos manda
  un Enter al final de cada lectura, y escanear el producto siguiente con el cartel abierto no puede
  gastar papel. Si el cliente lo pide después, "Historial de hoy" (F3) lo reimprime. Con NO no se
  guarda el `.txt` en `tickets\`. Es un solo cartel (el de siempre) para no sumar una tecla por venta.
  Lo cuida `tests/test_imprimir_a_eleccion.py`.
- **El cartel de "Venta cobrada" nunca es más alto que la pantalla, y las fallas de stock se cuentan,
  no se listan** (1/12/2026): era el "pasados los 10 productos se traba" de Leo (ver la sección de esa
  fecha). Si se le suma algo al cartel, que siga armándose de abajo hacia arriba: botones antes que el
  mensaje.
- **Varias ventas a la vez son pestañas en la misma Caja, no dos Cajas** (1/12/2026, ver la sección de
  esa fecha). Después de cobrar no se salta solo a otra venta; descartar una pestaña, o cerrar la Caja
  con ventas sin cobrar, pregunta y deja la auditoría.
- **Decisiones de la auditoría del 13/11/2026** (cada una con su prueba; el porqué largo está en
  el código):
  - **Un cobro en curso ignora el siguiente, y el carrito se vacía en un `finally`**
    (`CarritoTecladoMixin._cobro_unico` / `_carrito_cobrado`). La marca se baja SIEMPRE: si quedara
    puesta, la caja no cobraría más.
  - **Una venta se factura una sola vez**: el freno vive en `sales.facturar_venta_arca`, que es por
    donde pasan la Caja, el Panel y el Dueño Remoto.
  - **El Panel manda, con cada código, el precio que el dueño está viendo** (`esperados`, el mismo
    freno de la app del celular). Un producto cuyo precio guardado ya no es ese no se toca. Por eso
    repetir un aumento después de un corte no suma dos veces. Si el aumento "no contesta", la
    grilla NO se refresca a propósito: mientras muestre los precios de antes, repetir es seguro.
  - **La espera del Dueño Remoto son dos**: 8 s para que el local atienda, 2 minutos para la
    respuesta. Con 20 s para todo, una operación larga daba "no se pudo conectar" con el local
    trabajando.
  - **En la reimportación, lo que está en disputa no se aplica**: un código que traen dos filas con
    precios distintos, o un nombre que piden dos productos viejos distintos. Van TODAS las filas al
    informe, con sus precios.
  - **Cada exportación de un USB es COMPLETA** (`"completo": true` en el JSON), no "lo nuevo desde
    la anterior": el USB no sabe si el archivo anterior se concilió. El Maestro saltea por UUID lo
    que ya tiene.
  - **La carga del catálogo en un pendrive (`ENTRADA_EXCEL`) no se reproduce en el Maestro**, salvo
    para un producto que nació en ese USB (mismo `uuid_unico`), que entra con stock 0 y lo llevan
    sus movimientos.
  - **Base OCUPADA no es base DAÑADA.** Solo "not a database" / "malformed" ofrecen restaurar la
    copia. "locked" / "unable to open" se reintentan y, si siguen, se avisa sin ofrecer nada. Vale
    en `arranque` y en el USB de Mantenimiento.
  - **`set_base_override_to_parent_dir()` se calcula desde la carpeta del `.exe`**, no desde la
    base que esté puesta: llamarla dos veces da lo mismo que una. (Antes subía un nivel por
    llamada, y tras restaurar la copia la Caja abría una base vacía en `C:\database`.)
  - **Reemplazar un programa tiene UN solo camino** (`actualizador.reemplazar_programa`, sobre
    `servicio_windows.reemplazar_carpeta`): si la copia falla, la versión anterior vuelve entera, y
    antes de borrar una `<app>.anterior` vieja se le rescatan los datos del cliente.
  - **El Instalador escribe la config del Dueño Remoto ADENTRO de `DuenoRemoto\`**, que es donde el
    programa la lee, y su copia filtra los datos de prueba igual que el Actualizador.
  - **La plata de una factura PDF se lee con `precios.leer_numero`**, como toda la plata tipeada.
  - **Una oferta que dejaría el producto en $0 no se aplica**: se rechaza al crearla, y si el
    precio bajó después, la Caja cobra el de lista.
  - **La salida de stock de una línea de venta se aplica UNA vez, la aplique quien la aplique**
    (14/11). Venta + producto identifican el descuento (un ticket lleva una sola línea por
    producto). El servicio (`descontar_por_venta(solo_si_falta=True)`) y la conciliación
    (`_salida_ya_descontada`) hacen esa pregunta ADENTRO de la transacción que descuenta, que es lo
    único que los pone en fila. Y la conciliación aplica **primero los movimientos y después las
    ventas**: así el servicio nunca ve una venta conciliada sin su salida.
  - **El log del servicio (`stock_daemon.log`) tapa secretos y recibe los errores de la API
    remota** (solo WARNING para arriba: el renglón por pedido lo llenaría). El tapado vive en
    `pos_core/registro.py` y lo comparte con la API del celular. Ese log se copia al Escritorio con
    la evidencia del blindaje y se manda.
  - **Un `config.ini` mal formado dice EN QUÉ línea, nunca QUÉ dice la línea**
    (`config.ConfigMalFormadoError`, sigue siendo un error de configparser). El de configparser
    trae pegado el texto de la línea rota.
  - **Una alerta de Telegram se RESERVA antes de mandarla** (`Alertas_Enviadas`, en la misma
    transacción que pregunta por el cooldown) y se devuelve si el envío no sale. Tres rechazos
    seguidos cortan la vuelta. Con el bot apagado no se escribe nada.
  - **El cartel de conexión del Dueño Remoto no muestra la dirección** y distingue "no se cambió
    nada" (el pedido no salió) de "puede que lo haya hecho igual" (se cortó con el local
    trabajando). `RemoteError` siempre sale con `from None`.
  - **Nunca quedan menos de 14 copias diarias**, tengan la antigüedad que tengan
    (`respaldo.MINIMO_A_CONSERVAR`): una copia se borra solo si tiene más de 14 días Y hay 14 más
    nuevas. Con el servicio andando todos los días es lo mismo de siempre.
  - **Todo arranque pasa por `arranque.construir_avisando`**: también el del Dueño Remoto, y
    también el error al ARMAR la ventana. Un `.exe` sin consola no puede fallar sin cartel.

### API del celular (octubre 2026)

Leo pidió en el celular lo mismo que tiene en el Dueño Remoto. Quedó la app Android **"Panel Dueño"**
(`apps/movil_dueno/`, Flutter) contra **`ApiCelular`**: un servicio de Windows **aparte** en la PC
del local, puerto **8766**, escrito sobre el `pos_core` de main. La eligió Matías (opción "c": proceso
aparte, otro puerto, PIN en la PC) sabiendo que suma un segundo programa 24/7 que hay que vigilar.
Guía de instalación paso a paso en `apps/movil_dueno/README.md`.

**Lo que pasó antes, para que no se repita.** La primera versión (un `ApiDueno` FastAPI) se armó
sobre la rama vieja `claude/dual-pos-portable-emergency-dvt5ym`, que **no es el código instalado**.
El 5/10/2026 a las 21:40 se corrió en el local contra `C:\SistemaDual` (`--definir-pin` y un
arranque que murió porque el 8765 es del StockService). Medido después reproduciéndolo con una base
armada con main: el esquema y el `config.ini` quedaron intactos; quedó una fila `Usuarios('dueño')`
con sha256('1234'), que main no lee y la API nueva no acepta; y su migración **pudo apagar
(`activo = 0`) umbrales propios en exactamente 5/0** que tuvieran una fecha de alerta vieja. Main
nunca escribe `activo = 0`, así que se detecta comparando `backups\stock_2026-10-05.db` con el del
6/10 (fuera de la PC; el del 5/10 se borra solo a los 14 días). Lo apagado se arregla en el Panel:
código → "Quitar umbral propio" → cargar 5 y 0 → "Guardar umbral de este producto". **El
`ApiDueno.exe` viejo no se corre nunca más** contra nada, y si queda una carpeta `ApiDueno`, se borra.

**Decisiones (no re-litigar):**
- **Proceso aparte en el 8766** (servicio `SistemaDualApiCelular`, `C:\SistemaDual\ApiCelular\`), sin
  dependencia del StockService: si se cae, la caja y el Dueño Remoto ni se enteran (regla 6). Es
  **opcional** en Instalador, Actualizador, Mantenimiento y build: si falla, la caja se actualiza igual.
- **No corre `init_db`, `preparar_base` ni migraciones, no tiene monitor de Telegram y nunca crea la
  base**: abre `stock.db` con `mode=rw` (`db.usar_solo_base_existente`), así en la carpeta equivocada
  falla en vez de crear una base vacía (la trampa de la regla 2). Cierra la conexión en cada pedido.
- **PIN en la PC**, PBKDF2 con sal y una pimienta guardada fuera de la base
  (`C:\SistemaDual\api_celular\secreto.json`), 6 a 12 números, nunca como argumento. Todo hash que no
  tenga ese formato (el 1234 del ApiDueno) no autentica.
- **Identidad, no TCP**: `/api/salud` dice `"servicio": "otter-api-celular"`; watchdog, revisión
  final, `diagnostico` y la app chequean esa firma. Ya pasó que otro programa en el puerto engañó al
  diagnóstico (el 404 del remote_api se leyó como "la API contesta").
- **Precios: un solo camino de escritura**, con los 4 valores de la cadena como `esperado` (si una
  factura cambió el costo mientras la hoja estaba abierta, 409 y recarga). La vista previa del ajuste
  masivo usa la misma cuenta que aplicar (bug de redondeo incluido), y aplicar manda `esperados`:
  repetir tras un corte no suma dos veces. Factura repetida en 60 minutos: 409 `factura_ya_aplicada`.
- **Un solo interruptor**: `ApiCelular.exe deshabilitar`/`habilitar` (`[api_celular] habilitado`).
  Ningún corrector toca un servicio que alguien dejó Deshabilitado en Windows.
- **Watchdog propio** (tarea `OtterWatchdogCelular`), separado del del StockService, con tope de 4
  minutos. Desde el celular **no** van "Quitar TODOS los umbrales propios", Excel, ARCA ni el token de
  Telegram (solo prender/apagar el bot y probar). Las ofertas sí, desde el contrato 4 (30/12/2026).
- **Contrato 3 (21/10/2026): alta de productos y filtros**, pedido por Matías para Leo. El alta usa
  `products.crear_producto` (la del Panel) y **solo** desde `POST /api/productos` (lo vigila
  `test_api_celular_seguridad.py` con `ast`); si el código existe contesta 409 `producto_existe` con
  el producto, así repetir tras un corte nunca duplica y la app ve que es el que mandó. Precio y stock
  son números estrictos (un `"1.500"` en texto se leería 1,5) y el código `1` (el de la Caja para los
  artículos sin código) se rechaza en `pos_core`. Los filtros son los mismos `Filtros_Guardados` del
  Panel: crear no pisa (el Panel sí), cambiar y borrar exigen la `huella` (sha256 del JSON guardado)
  y si cambió dan 409 `filtro_cambio`; un código inexistente no se guarda, los dados de baja van en
  `faltantes`. Una app de contrato 3 anda contra una PC de contrato 2 salvo en lo nuevo
  (`ruta_inexistente`, y la app dice que hay que actualizar la PC).
- `config.guardar_config` pasó a ser **atómico para todas las apps** (temporal + `os.replace`, con
  candado; si todo falla, escribe como antes): dos escritores a la vez dejaban config.ini ilegible.

**Lecciones (valen para todo el repo):**
- **PowerShell: `Get-Content | Where-Object` con un solo resultado no es una lista.** Siempre `@(...)`.
  Por eso el freno de "3 reinicios en 24 hs" del watchdog del 8765 **nunca frenó**; se arregló en un
  commit aparte (llega a la PC con OtterBlindaje «Solo actualizar el watchdog»).
- **`Restart-Service` espera sin límite**: en algo que corre solo, `sc.exe stop` + espera acotada +
  `Stop-Process`, y `ExecutionTimeLimit` en la tarea. **STOP_PENDING no es parado**: el exe sigue
  bloqueado. Actualizar un servicio es `update`, nunca `remove` + `install` (error 1072).
- **configparser no saca los comentarios al final de la línea**: config.ini no se edita a mano. (La
  otra trampa era el BOM del Bloc de notas, que lo dejaba ilegible para todas las apps; desde el
  13/11/2026 se lee con `utf-8-sig` y da igual. Un archivo mal formado de verdad sigue sin pisarse.)
- `proxy_headers` de uvicorn confía en `X-Forwarded-For` desde 127.0.0.1: va en `False`. Un
  `logging.Filter` no tapa los tracebacks: el tapado va en el `Formatter`. FastAPI resuelve las
  dependencias **antes** del decorador del endpoint.
- Restaurar un respaldo devuelve también el PIN de ese día. El `Cancelar` del cartel del firewall de
  Windows crea una regla Block: nunca correr `ApiCelular.exe consola` en el local.
- **Un cmdlet de CIM con filtro que no encuentra nada sale con 1** (`Get-NetFirewallRule -Action
  Block` en una PC sin reglas Block): "no se encontraron objetos" deja `$?` en falso aunque no pasó
  nada. La revisión final del local dio NO en el firewall por eso. Se trae todo y se filtra con
  `Where-Object`, con `-ErrorAction Stop` para que un error de verdad siga saliendo con 1.
- **`float()` y `askfloat` sobre lo que tipea alguien leen "1.500" como 1,5.** La plata tipeada se lee
  con `precios.leer_numero` (el criterio de la hoja de precios). Estaba mal en el alta, el ajuste por
  monto fijo y las ofertas del Panel, y en el artículo sin código de la Caja.

**Sin verificar en Windows real** (lo cubren en parte los jobs de Windows del CI): uvicorn adentro de
un servicio de pywin32, que `update` conserve los reintentos, PowerShell 5.1 como SYSTEM, el firewall
del local, el acceso directo del PIN sin elevar. Ya no hay una laptop con Windows para ensayarlo antes
de la visita (desde el 3/12/2026 la de Matías es Linux): se prueba en el local, con la vuelta atrás
del pendrive a mano (guía de la app, sección 2).

### LA CAJA "SE TRABA" PASADOS LOS 10 PRODUCTOS, y VARIAS VENTAS A LA VEZ (1/12/2026)

**Lo que reportó Leo: "pasados los 10 productos, la caja se traba".** Medido con la Caja de verdad
en la pantalla del local (1366x768, Windows 10 al 100 %; en Linux con Selawik, ver "Cómo probar"):
**no era el carrito** (escanear tarda 5 a 8 ms con 30 líneas, y baja solo), era el cartel de
**"Venta registrada con avisos"**. Con el catálogo en stock 0 (el inventario sigue pendiente) a TODAS
las líneas les falla el descuento, y el cartel listaba una por producto ("- 7798...: Stock
insuficiente para '7798...': disponible 0, se pidió descontar 1"), que con un código de 13 cifras
ocupa dos renglones: **40 px por producto**. Con F5, a los 11 productos la barra de tareas tapa los
botones NO / SÍ y desde 12 quedan fuera de la pantalla; con F12 (ARCA deshabilitado suma su propio
texto), desde 8 y desde 10. El cartel es modal: la Caja no responde a ningún clic y parece colgada.
- **Es el cartel del 29/11** (`3dc15b2`, el que pregunta "¿Imprimir el ticket?": letra 12 y corte a
  620 px). Antes el aviso era el cartel de Windows, de letra chica, que recién se hubiera ido de la
  pantalla con unos 30 productos (estimado, no se puede medir acá). **Matías confirmó (1/12) que la
  Caja del local ya pregunta "¿Imprimir el ticket?": es esto.**
- **Mientras no se despliega: con el cartel abierto, Enter o Esc lo cierran** (es "no imprimir"),
  aunque no se vean los botones. El Enter del próximo escaneo también.
- **Arreglo:** el cartel dice **cuántos** productos no descontaron, en un renglón (el detalle ya lo
  anota el servicio en `stock_daemon.log`; `master_caja._finalizar_cobro`), y además **nunca puede
  quedar más alto que la pantalla** (`caja_carrito._preguntar_imprimir` /
  `_ubicar_cartel_en_pantalla`): la pregunta y los botones se arman antes que el mensaje y el cartel
  se recorta al área útil, así que un mensaje que no entra pierde su final, nunca los botones. Lo
  cuida `tests/test_cartel_cobro_entra.py`, que falla sin el arreglo.
- **Lo que agarró el CI de Windows:** ahí `winfo_rooty()` de un cartel **ya incluye la barra de
  título**. La prueba le sumaba 31 px fijos para simularla bajo xvfb y en Windows la contaba dos
  veces (dio rojo un caso que estaba bien). La barra se mide: `wm geometry` dice dónde quedó el marco
  y `winfo_rooty` dónde empieza lo de adentro; solo si no hay barra (xvfb) se simula.
- **Lo que agarró la laptop de Matías (1/12), y el CI no:** dos pruebas de otros días daban rojo sin
  que nada estuviera mal. `test_ajuste_costo_ganancia`: una tecla simulada va adonde está el foco y,
  con la consola de las pruebas adelante, la ventanita "¿costo o ganancia?" tardaba en recibirlo (el
  Abajo se perdió, el Enter llegó, y fallaron en cadena los pasos de después); ahora reenfoca y espera
  antes de cada tecla. `test_api_celular_proceso`: urllib manda el cuerpo aparte de los encabezados,
  el filtro de red contesta 403 sin leerlo y cierra, y en Windows el cuerpo que llega tarde provoca un
  reset que se lleva el 403 (`WinError 10053`); el rechazo andaba igual, y la prueba ahora manda todo
  en un envío. Las dos siguen dando rojo si se rompe la flecha o el filtro.

**Varias ventas a la vez** (pedido de Matías el mismo día: "más de una pestaña abierta del sistema de
caja, y que se puedan usar al mismo tiempo"). Se hizo como **pestañas adentro de la misma Caja**,
arriba del carrito (donde decía "Carrito"): **F6** o "+ Nueva venta" abre otra, **F7** o un clic
pasa de una a otra, y cada una tiene su carrito, su línea elegida y su medio de pago. El caso: un
cliente va a buscar algo que se olvidó y el de atrás quiere pagar una sola cosa.
- **No son dos Cajas abiertas:** el candado de instancia única sigue, porque dos ventanas iguales
  confunden (se escanea en una y se mira la otra) y porque el Actualizador lo usa para saber si la
  Caja está abierta. El cartel "Ya está abierto" ahora dice que para otro cliente está "+ Nueva
  venta" (F6). **Si Matías quería dos ventanas de verdad, es otro cambio** (sacar el candado y que
  `instancia_unica.esta_abierta` siga viendo cualquiera de las dos): se le preguntó.
- Lo escaneado va siempre a la pestaña activa (la pintada). Cobrar cobra solo esa y la deja **vacía y
  activa: no salta sola** a otra venta abierta, porque el escaneo del cliente siguiente caería en el
  ticket de otro. Una pestaña vacía que se deja se cierra sola. Tope: 6 ventas abiertas.
- **Descartar** una venta con productos (la × de su pestaña) pregunta, arrancando en NO (el Enter del
  lector no puede tirar una venta), y deja cada línea en `Lineas_Eliminadas`, como "Quitar línea": si
  no, cerrar la pestaña sería la forma de sacar productos sin registro. **La X de la ventana** con
  ventas sin cobrar ahora también pregunta (antes cerraba y el carrito se perdía sin aviso); si se
  cierra igual, sus líneas también quedan en la auditoría. Durante un cobro, la X no hace nada.
- La venta activa vive donde vivió siempre el carrito (`self.carrito`, `carrito_seleccionado` y el
  combo de pago), así que el cobro, el teclado y la grilla no cambiaron; las otras esperan en
  `self._ventas`. Los ids de línea ya no vuelven a 1 al cobrar (no se repiten entre ventas).
- La fila de pestañas mide lo mismo que el título "Carrito" que reemplazó: se ven las mismas líneas
  del carrito que antes. Lo cuida `tests/test_caja_pestanas.py` (hoy 44 pruebas, en verde en Linux y en el CI de
  Windows).

**Al desplegar:** cambian solo `apps/caja_carrito.py`, `apps/master_caja/main.py` y
`apps/usb_caja/main.py`: nada de `pos_core` ni de la base. Desde `3dc15b2` no cambiaron `sql/`,
`pos_core/db.py` ni `pos_core/sales.py`, y el local tiene la Caja del 29/11 (confirmado), así que
alcanzaría el atajo de "Actualizar SOLO la Caja" (ver "Bugs encontrados..."); se le dieron esos
pasos el 1/12 (con `$resp = "MaestroCaja.antes_pestanas"`). **Pero el mismo día Matías pidió el
arreglo de la edición masiva en la laptop de Leo, que necesita el build completo** (la cuenta corre en
el `StockService` del local), así que la Caja nueva va en ese build y el atajo ya no hace falta (ver
"Lo que falta hacer"). El código está en `main` desde el 1/12 (`d4f083f`). El pendrive `USB_Caja` lo
recibe con el próximo build completo que se grabe en él (su cartel de cobro no listaba las fallas,
pero comparte el resto).

### PRECIOS Y AJUSTE MASIVO: revisión a fondo del 1/12/2026 — leer antes de tocar precios

Leo reportó que con "Precio de costo" el % de ganancia igual le cambiaba (21 % -> 21,91 %). Matías
pidió revisar todo ese apartado buscando errores del mismo estilo: números guardados que no son los
que Leo ve o espera. Se revisó `bulk_edit`, la pantalla del Panel / Dueño Remoto, `precios`, la API y
la app del celular, y los caminos que cambian costo o precio. Todo arreglado en `main` con prueba que
falla sin el arreglo (`test_ajuste_costo_ganancia.py`, `test_ajuste_masivo.py`,
`test_ganancia_veraz.py`; hoy 42 pruebas, verdes en Linux y en el CI de Windows; commits `e8adc24`,
`af2c255` y `d2ddfc3`). **Nada de esto está desplegado** (va con el build de los depósitos: primero
el local).

**Ojo con la tabla del despliegue del 26 y 27/11:** Leo reportó el error de la edición masiva
"costo o ganancia", que es del 28/11 y necesita el StockService nuevo en el local. O sea que el local
y la laptop tienen **por lo menos el `main` del 28/11**, aunque Matías no reportó ese despliegue.
Preguntarle qué versión quedó antes de dar algo por desplegado.

| Qué pasaba | Dónde |
|---|---|
| **Una rebaja SUBÍA el precio**: con los precios sin redondear del sistema viejo, el techo a la centena la daba vuelta (−1 % a $ 4650 = $ 4700). Medido: 16 de cada 100 precios al −1 %, 3 de cada 100 al −5 %. Ahora una rebaja nunca termina más cara y un aumento nunca más barato | `bulk_edit._redondear_venta` |
| Con "costo", el % que ve Leo cambiaba (21 % -> 21,91 %); y la primera versión del arreglo, con 2 puntos de tolerancia, podía **bajar** la venta al subir el costo (12300 -> 12200). En los productos **caros** el % igual cambiaba (43,69 % -> 43,73 %): el % se guarda con dos decimales y con $ 100.000 de costo eso mueve la cuenta $ 5; `_explica_la_venta` tolera 0,01 punto de % | `bulk_edit._calcular_fila`, `_explica_la_venta` |
| −100 % o un $ fijo grande dejaba precios en **$ 0** desde el Panel y el Dueño Remoto (el celular ya lo frenaba). Ahora ese producto no se toca; −100 % y 0 se rechazan | `bulk_edit.validar_ajuste` |
| Un **0 %** "actualizaba" todo: subía cada precio a la centena (4601 -> 4700) | ídem |
| **Repetir un aumento al costo que "no contestó" lo sumaba dos veces** cuando la venta no cambiaba (ya estaba redondeada): el freno miraba solo la venta. Ahora el Panel manda también el costo que ve (`costos_esperados`) y el cartel dice que se repita SIN recargar el filtro | `bulk_edit`, Panel `_costos_en_pantalla` |
| Los productos baratos suben de más por el redondeo (+10 % a $ 50 = $ 100) y nadie se enteraba. Ahora el Panel muestra la **vista previa** (la misma cuenta que aplicar) y **avisa antes**: sube más del doble de lo pedido, rebajas que no cambian nada, queda por debajo del costo, no se toca | `bulk_edit.previsualizar_ajuste`, Panel `_confirmar_avisos_del_ajuste` |
| El % de ganancia **quedaba mintiendo** cuando algo cambiaba solo la venta o solo el costo: el ajuste del celular, una factura PDF (que además dejaba el costo sin IVA viejo), la carga de un Excel, la reimportación sin % y la conciliación del pendrive. Ahora pasa a ser el real; la venta no la toca nadie más que Leo | `precios.sincronizar_margen` |
| La hoja de Precios del Panel y del Dueño Remoto guardaba una venta en **$ 0** | `precios.actualizar_precios` |

**Decisiones de esta revisión (si Matías las quiere distintas, se cambian):**
- **El % de ganancia guardado es "el que eligió Leo"**: la venta sale de costo x % y el redondeo la deja
  unos pesos arriba. Solo los caminos donde nadie eligió un % (factura, Excel, pendrive, celular) lo
  ponen en el real. Con "costo", si el % no explica el precio, se corrige al real y se avisa.
- **Una factura NO cambia el precio de venta**: trae el costo, el % pasa a ser el real (menor si el
  proveedor subió) y Leo decide en Precios. Cambiar la venta solo al cargar una factura cambiaría lo
  que cobra la Caja sin que nadie lo mire.
- El 409 de la hoja del celular avisa primero el precio y el costo (antes el costo sin IVA): una
  factura mueve los tres y el cartel tiene que hablar del costo.
- La respuesta del ajuste al **celular no cambió de forma** (su contrato es fijo); el detalle nuevo
  (costo, %, avisos) va al Panel y al Dueño Remoto, y desde el contrato 4 también a la app, por otra
  ruta (`/api/ajustes`).

**Preguntas abiertas para Matías (no se tocaron, son del negocio):**
- **Rebajas:** hoy redondean para arriba sin pasar el precio de antes, así que una rebaja chica puede
  no cambiar nada (−5 % a $ 1000 queda $ 1000, y se avisa). ¿Para abajo (a $ 900)?
- **Productos baratos:** el redondeo a la centena convierte +10 % en +100 % en un producto de $ 50
  (pasa con la mitad de los precios de menos de $ 1000). Ahora se avisa antes; ¿redondear a la decena
  por debajo de cierto precio?
- **El precio de una factura, ¿con o sin IVA?** Se guarda como "Precio costo" (con IVA). Si los
  proveedores mandan Factura A (precio neto), el costo queda 21 % bajo y la ganancia se ve más alta.
- ~~El celular de Leo no elige costo / ganancia~~: lo elige desde la app 2.3.0 (30/12/2026).
- **¿Que con "costo" el % no cambie NUNCA?** Hoy hay un solo caso en que cambia, a propósito: cuando
  el % guardado no explica el precio (dice 20 % y la ganancia real es 50 %, datos desactualizados).
  Se corrige al real y el cartel lo dice, porque usar ese 20 % podía bajar el precio al subir el
  costo. Si Matías prefiere que no cambie nunca: en esos productos el precio quedaría quieto (si el %
  está por debajo del real) o saltaría de golpe (si está por encima), y la vista previa lo avisa.
  Se le preguntó el 1/12/2026, sin respuesta.

**Ofrecido y sin respuesta (1/12/2026):** un script que recupere el % de antes, desde la copia
diaria del local (`backups\`), para los productos que Leo ya ajustó con "costo" con la versión vieja
(quedaron 21 % -> 21,91 %). **No se arreglan en Precios**: escribir el 21 recalcula la venta a costo
x 21 % exacto, con centavos y MÁS BARATA que la que dejó el ajuste ($ 4600 -> $ 4565,66, y eso cobra
la Caja). La hoja no puede dejar "21 % y $ 4600" (tocar la venta vuelve a poner el % real). Lo que
deja el % de antes sin mover la venta es el script; si no, quedan con el % real, y desde la versión
nueva "costo" ya no lo mueve.

### DEPÓSITOS: la app del empleado de Leo (28/11/2026) — leer esto antes de tocar stock o precios

Matías pidió una app para el empleado que maneja los depósitos que el negocio tiene en la ciudad:
entra con su PIN, elige el depósito, crea/renombra/elimina depósitos, carga lo que llega con el
escáner, da de alta productos, y le salta un aviso **solo con la app abierta** cuando Leo cambia un
precio. Plan aprobado y hecho en 4 commits (`81c757c`, `8d44f37`, `538393e`, `70d840e`). **Nada de
esto está desplegado todavía** (ver "Lo que falta hacer"). Guía: `apps/movil_deposito/README.md`.

**Decisiones (las tomó Matías en el plan, no re-litigar):**
- **Opción A:** `Productos.stock` sigue siendo el stock del **local** (el de la Caja). Lo de cada
  depósito vive en `Stock_Deposito` y llega a la Caja con **"pasar al local"**, que en UNA
  transacción resta del depósito y suma al local con su `ENTRADA_MANUAL` firmada por el empleado.
  **No cambia cómo se graba una venta.** "Usar el stock ya cargado" = el stock que había queda como
  el del local; los depósitos arrancan vacíos y el empleado los carga.
- **App aparte** (`com.sistemadual.otter_deposito`, ícono de la nutria con una "D"), **PIN propio**,
  su celular en Tailscale. Sin huella ni bloqueo por inactividad (no ve ventas ni costos; si pierde
  el celular, Leo le quita el acceso).
- **Avisos de precio para el empleado, solo con la app en pantalla**: nada de notificaciones de
  Android ni servicio en segundo plano. Pregunta cada 20 s. Hasta 3 cambios, un aviso por cada uno;
  más, uno solo con cuántos subieron y bajaron. Lo que cambió con la app cerrada sale al volver
  ("Mientras no estabas…"). Avisa todos los cambios, no solo los de sus depósitos.
- **Sin modo sin conexión**: Matías confirmó (29/11/2026) que en los depósitos hay buena señal. Si
  algún día hace falta, la base ya lo aguanta: el número de operación hace seguro reenviar lo que
  se haya guardado.
- Por defecto (Matías no objetó): el empleado **no cambia precios** de lo que existe (solo pone el
  precio al dar de alta, obligatorio y mayor a 0); no ve costos ni márgenes; un depósito con
  mercadería **no se elimina**; las alertas de Telegram siguen mirando solo el local.

**Cómo está hecho, y por qué:**
- **Tablas nuevas, ninguna existente tocada:** `Depositos`, `Stock_Deposito`, `Movimientos_Deposito`,
  `Accesos_Deposito`, `Cambios_Precio` + el trigger `trg_cambios_precio`. Las crea `init_db()` (el
  servicio de stock al arrancar). `db.TABLAS_DEPOSITO`: la API del celular NO las exige para lo de
  Leo, así con una base sin ellas la app de Leo sigue andando.
- **El depósito guarda el producto por `uuid_unico`, no por código**: la reimportación le cambia el
  código a un producto (PUGLISI) y por código el depósito perdía ese stock.
- **Número de operación** en cada escritura (lo genera el celular): reintentar tras un corte no aplica
  dos veces. El escáner reintenta solo; en lo demás la app pregunta. Usado para otra cosa → 409.
- **Los avisos los anota un trigger de SQLite**, no cada pantalla: el precio se cambia desde la
  pantalla de precios, el ajuste masivo, la reimportación, el Excel, la conciliación del pendrive, el
  celular de Leo y el Dueño Remoto. Medio centavo de tolerancia (la "pelusa" de los REAL). Una venta
  no lo dispara nunca. **Si hay que cambiar el trigger, va con OTRO nombre** y la migración borra el
  viejo (`CREATE TRIGGER IF NOT EXISTS` no pisa). El servicio poda los de más de 30 días. El cursor
  de la app usa el `id` (AUTOINCREMENT): con la base restaurada viene `reiniciado`.
- **El PIN del empleado va en `Accesos_Deposito`, no en `Usuarios`**: ahí el rol tiene un CHECK que
  no admite otro valor sin rehacer la tabla en la base real. Su token lleva `"r": "deposito"`:
  `validar_token` (Leo) rechaza todo token con rol y `validar_token_deposito` todo token sin rol.
  Los tokens de Leo no cambiaron (su sesión abierta siguió sirviendo).
- **Todas las rutas del empleado van bajo `/api/deposito/`** y piden `autenticar_deposito`; las de
  Leo, `autenticar`. `tests/test_api_deposito.py` le pega a TODAS las rutas con el token del otro y
  lee qué sesión pide cada una: **una ruta nueva entra sola a esa prueba**. Si se agrega una ruta
  del empleado, que empiece con `/api/deposito/`.
- **Leo los ve sin tocarlos:** pestaña "Depósitos" del Panel y del Dueño Remoto (la API remota solo
  tiene las 3 lecturas; el Panel del pendrive no la tiene) y botón "Depósitos" en Stock de su app
  (`/api/depositos`, con su sesión). El contrato de su app no cambió (sigue en 3).
- **Lo común de las dos apps va en `apps/movil_comun`** (tema, formato, escáner, red, modelos de
  depósito). La app de Leo lo reexporta desde sus archivos de siempre: no cambió ningún import.
- **El contrato de la app del depósito son respuestas reales**: `tests/test_contrato_deposito.py`
  escribe `apps/movil_deposito/test/fixtures/contrato_deposito_v1.json` (`--escribir`) y compara la
  API con él; la app lo parsea en `contrato_test.dart`.
- Verbos nuevos de `ApiCelular.exe`: `definir-pin-deposito` y `quitar-acceso-deposito`, con accesos
  directos que pone el Actualizador ("Otter - PIN del depósito", "Otter - Quitar acceso del
  depósito") y un botón en el Actualizador. **Restaurar una copia devuelve el PIN del depósito de
  ese día**: si se le había quitado el acceso, volver a quitarlo.

**Lo que agarraron las pruebas de pantalla (Flutter), que en el celular habría salido mal:**
- Un `TextEditingController` liberado con `.whenComplete(dispose)` de un `showDialog` revienta: el
  diálogo sigue dibujándose mientras se cierra. El controlador vive en el `State` del diálogo.
- Lo que va arriba del Navigator (en el `builder` de `MaterialApp`) **no tiene Overlay**: un
  `IconButton` con `tooltip` muestra un recuadro de error en vez del widget. Sin tooltip ahí.
- `flutter analyze` sale con 1 también por un **info**: el CI del APK del depósito frenó por un
  `<nombre>` en un comentario de `apps/movil_comun`. Antes de subir, `analyze` en las TRES carpetas.

**Precios para el empleado (5/12/2026).** Matías pidió que el empleado "pueda ver los precios de los
productos". **Solo la app** (`apps/movil_deposito`): la API ya mandaba `precio_venta` en todo lo de
productos, así que no cambió ni la API, ni el contrato, ni ningún `.exe` (anda con el `ApiCelular` del
build `3a93e40`). Lo que se ve: botón **"Consultar precios"** en la pantalla de los depósitos
(`pantallas/precios.dart`: escanear o buscar, el precio grande y dónde hay; **solo mira, no carga
nada**, para que escanear "a ver cuánto sale" nunca sume a un depósito), el precio en cada renglón
del depósito y en su menú ("Precio y dónde hay"), y en cada lectura del escáner de carga. Un precio
en 0 dice "Sin precio" (no "$ 0"). Sigue sin ver costos ni ganancia. La versión del APK sigue en
1.0.0+1: ningún celular la tiene todavía, y está en `main` desde el 5/12, así que el primer Release
(`deposito-v1.0.0`, paso 5 de la guía) ya la lleva. Prueba en el paso 12 de `scripts/desplegar_depositos_PASOS.txt`.

### VENCIMIENTOS (12/12/2026) — leer antes de tocar la app del depósito o el Panel

Matías pidió: "llevar control de los productos con respecto a la fecha de caducidad", que a las 2
semanas (elegible, 2 semanas de entrada) **llegue una alerta a la app del depósito** y que **al dueño
únicamente le aparezca en un apartado de su sistema**, y que **todo sea opcional**. Hecho con prueba
que falla sin el arreglo (hoy 48 pruebas de Python en verde; 51 de la app del depósito).
**Nada de esto está desplegado** (ver "Lo que falta hacer").

**Decisiones (las tomó Claude sin preguntar; si Matías las quiere distintas, se cambian):**
- **El aviso del empleado es como el de precio: solo con la app en pantalla**, nada de notificaciones
  de Android (la decisión de los depósitos). Pregunta al entrar, al volver a la app y cada 5 minutos.
  Cada fecha se avisa **una vez** al entrar en la ventana y **otra** el día que vence (lo ya avisado
  se guarda en el celular, por PC, y se poda solo); lo que sigue sin resolver queda a la vista en el
  botón **Vencimientos** de la pantalla de los depósitos ("1 vencido · 2 por vencer"). Lo que anotó
  él mismo no se le avisa. Si Matías quiere notificación con la app cerrada, es otro cambio (servicio
  en segundo plano y permisos de Android).
- **"Al dueño únicamente en un apartado"** = la pestaña **Vencimientos** del Panel y del Dueño Remoto
  (no el Panel del pendrive). **Sin Telegram y sin cartel al abrir.** Desde el 30/12/2026 la app del
  celular de Leo también lo tiene, con el mismo criterio: un apartado, sin ningún aviso. Ahí Leo
  además anota, resuelve y **elige los días de aviso** (1 a 365; 14 de entrada). El empleado los ve pero no los cambia.
- **Opcional de punta a punta:** ninguna pantalla pide una fecha; cantidad y depósito también son
  opcionales. **Anotar no toca ningún stock.** Resolver no borra: queda quién y por qué ("Se vendió o
  pasó al local", "Se tiró o se devolvió", "Se anotó mal").
- Otra tanda del **mismo producto, misma fecha y mismo lugar** sin resolver se suma a la anterior (un
  solo aviso); otra fecha u otro lugar es otra fila. El producto va por `uuid_unico` (la
  reimportación le cambia el código y la fecha lo sigue).
- **Cómo se lee una fecha escrita a mano** (`leer_fecha` del Panel y `leerFecha` de la app, con la
  MISMA tabla de casos: `apps/movil_deposito/test/fixtures/fechas_vencimiento.json`): 20/12/2026,
  20/12/26, 20-12-2026, 2026-12-20, 20/12 (sin año: la próxima; si pasó hace más de un mes, la del año
  que viene) y **03/2027 = el último día de marzo** (muchos envases traen solo mes y año). "03/27" se
  sigue leyendo día/mes y da error: no se adivina. La PC rechaza más de un año atrás o más de 10
  adelante. Debajo del campo se ve cuánto falta, para que un tipeo salte antes de anotar.

**Cómo está hecho:**
- `pos_core/vencimientos.py`; tablas nuevas `Vencimientos`, `Operaciones_Vencimientos` (número de
  operación: reintentar no anota dos veces) y `Ajustes_Vencimientos` (`dias_aviso`). Cambió
  `sql/schema.sql`, **solo con tablas nuevas** (`CREATE TABLE IF NOT EXISTS`, las crea `init_db`).
  `db.TABLAS_VENCIMIENTOS` entra en `TABLAS_OPCIONALES`: lo de Leo en la API del celular no las exige.
- API del celular: `GET/POST /api/deposito/vencimientos` y `POST /api/deposito/vencimientos/{id}/resolver`,
  con la sesión del empleado (Leo no entra: lo ve en el Panel). Con una base sin las tablas, **solo
  esas** contestan 503 `base_desactualizada`. `VERSION_API` 2.3.0; el del depósito sumó ejemplos
  (`--escribir`). (Leo no entraba por la API hasta el contrato 4: `/api/vencimientos`, con su sesión.)
- API remota: `vencimientos.resumen/listar/dias_aviso/definir_dias_aviso/anotar/resolver` en la lista
  de permitidas (acá Leo sí escribe, a diferencia de los depósitos). **Primero el local**: con el
  StockService viejo, la pestaña del Dueño Remoto dice adentro que falta actualizar la PC.
- App del depósito 1.1.0+2 (`pantallas/vencimientos.dart`, `AvisosVencimiento` en `estado.dart`, la
  tarjeta en `widgets/aviso_precio.dart`). Dónde se anota: menú del producto, el mensaje de "Llegaron
  más" (botón **Anotar vencimiento**, se va solo), un botón por lectura en el escáner, el campo
  **Vence el (opcional)** del alta, y la pantalla Vencimientos (elegir producto y lugar). Con un
  precio y un vencimiento a la vez, primero el de precio.

**Lo que agarraron las pruebas de pantalla:** con una opción más, el menú de un producto del depósito
no entraba en el cartel de abajo (Flutter lo limita a 9/16 de la pantalla: en un celular pasaba
igual) y las últimas quedaban cortadas: va con `isScrollControlled` y desplazable. Y en Flutter 3.47
un `SnackBar` **con botón queda fijo** hasta que se toca (`persist`): se le pone `persist: false`.

### ACTUALIZAR LA PC DEL LOCAL DESDE CASA, POR SSH (12/12/2026)

Matías preguntó "¿hay algo que podamos pasar por SSH?" y confirmó que ya cambió la contraseña de
`otter_soporte`. Quedó hecho, **sin probar todavía contra la PC del local**: la laptop manda el
build por SSH y corre allá el Actualizador sin ventana. Guía para Matías:
`scripts/actualizar_por_ssh_PASOS.txt`. Lo cuidan `tests/test_actualizador_sin_ventana.py` y
`tests/test_actualizar_por_ssh.py`.

- **`OtterActualizador.exe --sin-ventana`** (`correr_sin_ventana` en `apps/actualizador/main.py`):
  hace lo mismo que el botón ACTUALIZAR, con los MISMOS métodos (la clase se partió en
  `TrabajoDeActualizacion`, sin Tk, y `VentanaDelActualizador`; la prueba compara que sean los mismos
  objetos), sin la casilla del celular. Escribe todo en un informe (`--informe`; el `.exe` es
  `--noconsole`, no tiene stdout ni stderr, por eso las opciones se leen a mano y no con argparse),
  con las IPs de Tailscale tapadas, y **siempre** termina con `=== FIN: <código> (...) ===`: 0 todo
  bien, 1 actualizada con algo en NO, 2 no se tocó nada (la Caja abierta, falta un programa), 3 se
  detuvo a la mitad o error inesperado. Nunca lanza.
- **`scripts/otter_remoto.ps1`, el ayudante de la PC** (verbos `preparar`, `tamano`, `huella`,
  `desempacar`, `lanzar`, `estado`, `detener`, `borrar-tarea`, `instalar-llave`). La laptop lo manda
  en cada corrida y lo llama con `powershell -NoProfile -ExecutionPolicy Bypass -File ...`, que anda
  igual si el `DefaultShell` del SSH es cmd o PowerShell (en el local no se sabe cuál es). Contesta
  líneas `CLAVE=valor`; la laptop no se fía del código de salida (por PowerShell puede llegar 1).
  ASCII puro (PowerShell 5.1 lee en ANSI un `.ps1` sin BOM), y nada mira palabras de Windows.
- **El Actualizador corre como TAREA PROGRAMADA de SYSTEM** (`OtterActualizarDesdeCasa`, tope de 1
  hora), no en la sesión de SSH: si se corta la conexión, Windows mata lo que corre en esa sesión, y
  cortado a mitad de una copia deja la Caja a medias a la mañana siguiente. La laptop va leyendo el
  informe; si se cortó, `--resultado` muestra cómo terminó.
- **`C:\OtterActualizacion` queda solo para Administradores y SYSTEM** (`icacls` por SID: el Windows
  está en español): una carpeta nueva en `C:\` hereda "Usuarios autentificados: Modificar", y ahí
  adentro va un `.exe` que corre como SYSTEM. Se borra todo lo que no sea el build de esa vez.
- **Con llave, nunca con contraseña**: `--instalar-llave` la crea en la laptop
  (`~/.ssh/otter_soporte`) y la pone en `administrators_authorized_keys` (solo Administradores y
  SYSTEM: si no, el SSH de Windows la ignora). Es la única vez que se tipea la contraseña, y esa
  pregunta muestra la IP: el script avisa que no se le saque foto. Todo lo demás sale con la IP
  tapada (`la-PC`). `sftp -b` no pregunta nada (fuerza BatchMode): antes de cada sftp va un ssh que
  abre la conexión compartida (ControlMaster).
- **Lo que viaja**: solo lo que el Actualizador instala en el local (Caja, Panel, servicio,
  ApiCelular y el Actualizador), comprimido, con `reput` si se corta y comparado por sha256 antes de
  descomprimir (si no coincide, se manda entero otra vez). `--solo-mandar` lo deja allá de día; a la
  noche no se manda dos veces. Con la Caja o el Panel abiertos no se lanza nada.
- **La vuelta atrás** (`--build ~/otter_builds/guardado`) instala lo guardado con el Actualizador
  del build de HOY: el de la vuelta atrás puede ser de antes del modo sin ventana. **`--solo-bajar`
  borra de la laptop los builds anteriores**, también el que anda en el local: antes de bajar el nuevo,
  ese se muda entero a `~/otter_builds/guardado` (paso 4 de la guía; así va con su propio Actualizador).
  Un Actualizador viejo, si llegara, abre su ventana (que nadie ve) y espera el botón: a los 2 minutos
  sin informe la laptop detiene la tarea y lo dice, sin haber tocado nada.
- `scripts/pasar_build_al_pendrive.sh --solo-bajar` baja el build de hoy sin pendrive (lo usa el
  script SSH). Los tres archivos de esto no cambian ningún `.exe`: están fuera de `RUTAS_BUILD`.
- **La laptop de Leo no se actualiza así** (no tiene SSH): pendrive, después del local.
- **Sin probar en Windows real** (el CI de Windows prueba el ayudante como administrador: los
  permisos por SID, el `tar.exe` de Windows con el paquete de la laptop, las llaves y una tarea de
  verdad como SYSTEM): `sftp` a `/C:/OtterActualizacion`, la tarea lanzada desde una sesión de SSH,
  y que el antivirus deje correr el Actualizador desde esa carpeta (la exclusión es de
  `C:\SistemaDual`). Corriendo como SYSTEM, lo que la revisión final copia "al Escritorio" va al
  Escritorio de SYSTEM (no lo ve nadie); la tabla llega igual a la laptop en el informe.
- **Lo que agarró el CI de Windows (12 y 13/12), y frenó el build de `main` hasta arreglarlo:**
  - **Un `powershell.exe` 5.1 lanzado desde algo que corría en PowerShell 7 hereda las carpetas de
    módulos de la 7, y los cmdlets que se cargan de un módulo "no existen"** (`Get-FileHash`,
    `Get-Acl`). Los que vienen de fábrica (`Get-Item`, `Test-Path`) andan, así que parece un error
    suelto. El ayudante saca esas carpetas al arrancar y calcula el sha256 con .NET; la prueba
    falla si vuelve a aparecer uno de esos cmdlets.
  - **Que `icacls` salga con 0 no dice que no quedó nadie más**: quedó S-1-3-4 ("derechos del
    propietario", heredado de la carpeta temporal de Python). El ayudante relee los permisos, saca
    lo que sobre y, si no quedan solo administradores y SYSTEM, frena.
- **Necesita un build nuevo**: el `3a93e40` que tiene el local no conoce `--sin-ventana`. Lo trae el
  build de `main` con este cambio (el mismo que los vencimientos).
- **ANDUVO el 13/12/2026** con el build `3025818`: la llave, `--solo-bajar`, `--solo-mandar` y la
  actualización, en verde, revisión final en SI y la Caja en orden. Ese día **se perdió el pendrive
  `OTTER`**: la vuelta atrás (`~/otter_builds/guardado`) se rehízo con el artefacto `3a93e40` bajado
  de GitHub (las 8 apps). Y se subió el tag `deposito-v1.1.0`.

**El SSH en la laptop de Leo (13/12/2026), a medias.** `soporte_remoto.ps1` como administrador
creó `otter_soporte` y la regla del firewall (solo Tailscale), pero OpenSSH no se instaló: el
Windows Update de esa laptop no arranca (0x8024001e) y no se tocó. Se instaló el `.msi` oficial
`OpenSSH-Win64-v10.4.0.0.msi` (firma de Microsoft válida, `ADDLOCAL=Server`): `sshd` Running y
Automatic. **El `.msi` agrega su propia regla del puerto 22 ABIERTA a todo** ("OpenSSH SSH Server
Preview (sshd)"): se limitó, como la otra, a `100.64.0.0/10`. Si se reinstala, volver a limitarla.
El `ssh` común entra (con contraseña, que Matías reseteó con `net user otter_soporte *`), pero
**`sftp` se corta** ("Connection closed"), así que `--instalar-llave` frena ("no pude mandarle el
ayudante a la PC"). `sftp-server.exe` está y `sshd_config` tiene su `Subsystem`; el log de OpenSSH
muestra el login aceptado y "disconnected by user", sin errores. **Sospecha, sin confirmar:** el
`DefaultShell` que fija `soporte_remoto.ps1` (se le pidió sacarlo y reiniciar `sshd`; no quedó claro
si lo hizo, y "no me dejó"). Matías lo dejó para otro día. Lo que salió mal de `soporte_remoto.ps1`,
**sin arreglar todavía**: no frena de entrada sin administrador (pide la contraseña y después todo da
NO), muestra la IP de Tailscale al final (`ssh otter_soporte@<ip>`), no reconoce el OpenSSH del
`.msi` (solo mira `Get-WindowsCapability`) y fija el `DefaultShell`. **Ojo: `actualizar_por_ssh.sh`
es para la PC del LOCAL**: apuntarlo a la laptop de Leo instalaría `MaestroDueno` ahí (regla 2).
Para la laptop hace falta otro camino (solo `DuenoRemoto`).

### EL DUEÑO REMOTO NO CONECTA Y LEO TIENE INTERNET: OtterConexion.exe (22/12/2026)

Leo dijo que tiene internet pero el Dueño Remoto no le entra, y Matías pidió "un .exe que analice
todo lo que puede llegar a ser y lo solucione en el caso de detectarlo". Quedó **`OtterConexion.exe`**:
un botón, "REVISAR Y ARREGLAR", que revisa en orden y al final **vuelve a probar la conexión de
verdad** (el "anda" es un `/health` con el token que contesta, no una suposición). La lógica en
`pos_core/diagnostico_conexion.py` (todo pasa por un `Sistema`: el de verdad en Windows, uno de
mentira en las pruebas), la ventana en `apps/conexion/main.py`. Lo cuida `tests/test_conexion_dueno.py`.

- **Lo que arregla solo, desde la laptop:** el servicio de Tailscale parado o en Manual (queda
  automático); Tailscale desconectado (`tailscale up` a secas, que solo reconecta, y `tailscale set
  --unattended=true` para que no se corte al cerrar el ícono); **la PC del local con otra dirección**
  en Tailscale (busca la ÚNICA compu conectada que contesta `/health` como la API de Otter, 401 "token
  inválido", y recién a esa le manda el token; si lo acepta, corrige la `url` del `config.ini` del
  Dueño Remoto, con copia `config.ini.antes_revision_<sello>` y leyendo en modo estricto, así nunca
  pisa el token; con dos candidatas no toca nada); y **un proxy de Windows** (agrega `100.*` a "No usar
  proxy para" de HKCU, sin sacar nada).
- **Lo que dice qué hacer (una línea grande, la primera causa que frena):** sin internet o sin DNS;
  Tailscale sin instalar; Tailscale que perdió la sesión o espera aprobación (**lo reautoriza Matías
  con su cuenta**, no se intenta); la PC del local desconectada ("apagada, suspendida o sin internet",
  con desde cuándo); **la PC conectada que contesta en el 8766 y no en el 8765** (el servicio de stock
  caído: el watchdog lo levanta en 5 minutos, si no Matías por SSH); la PC que no contesta nada; el
  token que la PC no acepta (cargarlo copiado, nunca tipeado); el `config.ini` que falta o está
  dañado. Avisa también si la autorización de Tailscale vence en menos de 14 días y si una placa de la
  casa usa el rango 100.64/10.
- **El proxy era un bug del Dueño Remoto, y se arregló ahí también.** `requests` usa de fábrica el
  proxy del sistema (en Windows lo lee del registro: lo ponen antivirus, control parental o
  "aceleradores"), y un proxy no llega a la red de Tailscale: con todo bien, Leo veía "no contesta,
  revisá Tailscale". `RemoteBackend` ahora usa una `Session` con `trust_env = False`. **Necesita el
  build y actualizar la laptop**; hasta entonces, el `.exe` lo saltea con la excepción del registro.
  No se sabe si es lo que le pasa a Leo: es una causa que no se veía con ninguna otra revisión.
- **Nada de lo que muestra o guarda tiene IPs, el token ni la cuenta** (`tapar()`: IPv4, IPv6 de
  Tailscale, correos y el token). El informe va al Escritorio (`otter_revision_conexion.txt`) y se
  puede mandar.
- **Cómo le llega a Leo: un Release** (tag `conexion-v*`, job `release-conexion`), un solo archivo
  (`--onefile`) que se baja sin iniciar sesión (el repo es público). Tiene que ser así: si lo que
  falla es Tailscale de la laptop, Matías no puede entrar por SSH ni mandarlo por la red. Pide
  administrador (`--uac-admin`, para arrancar el servicio de Tailscale) y SmartScreen lo frena la
  primera vez ("Más información" -> "Ejecutar de todas formas"). **No va en `build_all.bat` ni al
  pendrive**: se compila aparte (`build/build_conexion.bat`) en el job `exe-conexion`, en cada push
  (no en los pull request), que corre su `--autoprueba` (revisa sin arreglar nada y escribe el
  informe). **Los tags los sube Matías** desde su laptop.
- **Corrido desde el pendrive del Actualizador revisaba la copia equivocada** (22/12/2026, la
  primera vez en la laptop de Leo): al lado del `.exe` estaba `D:\DuenoRemoto`, la del build, con el
  `.exe` y sin `config.ini` (regla 3), y decía "no tiene guardada la conexión" sin mirar `C:\Otter`.
  Ahora gana la carpeta con `[conexion_remota]` y, si no hay, la de `C:\Otter`
  (`buscar_carpeta_dueno`). Con el `.exe` viejo: copiarlo al Escritorio y correrlo desde ahí.
- **Sin probar en la laptop de Leo** (el CI de Windows compila el `.exe`, lo arranca y prueba el
  registro del proxy). No probado de verdad: `tailscale up`/`set` y el estado de Tailscale (el runner
  no lo tiene), y que un antivirus no frene un `.exe` de PyInstaller `--onefile` bajado de internet.
  Si corre con otra cuenta de administrador que la de Leo, la excepción del proxy va al registro de
  esa cuenta (el Dueño Remoto nuevo no lo necesita).

### EL SSH DE LA LAPTOP DE LEO EN UN BOTÓN: OtterSSH.exe (22/12/2026)

Matías pidió "un .exe que configure todo el SSH para la laptop de Leo", para llevarlo en un USB.
Quedó **`OtterSSH.exe`** (`apps/ssh_laptop/main.py`), que corre **`scripts/ssh_soporte.ps1`**. Va
en un pendrive con la llave **pública** de Matías al lado (`otter_soporte.pub`, de `~/.ssh` de su
laptop: la misma que se instaló en el local el 13/12) y, opcional, el `.msi` oficial de OpenSSH.

- **Lo que hace, y lo comprueba leyendo de vuelta:** OpenSSH (el de Windows o el del `.msi`; si
  falta, Windows Update y si no el `.msi` del pendrive, solo firmado por Microsoft); `sshd`
  automático, con reintentos y corriendo; **todas** las reglas del firewall que dejan entrar al 22
  o a `sshd.exe` limitadas a Tailscale y en cualquier tipo de red (el `.msi` deja una abierta), y
  las que lo bloquean, apagadas; `otter_soporte` habilitado, administrador, con la contraseña que
  no vence y oculto (**la contraseña no se toca** si ya existe; si no existe se crea con una al
  azar que nadie sabe: se entra con la llave); el `sshd_config` con el sftp y las llaves de los
  administradores (cada cambio con copia y `sshd -t`, si no pasa vuelve la copia); la llave de
  Matías **con `otter_remoto.ps1 instalar-llave`** (el mismo código de permisos que anduvo en el
  local); Tailscale en `unattended` y su nombre en la red.
- **La prueba de verdad:** con una llave temporal entra por SSH a la misma compu (127.0.0.1), corre
  un comando, corre PowerShell como lo hace `actualizar_por_ssh.sh` y pasa un archivo por sftp. Si
  algo falla prueba **sin el `DefaultShell`** (lo fija `soporte_remoto.ps1`; si no sirve lo
  devuelve) y, si el comando anda y el sftp no, con **`internal-sftp`** (si no sirve, vuelve la
  copia). La llave temporal se saca en un `finally`. Si falla, el informe trae los últimos eventos
  de OpenSSH (con las IPs tapadas).
- **La primera entrada espera hasta 3 minutos** (31/12/2026): cuando entra por primera vez un usuario
  recién creado, Windows le arma el perfil y mientras tanto el SSH no contesta. Con 20 segundos de
  paciencia, una corrida de GitHub dio "no entra o no corre comandos" con todo bien (la entrada
  siguiente anduvo al instante); en una laptop lenta habría pasado lo mismo.
- Frena **antes de tocar nada** si no es administrador (`--uac-admin` lo pide solo), no pide nada
  por teclado y no muestra IPs. El informe va al Escritorio (`otter_ssh_laptop.txt`).
- **El CI de Windows lo corre de verdad** (job `exe-ssh-laptop`, en cada push): instala OpenSSH en
  el runner, corre el `.exe` con una llave, entra desde afuera con ssh, PowerShell y sftp, mira que
  la llave de prueba se haya ido y los permisos del archivo de llaves, rompe a propósito el shell
  por defecto (uno que no existe), una regla del 22 abierta, el servicio parado en Manual y el
  vencimiento de la contraseña, y vuelve a correr el script: tiene que arreglar todo, y la vez
  siguiente no cambiar nada. Ahí Tailscale no está: esa fila da NO y es la única aceptada.
- **No se sabe todavía por qué se cortaba el sftp en la laptop de Leo**: el `.exe` prueba los dos
  arreglos conocidos y, si ninguno sirve, deja los eventos de OpenSSH en el informe.
- **`soporte_remoto.ps1` sigue igual** (lo usa OtterBlindaje en el local, donde el SSH anda): unir
  los dos queda pendiente. Y la laptop todavía no se actualiza por SSH: `actualizar_por_ssh.sh` es
  para el local (instalaría `MaestroDueno`, regla 2).

### LO QUE PIDIÓ LEO EL 24/12/2026: COSTOS EN EL ALTA Y EN FILTROS, NEGRITA, ESCANEAR AL FILTRO

Matías trajo cuatro pedidos de Leo (para el Dueño Remoto, que es el mismo Panel). **Ojo: la primera
vez se hicieron sobre la rama vieja** (`claude/elegant-hawking-w8895y`, que salía de la rama por
defecto de GitHub, no de `main`; ver "Cómo trabajar en este repo"): ese trabajo (`5df3f59`, con un
`ApiDueno`) **no sirve y no se mergea**. Se rehízo sobre `main`. Lo cuida
`tests/test_alta_costos_y_filtros.py` (por la función, la pantalla y el Dueño Remoto contra la API real).

- **Alta con costos** (pestaña Stock): Costo S/IVA, IVA % (21 de entrada), Precio Costo, % Ganancia
  y Precio Venta, con la cuenta de Precios y Enter de campo en campo hasta "Agregar producto". Los
  costos son opcionales y **el Panel los manda solo si se cargó alguno**: así un alta sin costos anda
  contra un local viejo; con costos, el local viejo contesta "unexpected keyword" y el cartel dice que
  falta el Actualizador. En `pos_core`: `products.crear_producto(costo_sin_iva=, precio_costo=,
  margen=)` y `costos_del_alta` (un % que no explica el precio no se guarda: va el real).
- **Negrita en lo elegido**: `apps/theme.resaltar_seleccion_en(self)` después de armar las pestañas
  (como `habilitar_copiar_pegar_global`: una grilla armada después no la tiene). ttk no deja cambiar
  la letra de la fila seleccionada desde el estilo: se le pone y saca la etiqueta `elegida`. La lista
  de filtros guardados era un `tk.Listbox`, que no puede poner un renglón en negrita: pasó a
  `ListaElegible` (un Treeview con la parte de Listbox que se usa; guarda los textos aparte porque un
  Treeview devuelve "007" como el número 7). La ventanita "¿costo o ganancia?" sigue siendo Listbox
  (no es un producto, y sus pruebas la buscan así).
- **Escanear en Filtros**: campo "Escaneá para agregar" arriba de "En este filtro". Lo que existe se
  suma (si ya estaba, lo dice); un código que no existe abre el alta (con costos) y lo creado queda
  en el filtro. Esc no crea nada. Nada se guarda en el filtro hasta "Guardar filtro", como siempre.
- **Apartado "Costos del filtro"** (abajo de "Aplicar %"): cada producto con costo sin IVA, IVA
  (deducido de los dos costos, `precios.iva_implicito`: el IVA no se guarda aparte), costo, % de
  ganancia, cuánto gana y venta; en rojo los que están a pérdida; un resumen (`precios.resumen_costos`,
  ganancia REAL promedio). Elegir uno lo carga abajo (`apps/master_dueno/cadena_costos.py`, la misma
  regla de Precios: un campo solo recalcula si cambió) y se guarda con `actualizar_precios` mandando
  `esperado` (si una factura lo cambió mientras tanto, no se pisa y se recarga). **"Misma ganancia
  para todo el filtro"**: `bulk_edit.fijar_ganancia` / `previsualizar_ganancia` (nuevas en la API
  remota): venta = costo x %, redondeo a la centena de siempre (una baja nunca sube el precio), el %
  guardado es el elegido, sin costo no se toca. Es idempotente: no lleva el freno de `esperados`.
- **Qué necesita el local nuevo** (primero el local, como siempre): el alta con costos y la misma
  ganancia. Lo demás (ver costos, editar uno, escanear, negrita) anda con el `StockService` del 13/12.
- **No tocado ese día:** la app del celular de Leo (lo tiene desde la 2.3.0, abajo) ni la del depósito.

### EL DUEÑO REMOTO EN MODO OSCURO (26/12/2026)

Matías pidió, antes de desplegar lo del 24/12: "cambiarle la estética al Dueño Remoto, más agradable a
la vista, similar pero no igual a la versión de celular, con el modo oscuro por defecto". Quedó el
**tema Otter** (`apps/theme.py`: `OTTER_OSCURO`, `OTTER_CLARO`), con los colores de la app del
celular (el caramelo, la crema y el carbón del logo, `apps/movil_comun/lib/tema.dart`) pasados a
escritorio. Lo cuida `tests/test_dueno_remoto_tema.py`.

- **Solo el Dueño Remoto.** `AppDueno(tema=...)`: sin tema es el de siempre, así que el Panel del
  local, el del pendrive, la Caja y las herramientas no cambian (la prueba lo controla).
  `aplicar_tema(root)` sin paleta es exactamente lo de antes; con una ventanita (`aplicar_tema(top)`)
  usa la paleta de la ventana principal, porque el estilo de ttk es uno para todas.
- **Oscuro de entrada**, también la pantalla de conexión. Arriba a la derecha, **"Modo claro" /
  "Modo oscuro"** cambia con la ventana abierta y queda guardado en `[apariencia] tema` del
  `config.ini` del Dueño Remoto. **Se guarda con `config.actualizar_config_estricto`**: si el archivo
  no se puede leer entero (mal formado, o el antivirus lo tiene un instante) no escribe nada. Con la
  escritura común, un `config.ini` que justo no se pudo abrir se reemplazaba por los valores por
  defecto y se perdían la dirección y el token (regla 4). Si no se puede guardar, el modo cambia igual.
- **Encabezado nuevo:** el logo (`apps/assets/logo_otter_36.png`), "Otter · Panel del dueño", la
  conexión como un punto con su texto, y el botón del modo. **La franja roja de "sin conexión"
  aparece solo cuando se corta** (antes era una franja entera siempre, gris, verde o roja).
- **Cómo se cambia de modo en vivo:** lo de ttk lo cambia el estilo; lo de tk se pinta con
  `pintar(widget, bg="bg", fg="danger")` / `pintar_etiqueta(tree, "vencido", ...)`, que recuerdan la
  CLAVE de la paleta y `cambiar_paleta()` repinta con la otra. **Un color nuevo en el Panel va con
  `pintar()` y una clave de la paleta, nunca un `#hex` suelto**: la prueba recorre cada widget después
  de cambiar de modo y falla si queda un color del modo anterior. Las claves nuevas van en las dos
  paletas Otter y en `COLORS` (con el valor de siempre).
- **La letra de los títulos ahora se ve como título** en el tema Otter: `option_add("*Font")` del
  tema de siempre también le pone la letra a cada `ttk.Label` y pisa la de su estilo (en el Panel del
  local, `Header.TLabel` no sale ni más grande ni en negrita, y así sigue). En el Otter la letra va
  por tipo de widget.
- **El contraste se mide** (WCAG, 4,5 a 1) sobre los colores que de verdad tienen los estilos y los
  widgets, en los dos modos. Dos colores del claro se oscurecieron por eso.
- De paso, en los dos temas: "Cancelar oferta seleccionada" y "Dar por resuelto" salían a la DERECHA
  de su lista, cortados (la lista va empaquetada a la izquierda por la barra de `agregar_scroll_vertical`
  y lo que se empaqueta después le queda al costado). Ahora van abajo.
- **No depende del local**: es dibujo, y alcanza con el Dueño Remoto nuevo en la laptop. Los cuadros
  de mensaje y de elegir archivo son los de Windows y siguen claros. **Sin ver en Windows real**
  (capturas en Linux con Selawik, ver "Cómo probar").

### LA APP DE LEO COMPLETA (30/12/2026), Y LO QUE VIENE: LA VOZ

Matías pidió un modo **por voz, con respuesta hablada en el momento**, para la app de Leo y la del
depósito: consultas (stock, precio, costo, IVA...) y órdenes (todo lo que se hace a mano), sin tener
que decir el nombre exacto ("subí 300 pesos al costo de la mayonesa natura grande"), y que si algo no
está claro **pregunte las veces que haga falta: "es preferible que pregunte antes de equivocarse"**.
Y antes, que la app de Leo tenga **todas** las funciones que él ya tiene en la laptop.

**El plan, en 4 fases. Aprobó la 1 y la 2; la 3 y la 4 no se empiezan sin su OK:**
1. **Completar la app de Leo** (hecha, abajo; en `main` desde el 31/12/2026).
2. Voz para **consultas**, que no cambia nada (programada el 31/12/2026: ver la sección siguiente).
3. Voz para **órdenes**, con confirmación y "deshacé lo último".
4. Voz en **Otter Depósito**, sin costos ni cambios de precio.

Reglas de la voz que se le presentaron con el plan: la IA **solo interpreta** y el sistema ejecuta una
lista cerrada de acciones; los números que se dicen salen de la base, nunca de la IA; sin un "dale"
claro no cambia nada; un producto solo queda con el precio exacto y un filtro se redondea a la
centena, como hoy; y si la voz falla, la Caja sigue igual.

**Lo que sumó la app de Leo (2.3.0, contrato 4, API 2.4.0):** nombre, rubro y subrubro (el lápiz de la
hoja de precios); costo, IVA y ganancia en el alta; en los filtros, si sube el **costo** o la
**ganancia**, o **la misma ganancia para todos**; ofertas; la alerta de un producto; vencimientos; y lo
que se quitó del carrito. En la PC quedan, a propósito: Excel, ARCA, el token de Telegram y "Quitar
TODOS los umbrales propios".

- **No cambió la base** (`sql/` y `db.py` están igual), **y la Caja y el Panel siguen haciendo lo mismo**.
  Las rutas nuevas llaman a las mismas funciones de `pos_core` que el Panel; lo nuevo es
  `products.editar_ficha`, la vista previa y el "no repetir" de `ofertas.py`, y las lecturas de
  `panel_celular.py`. Lo único que la Caja toca de todo esto: la cuenta de la oferta pasó a
  `ofertas.aplicar_oferta` (la misma, ahora compartida con la app) y, si dos ofertas se crearon en el
  mismo milisegundo, manda la última.
- **El contrato 3 quedó congelado** (`contrato_api_celular_v3.json`): la app 2.2.0 está publicada y
  tiene que seguir andando. Lo nuevo va en rutas nuevas y en `contrato_api_celular_v4.json`, que se
  escribe con respuestas reales (`tests/test_api_celular_contrato_4.py --escribir`).
- **Una PC vieja ignora sin avisar los datos que un pedido trae de más** (pydantic): un alta con costo
  contra una PC de contrato 3 daría "listo" y el costo se perdería. Por eso la app pregunta antes
  `contratoDeLaPc()`. En las pantallas que usan rutas nuevas, la PC vieja contesta `ruta_inexistente` y
  la app dice que falta el Actualizador (`textoError` / `ErrorDePantalla` en `widgets/comunes.dart`).
- **La hoja del celular respeta el IVA del producto** (10,5 %: sale de la relación entre sus dos
  costos). La de Precios del Panel calcula siempre con 21 %: no se tocó.
- **Arreglado de paso:** la app mostraba $ 0 y "en oferta" en un producto cuya oferta la Caja no aplica
  (le bajaron el precio después), y la pantalla de alertas decía que un umbral propio **apagado** "no
  avisa", cuando ese producto sigue el umbral global.
- **Las ofertas van por código de barras** (como en el Panel): un producto con 6 códigos necesita 6.
- Lo de los vencimientos que usan las dos apps (la lectura de la fecha, el diálogo, la tarjeta) vive en
  `apps/movil_comun/lib/vencimientos.dart`; cada app tiene su pantalla y su sesión. Por eso Otter
  Depósito pasó a **1.1.1+3**: hace lo mismo que la 1.1.0 (más quién resolvió cada fecha en la lista de
  resueltos). No hace falta instalarla por esto.
- `lib/pantallas/ajuste_anterior.dart` es el ajuste masivo de siempre, solo para una PC de contrato 3:
  se puede borrar cuando el local tenga el build nuevo.
- Las pruebas de pantalla usan `test/app_de_prueba.dart` + `servidor_falso_4.dart` (las cuentas de la
  PC, copiadas; `servidor_falso_test.dart` las compara con las respuestas reales).
- **No se probó en un celular real** (solo en el CI y en pruebas con la pantalla de un celular).

### LA VOZ: CONSULTAS (fase 2, 31/12/2026) — leer antes de tocar `pos_core/voz_*` o la app de Leo

Leo toca el micrófono, pregunta («¿a cuánto está la natura grande?», «¿y el costo?») y la app contesta en
voz alta y por escrito. **Está en la rama `claude/voz-consultas`, que ya trae lo de la fase 1 y no se mergeó
a `main`. Nada desplegado, y sin probar con la IA de verdad, con la voz de Microsoft ni en un
celular** (las pruebas usan la librería real contra servidores de mentira, `tests/_ia_de_mentira.py`).
Contrato 5, API 2.5.0, app 2.4.0. Cómo se usa y cómo se cargan las claves: `apps/movil_dueno/README.md`,
secciones 3.5 y 5.1.

**Decisiones (las aprobó Matías con el plan, no re-litigar):**
- **La IA no contesta: llena una ficha** (qué quiso saber y de qué producto de una lista de ~40 nombres).
  El número lo lee la PC de la base y lo dice con frases propias. Así una IA que se equivoca puede, a lo
  sumo, entender otra cosa —y el nombre del producto se dice siempre—, nunca inventar un precio. No le
  llega ningún precio, costo, stock ni venta. Las voces "en vivo" todo en uno se descartaron por eso.
- **Primero la PC sola, después la IA, y ante la duda pregunta.** Si TODAS las palabras de la frase se
  explican, contesta la PC (al instante y gratis); si queda una sin explicar, va a la IA; y si entra más
  de un producto o un tamaño que no dijo, pregunta, **haya elegido lo que haya elegido la IA** (`aclarar`).
  Sin IA (sin clave, saldo, internet o pasado el tope de 300 por día) sigue andando y pregunta más.
- **"La grande" se aprende** (`Voz_Apodos`) solo si con eso alcanza para saber cuál es la próxima vez, y
  "No era ese" lo olvida. Va por `uuid_unico`, como los depósitos.
- **Es de solo lectura**: "subile 300 pesos" se entiende y contesta que por voz todavía no.
- **Lo que se escucha va en palabras y lo que se lee en cifras** (`decir` / `leer`): "4.600" leído por una
  voz sintética puede salir "cuatro punto seiscientos".
- Lo escrito no se contesta en voz alta (hay clientes adelante). Lo que se preguntó queda en
  `logs\api_celular_voz.log`: es lo que se mira cuando Leo diga "no me entiende".

**Cómo está hecho:** `voz_texto` (medidas y números dichos), `voz_buscador` (los nombres, y cuándo hay que
preguntar), `voz_consultas` (la charla), `voz_respuestas` (las frases y las tarjetas), `voz_ia`, `voz_apodos`
y `voz_microsoft`; rutas `/api/voz/...`; en la app, `lib/voz/` y `pantallas/voz.dart`. Tablas nuevas
`Voz_Apodos` y `Voz_Uso` (`CREATE TABLE IF NOT EXISTS`; `db.TABLAS_VOZ` está entre las opcionales: sin
ellas la voz anda igual, sin acordarse). La charla no vive en la PC: el `contexto` va y viene con el celular.

**Lo que costó, para la próxima:**
- La librería `anthropic` va con la versión fija, como todo lo de `requirements.txt` que usa ApiCelular, y se
  importa recién al usarla: si faltara, la API arranca igual. `temperature`, `top_p` y `top_k` dan error 400.
- **Una frase corta quiere decir otra cosa según de qué venían hablando**: "¿cuánto hay?" después de un
  producto contestaba las ventas del día. Y una cantidad cambia la respuesta: "¿cuánto salen dos cocas?" se
  contesta "la unidad". Al sumarle frases a la PC sola, probarlas también **en medio de una charla**.
- El 22 % de los nombres se diferencia de otro solo por el tamaño: por eso el tamaño se pregunta siempre.
- **El celular pega y separa las marcas como le parece**: "bonobon" es BON O BON y "rosa monte", ROSAMONTE.
  Se arregla al entrar la frase (`Indice.como_en_la_lista`), porque a la IA solo le llegan los nombres que
  la PC encuentra parecidos: lo que la PC no encuentra, la IA tampoco lo puede elegir. Ojo con las palabras
  de preguntar: "¿a cuánto la COMPRO?" no es la marca COM PRO, ni "casi NO", CASINO.
- **Un número puede ser del nombre y no un tamaño** (9 DE ORO, MACH 3, 0000, 70%, N°40, DOS ANCLAS), y
  "cero" es cuál, no cuánto (coca CERO). "Filtro" también es el de armar cigarrillos: "el filtro OCB" es un
  producto; "el grupo", siempre uno de Otter.
- En Flutter, un `late final x = context.read(...)` que recién se usa en `dispose` revienta al salir de la
  pantalla: se lee en `initState`.

**Probarla en un celular sin tocar el local:** `scripts/probar_voz_PASOS.txt`. La laptop de Matías hace de
PC del local (`scripts/probar_voz.py`), con su propio PIN y una copia del respaldo del local, y sirve para
toda la app, no solo la voz. El 31/12 se ensayó acá: los comandos en fish con Python 3.14 y, en una red
simulada con direcciones de Tailscale, una charla entera con el código de la app contra esa API. Falta lo
que solo tiene un celular: el micrófono, el parlante e instalar el APK.

**El examen** (`scripts/examen_voz.py`) les hace a las tres IA las mismas preguntas con el código de la PC y
los nombres reales, y dice cuántas entendió cada una, los segundos y lo que cuesta. Con 79 frases escritas
por Claude (no por Leo), la PC sola: 48 bien, 30 preguntó y ofreció la correcta, 1 no entendió, 0
equivocadas. Y nombrándole los 2.456 nombres de la lista vieja como los diría una persona: 2.426 los contestó
de una, 30 preguntó y **ninguno lo contestó por otro**. El archivo de las frases y el catálogo **nunca se
suben** (repo público).

## Lo que falta hacer

**Pendiente:**
- [ ] **La voz (fase 2): lo que falta de Matías** (31/12/2026). (1) 30 a 50 preguntas como las haría Leo,
      en audio o escritas; (2) una cuenta en platform.claude.com con saldo prepago y la recarga automática
      apagada (la clave **no** va por chat: en la sesión de Claude, con el formulario seguro); (3) qué voz
      (Elena o Tomás, de Microsoft, que necesitan una cuenta de Azure; mientras tanto habla la del
      celular) y quién paga. Con 1 y 2 se corre el examen y se elige la IA: hasta entonces viene puesta
      `opus`, que es la más cara y la que Anthropic obliga a guardar 30 días lo que se le manda.
- [ ] **Desplegar la voz**, después de lo de Leo (abajo): mergear `claude/voz-consultas`, la PC del local con el
      build de `main` (cambian `pos_core`, `sql` —solo tablas nuevas, las crea el servicio— y `ApiCelular`),
      cargar la clave en la PC, el tag `movil-v2.4.0` y el APK en el celular de Leo. Probar en el celular de
      Matías antes: es lo primero que se prueba con un micrófono de verdad.
- [ ] **Desplegar la app de Leo completa (30/12/2026).** En `main` desde el 31/12 (`68cef6b`, pull
      request 8; desde el `738adde` no cambió ni la base ni cómo se graba una venta). Pasos:
      `scripts/actualizar_por_ssh_PASOS.txt`, al día en la rama de la voz (la de `main` habla del build
      del 12/12 y guardaría la vuelta atrás equivocada). Primero la PC del local (build completo de
      `main` por SSH: cambian `pos_core` y `ApiCelular`), después el tag `movil-v2.3.0` desde la laptop de
      Matías y el APK en el celular de Leo. La app nueva contra la PC de hoy (contrato 3) anda igual, y en
      lo nuevo dice que falta el Actualizador. Con esto en `main`, `pasar_build_al_pendrive.sh` pide el
      build nuevo también para la laptop de Leo (le sirve: trae todo lo anterior).
- [ ] **Desplegar lo de Leo del 24/12 (costos en el alta y en Filtros, negrita, escanear al filtro) y
      el modo oscuro del Dueño Remoto (26/12).** Van en el mismo build: el modo oscuro solo cambia el
      Dueño Remoto (y `pos_core/config.py`), así que en el local no hace nada. **Todo en `main` desde el
      26/12 (`738adde`, CI en verde; el build `otter-windows-738adde` vence el 9/1).**
      Build completo de `main`: primero la PC del local por SSH (`scripts/actualizar_por_ssh.sh`,
      cambian `StockService` y el Panel), después el Dueño Remoto de la laptop (por pendrive: no hay
      camino por SSH para la laptop). Ojo: con esto en `main`, `pasar_build_al_pendrive.sh` deja de
      aceptar el `e4b9a35` del pendrive de la laptop y pide este build (que es el que conviene que
      lleve). Prueba en la laptop: un alta con costo + ganancia, escanear un código nuevo en Filtros,
      cambiar un costo en "Costos del filtro" y ver la negrita al elegir. Y que abra en oscuro,
      "Modo claro" cambie todo, y al cerrar y abrir siga en claro (y conecte: el token sigue ahí).
- [ ] **Leo no puede entrar con el Dueño Remoto aunque tiene internet (22/12/2026).** Está
      `OtterConexion.exe` (ver su sección). **En `main` desde el 22/12 (`e4b9a35`, CI en verde,
      build completo incluido).** El Release `conexion-v1.0.0` está publicado desde el 24/12, con el
      arreglo del 23/12. Falta: mandarle a Leo el link y que lo corra **como
      administrador**; pedir la foto de la línea grande o el informe del Escritorio. Después,
      actualizar el Dueño Remoto de la laptop (sin proxy) con el build de `main` (`e4b9a35`; el
      13/12 NO se actualizó, sigue el del 28/11). Se le dio a Matías (22/12) un solo pendrive para
      la laptop: el build con `pasar_build_al_pendrive.sh` + `OtterConexion.exe`, `OtterSSH.exe` y
      `otter_soporte.pub` en la raíz. Orden allá: OtterConexion (foto de la línea grande),
      Actualizador (tiene que decir "laptop del dueño"), probar el Dueño Remoto, OtterSSH.
      **22/12 a la noche:** desde el pendrive dijo "no tiene guardada la conexión" (revisaba la
      copia del build, ver su sección); se le pidió correrlo desde el Escritorio. El arreglo está
      en `main` desde el 23/12 (`6da4472`). El build del pendrive (`e4b9a35`) sigue sirviendo: el arreglo solo cambia
      `pos_core/diagnostico_conexion.py`, que no lo usa ninguna de las 8 apps (solo OtterConexion
      y OtterSSH), pero `pasar_build_al_pendrive.sh` ahora pide el build nuevo.
- [ ] **El SSH de la laptop de Leo: correr `OtterSSH.exe` desde el pendrive** (22/12/2026, ver su
      sección), con `otter_soporte.pub` al lado. En `main` desde el 22/12 (`e4b9a35`); se le dieron a Matías los
      comandos para bajar los dos `.exe` (artefactos de la corrida de la rama, vencen el 5/1) y
      pasarlos al USB con la `.pub`. Después, desde la laptop de Matías, `ssh -i
      ~/.ssh/otter_soporte otter_soporte@<la IP de su nombre en Tailscale> whoami`. Si el sftp sigue
      sin andar, mirar los eventos del informe. Falta también un camino para actualizar el Dueño
      Remoto de la laptop por SSH (`actualizar_por_ssh.sh` es solo para el local).
- [ ] **Unir `soporte_remoto.ps1` con `ssh_soporte.ps1`** (13/12/2026): el primero sigue sin frenar
      sin administrador, muestra la IP al final, no reconoce el OpenSSH del `.msi` y fija el
      `DefaultShell`. Lo usa OtterBlindaje en el local, donde el SSH anda: no tocarlo sin probar.
- [ ] **Desplegar los vencimientos (12/12/2026)** (ver la sección de arriba). **La PC del local ya
      lo tiene (13/12, por SSH, el `3025818`) y el tag `deposito-v1.1.0` se subió**; falta la laptop
      de Leo (no se reportó) y la app 1.1.0 en el celular del empleado. Build completo
      (cambian `pos_core`, `services`, `sql` y el Panel): el Actualizador en la PC del local (el
      servicio crea las tablas al arrancar; ApiCelular 2.3.0), después la laptop de Leo (pestaña
      Vencimientos en el Dueño Remoto), y la app del depósito 1.1.0: **tag `deposito-v1.1.0` desde la
      laptop de Matías** (desde la sesión de Claude no sube) e instalarla encima de la 1.0.0 en el
      celular del empleado (misma firma; si el Samsung la rechaza, `adb install -r`). La app nueva
      contra una PC vieja anda igual y la pantalla de vencimientos dice que falta actualizar la PC.
      Prueba: paso 9 de la sección 5 de `apps/movil_deposito/README.md`. **Sin respuesta de Matías:**
      si quiere notificación de Android con la app cerrada. (En la app de Leo: sí, está en la 2.3.0.)
      **No se probó en un celular real ni en Windows** (solo el CI y xvfb).
- [ ] **Desplegar la Caja nueva (cartel + pestañas) y el arreglo de la edición masiva, juntos (1/12/2026).**
      Matías pidió el arreglo de "con costo la ganancia cambia" en la laptop de Leo: esa cuenta corre en
      el `StockService` del local, así que va el **build completo**, primero el Actualizador en el local
      y después en la laptop: pasos 1, 2, 3, 7, 13 y 14 de `scripts/desplegar_depositos_PASOS.txt` (se
      le dieron el 1/12; lo de los depósitos queda instalado y dormido hasta el PIN del empleado). Ese
      build ya lleva la Caja nueva: **el atajo de "Actualizar SOLO la Caja" ya no hace falta**. Hasta
      entonces, Enter o Esc cierran el cartel. Confirmar después: revisión final en SI, "Venta 1" arriba
      del carrito, y un ajuste con "costo" sin "(ganancia X % -> Y %)" en el resultado. **Sin respuesta
      todavía:** si las pestañas son lo que quería (o dos ventanas).
      **El 1/12 NO llegó:** 44 en verde en la laptop de Matías (`main` `e2da550`), pendrive copiado con
      las 8 en OK y el Actualizador corrido en la laptop de Leo, pero ni la laptop muestra la pestaña
      Depósitos ni la Caja del local las pestañas de venta. Las dos aparecen siempre con el programa del
      1/12 (no dependen de la base ni de la conexión), así que lo instalado es un build anterior al
      28/11 23:49. La salida del build (paso 2) nunca se vio: lo más probable es que el `dist` copiado
      fuera el del 28/11 (no se compiló, o falló: `build_all.bat` no frena si una app no compila y deja
      la anterior en `dist`). **Confirmado:** en el pendrive estaban los `.exe` del 28/11 (19:34 a 20:48)
      y la Caja del 29/11 (la del atajo), o sea lo mismo que ya tenían el local y la laptop: el 1/12 no
      se compiló nada. Rehacer 2, 3, 7 y 13; el bloque de copia del paso 3 ahora no copia un programa
      que no sea de hoy.
      **1/12 a la noche: la Caja nueva quedó en el local por el atajo** (el primer intento tampoco
      llevó nada: el pendrive seguía con la Caja del 29/11 y en el local no se tocó nada). Matías:
      "Ahora sí". El resto del local sigue en el 28/11. **La laptop NO va antes que el servicio del
      local**: el Dueño Remoto del 1/12 manda `costos_esperados`, que el `aplicar_ajuste_masivo` del
      28/11 no acepta (TypeError), y toda edición masiva de Leo daría "No se pudo confirmar el
      cambio". Al revés sí anda: con el `StockService` nuevo, el Dueño Remoto del 28/11 ya usa la
      cuenta nueva y la ganancia queda igual. Para eso alcanza con compilar `MaestroDueno`,
      `StockService` y `DuenoRemoto` y correr el Actualizador del pendrive (el del 28/11 sirve).
      **3/12: la laptop nueva de Matías es Linux (CachyOS)**: los `.exe` los compila GitHub (ver
      "Cómo trabajar en este repo"). Armarla con `scripts/laptop_nueva_PASOS.txt` y seguir desde el
      paso 1 de la guía de los depósitos (el 3 es `scripts/pasar_build_al_pendrive.sh`). **La laptop
      nueva es la única herramienta de trabajo** (Matías, 3/12): la vieja no es respaldo de nada y
      la guía la saca de Tailscale. **El primer build de GitHub no se probó todavía en el local**
      (en el CI salió bien el 3/12, `7a4b227`: las 11 apps, unos 11 minutos todo el CI, artefacto de
      738 MB). La vuelta atrás: `--guardar` ANTES de copiarlo (el pendrive del 1/12 tiene lo que anda
      en el local: la Caja del 1/12, el resto del 28/11) y, si falla, `--build
      ~/otter_builds/guardado` + el Actualizador otra vez (pasos 3 y 7 de la guía de los depósitos).
      **4/12: el pendrive del Actualizador (`MANT001`) tiene el sistema de archivos dañado.**
      `MaestroDueno` y `StockService` no se pueden leer (Linux las muestra sin fecha y de `root`):
      seguramente se sacó sin expulsar, o se cortó una copia entre el 1 y el 3/12. Se salvó con
      `rsync -rt` a `~/pendrive_MANT001` (ahí está también `respaldos_para_analizar`, del 8/10:
      pueden ser las copias del 5 y 6/10 del pendiente del ApiDueno), y **tampoco salieron
      `MaestroCaja` ni `OtterActualizador`**. **Verificado leyendo el log del rescate** (409 errores
      de lectura): `DuenoRemoto`, `ApiCelular` y `OtterBlindaje` salieron enteros (ni un error
      adentro); el `USB_Mantenimiento` salió a medias (a su `_internal` le faltan 4 carpetas de
      `tzdata` y el módulo `http` de Tcl, y a su `espejo_apps` cientos de archivos y carpetas) y se le
      pidió a Matías sacarlo de la vuelta atrás. Quedan 3 de 8. **MANT001 no se usa más para Otter**
      (errores en carpetas de fechas distintas): lo útil está en `~/pendrive_MANT001`. El build nuevo
      va a otro pendrive sano. En la visita, antes del Actualizador, la Caja, el Panel y el servicio
      se sacan de `C:\SistemaDual` y `--guardar --desde` los agrega (paso 7 de la guía de los
      depósitos). **Las herramientas viejas no hacen falta** (en el local no hay ninguna): sin el
      Actualizador, `--build` deja el del pendrive (el del build nuevo), que vuelve a instalar las de
      antes (lo único nuevo que hace con ellas son los accesos directos del PIN del depósito, que con
      el ApiCelular viejo no andan); sin el USB de Mantenimiento, saca el del pendrive, porque repara
      copiando los programas de su `espejo_apps` (`reparar_archivos_app` pisa todo lo que tenga otro
      tamaño) y con la versión de antes en el local le pondría la nueva. **Lección: un rescate en dos
      pasos (`rsync` a una carpeta y después `--guardar --desde`) esconde lo que no se pudo leer**:
      `--desde` compara contra la carpeta, no contra el pendrive. Y un `rsync -n` contra el pendrive
      tampoco lo ve todo (dio 45 faltantes): de una carpeta que no se puede listar no ve nada adentro.
      Lo que vale es el log del rescate, carpeta por carpeta. En Linux las horas de los `.exe` de un
      pendrive FAT se ven 3 horas antes que en Windows (FAT guarda la hora local): las fechas cerca
      de medianoche pueden verse del día antes.
      **El pendrive nuevo del Actualizador (4/12): `OTTER`, exFAT, 29,3 GB.** Era el instalador de
      CachyOS (etiqueta `COS_202611`): Matías lo formateó sabiendo que la laptop queda sin pendrive
      de rescate. En la laptop: `sfdisk` (MBR, una partición tipo 7) y `mkfs.exfat -L OTTER`; exFAT y
      no FAT para que las horas se vean bien en Linux y en Windows. **El primer intento de bajarle el
      build dio `HTTP 403: You must have the actions scope to download artifacts`**: el `gh` de la
      laptop tenía un token clásico pegado a mano el 3/12 (el login por navegador no abrió) al que le
      faltaban permisos. `gh` lo aceptó sin quejarse, y con él andaban clonar, pull y listar los
      builds. Se arregla con `gh auth login` por navegador; el script decía "¿se cortó internet?" y
      Matías lo corrió tres veces: ahora manda a `gh auth login`. (Las preguntas de `gh auth login`
      salen en este orden: GitHub.com, Login with a web browser, HTTPS, Yes.) **Con el permiso
      arreglado, la bajada se cortó a los 6 minutos** (`connection reset by peer` desde Azure), y
      `gh run download` no puede seguir: empezaba los 750 MB de cero. El script ahora baja con
      `curl` y sigue desde donde quedó (ver "Cómo trabajar en este repo").
      **El CI quedó en rojo el 4/12 (`fb5ad0c` y `42066bc`), y no era por el script:**
      `fastapi==0.142.2` trae `opentelemetry-api>=1.44` sin techo, la 1.46.0 (4/12, 17:20 UTC)
      cambió `_logs.get_logger` y **toda la API del celular contestaba 500** (6 pruebas en rojo en
      Linux y Windows). **La 1.46.1 (4/12, 21:25 UTC, después de esas corridas) lo arregló**:
      probado acá el 5/12, `test_api_celular_contrato.py` falla con 1.46.0 y pasa con 1.46.1 y con
      1.45.3. Ese rojo es viejo: una corrida nueva sale verde. **No se relanzó a propósito:** el job
      de los `.exe` armaría otro build del mismo código (con la 1.46.1 adentro) y, si la laptop no
      tiene el `3a93e40` bajado (ni a medias), el script se llevaría ese otro. El `3a93e40`, el que
      va al local, se compiló con la 1.45.3. **Sigue pendiente fijar `opentelemetry-api==1.45.3` en
      `requirements.txt`**, para que otra versión rota de una librería que nadie eligió no vuelva a
      frenar un build (el job de los `.exe` va después de las pruebas). Ya sin apuro, y no antes de
      que el pendrive `OTTER` tenga el build: `requirements.txt` es parte del build, así que con eso
      en `main` el script deja de aceptar el `3a93e40` y espera uno nuevo (otros 750 MB).
      **5/12:** falta que Matías diga si el script nuevo dejó el pendrive `OTTER` con las 8 en OK y
      "Pendrive expulsado" (ver "En curso", arriba).
- [x] **Actualizar la PC del local desde casa: HECHO el 13/12/2026 con el `3025818`, en verde**
      (ver su sección, arriba). Lo de abajo es como estaba antes. Con el build de `main` de hoy (lleva también los
      vencimientos), pasos 1 a 9 de `scripts/actualizar_por_ssh_PASOS.txt`: la llave una vez,
      `--solo-bajar`, renovar la vuelta atrás con el `3a93e40` del pendrive `OTTER` (después de
      `--solo-bajar`), y actualizar de noche. Si la primera falla, la vuelta atrás es el pendrive
      como siempre. Lo de abajo es el pedido original.
- [ ] **Mantenimiento y actualizaciones desde casa** (pedido de Matías, 5/12/2026). La base es el
      SSH de `otter_soporte` por Tailscale: si anda desde afuera, todo lo demás se arma sin viajar.
      En la visita del paso 7: cambiar la contraseña, probar desde la laptop **con datos móviles**,
      ver que la sesión sea de administrador (`whoami /groups` con `S-1-16-12288`) y que `scp`
      deje pasar un archivo. **HECHO el 12/12 (el modo sin ventana y el script de la laptop):** el
      Actualizador no tiene modo sin ventana (`apps/actualizador/main.py` es solo Tk, y por SSH no
      hay pantalla): hace falta uno que haga lo mismo que el botón e imprima la revisión final, y
      un script de la laptop que mande el build por SSH a la PC y lo corra, de noche y con la Caja
      cerrada. No hace falta que esté en el build de esta visita: cada build lleva su propio
      Actualizador. Ver la pantalla (RustDesk por Tailscale) es aparte: necesita el OK de Leo.
- [x] **La contraseña de `otter_soporte`**: HECHO, Matías la cambió (lo confirmó el 12/12/2026).
      Desde ahí, para actualizar va la llave (`--instalar-llave` la usa una sola vez). Lo de abajo
      es lo que pasó antes.
- [ ] **La contraseña de `otter_soporte` (el SSH del local): Matías no la recuerda** (4/12/2026,
      probando el SSH desde la laptop nueva). Sin ella no hay soporte remoto. Se cambia en la PC del
      local con `net user otter_soporte *` (quedó en el paso 7 de la guía de los depósitos): correr
      el blindaje o `soporte_remoto.ps1` otra vez **no la cambia** (el usuario ya existe y se deja
      como está). Lo que sí se vio: el `sshd` del local contesta por Tailscale (dio su huella). El
      primer intento dio `Connection reset` después del `yes`, probablemente por tardar: la PC corta
      a los 2 minutos sin loguearse (`LoginGraceTime`), y el `yes` llegó después de consultarlo acá.
      **Matías lo salteó por ahora** ("salteemos el paso del soporte remoto", 4/12): siguió con la
      guía de la laptop sin probar el SSH, y en el paso 7 quedó como opcional. No insistir.
- [ ] **Desplegar la revisión de precios del 1/12/2026** (ver la sección de arriba). Va en el mismo
      build que los depósitos: el Actualizador en el local (el Dueño Remoto calcula en el
      StockService; el celular en ApiCelular) y después la laptop de Leo (la vista previa con avisos
      está en el Panel). Contestar las 5 preguntas abiertas de esa sección. **Los productos que Leo
      ya ajustó con "costo" antes de esto quedaron con el % corrido** (21 % -> 21,91 %). **NO se
      arregla en Precios escribiendo el % de antes: baja la venta** ($ 4600 -> $ 4565,66; ver
      "Ofrecido y sin respuesta" en la sección de la revisión). Va con el script, o se deja así.
- [ ] **Desplegar los depósitos.** Paso a paso, con los comandos: `scripts/desplegar_depositos_PASOS.txt`
      (se le dio a Matías el 29/11/2026); la guía de fondo es `apps/movil_deposito/README.md`. En
      orden: (1) build completo y Actualizador en la PC del local, con la Caja y el Panel cerrados (crea las tablas
      al arrancar el servicio; la revisión final de siempre); (2) **las ACLs de Tailscale con
      `tag:galpon-deposito`** antes de sumar el celular (regla 5); (3) el PIN del empleado en la
      PC; (4) su celular: Tailscale con clave de un solo uso y el APK (`otter-deposito-apk`, o un
      tag `deposito-v1.0.0` para el Release); (5) la prueba de la sección 5 de la guía, **con datos
      móviles**; (6) la laptop de Leo con el Actualizador (pestaña Depósitos) y el APK de su app (la
      última versión). **Ninguna de las dos apps se probó todavía en un celular real.**
      - **Los APK salen firmados con la clave propia desde el 5/12/2026** (los 4 secrets
        `ANDROID_*`; la clave vive en `~/firma-otter` de la laptop de Matías, fuera del repo). Antes
        salían con una clave de prueba distinta en cada corrida, y la versión siguiente no se
        instalaba encima. Si la clave se pierde, pasa lo mismo: hay que desinstalar en cada celular.
      - **El empleado NO se invita como usuario de Tailscale**: un usuario es `autogroup:member` y
        la primera regla le da todo. Entra solo con la clave de un solo uso con su tag. (La guía
        de la app decía "o invitalo y etiquetalo": se corrigió el 29/11.) **El camino exacto de
        "Use an auth key" en la app de Android no se pudo confirmar en la documentación oficial**
        (tailscale.com no responde desde acá); la guía dice frenar si no aparece.
      - **Releases publicados el 5/12/2026:** `deposito-v1.0.0` (`otter-deposito.apk`, ya con
        "Consultar precios") y `movil-v2.2.0` (`panel-dueno.apk`), los dos sobre `2e67c88`. Una
        versión nueva lleva otro número en su `pubspec.yaml` y otro tag. **Los tags los sube Matías
        desde su laptop**: desde la sesión de
        Claude el push de un tag se corta (el proxy de git solo deja subir a `main`; probado el
        1/12/2026 con `deposito-v1.0.0` y `movil-v2.2.0`, no quedó ninguno).
      - **El `.zip` de los Artifacts "pide contraseña"** en el descompresor de Windows o del
        celular: no tiene ninguna, es el programa que no entiende cómo los arma GitHub. Se abre con
        `Expand-Archive` o con 7-Zip. Mejor todavía el Release: el `.apk` suelto, que se baja desde
        el navegador del celular sin iniciar sesión (el repo es público).
- [ ] **Desplegar la API del celular** (guía en `apps/movil_dueno/README.md`). La PC del local quedó
      instalada el 20/10/2026 (Actualizador con la casilla, PIN de Leo, watchdog); su revisión final
      dio NO en el firewall por el error de las reglas Block de arriba, ya arreglado. Falta: llevar
      esta versión (contrato 3: alta de productos y filtros, y los arreglos del Actualizador) con el
      Actualizador **con la Caja y el Panel cerrados**, la excepción de `C:\SistemaDual` en Avast, la
      prueba de reinicio, y el celular de Leo (invitarlo a Tailscale, `tag:galpon-celular`, el APK de
      la última versión y la prueba con datos móviles).
- [ ] **Sacar `backups\stock_2026-10-05.db` y `stock_2026-10-06.db` de la PC antes del 19/10** y
      compararlos en la laptop para ver si el ApiDueno viejo apagó umbrales 5/0 (ver arriba).
      **22/12: la del 5/10 apareció** en el pendrive sin etiqueta de Matías (el que se armó para
      la laptop de Leo, `1309-85AC`), suelta en la raíz. Linux la muestra del 4/10 21:48 (FAT, 3
      horas antes): es de las 0:48 del 5/10, **antes** del ApiDueno (21:40). Falta la del 6/10: puede
      estar en `Leo backups` de ese pendrive o en `~/pendrive_MANT001/respaldos_para_analizar`.
      Ese pendrive tenía también una carpeta `ApiDueno` (se le pidió borrarla, sin confirmar).
- [ ] Sumar `http://<pc>:8766/api/salud` a Semáforo Clientes (otro repo): sin eso, el segundo
      programa 24/7 solo lo mira el watchdog.
- [ ] Decisiones abiertas de la API del celular: un "conteo de inventario" absoluto desde el
      celular (hoy cada carga se descuenta sola con las ventas pendientes de los últimos 2 días),
      auditoría en la base, y la carrera de `_parar_servicio`/`_arrancar_servicio` del StockService
      en el Actualizador (sigue haciendo `remove` + `install`, que puede dar el error 1072; el
      reemplazo de la carpeta ahora reintenta mientras el servicio suelta el `.exe`).
      *Cerradas el 13/11/2026:* el redondeo del ajuste masivo (3000 + 10 % = 3300) y leer
      config.ini con `utf-8-sig`.
- [x] El botón "Probar" de Telegram (faltaba `telegram_bot` en `dueno_backend`) y las facturas PDF
      que leían "3.500" como 3,5. HECHO el 13/11/2026, junto con la factura con tabla que sumaba
      el stock dos veces.
- [x] **Desplegar la auditoría del 13 y 14/11/2026.** HECHO el 26 y 27/11/2026 en la PC del local y
      en la laptop de Leo (ver "Despliegue del 26 y 27/11", arriba). **Falta:** los pendrives de
      emergencia (pasos 13, 16 y 17 de `scripts/desplegar_auditoria_PASOS.txt`), y confirmar lo que
      no se reportó (revisión final, errores al aplicar, COLON SELECTO, los 11 compartidos).
- [ ] **Cargar a mano los códigos que quedaron sin resolver el 27/11** (ITAMARATY y los "ya lo
      tomó otra fila", ver arriba). Lo hace Leo con `docs/guia_leo_productos_y_filtros.md`. Y
      decidir si se hace el arreglo de `planificar()` para que no vuelva a pasar.
- [x] **La Caja más legible**: el código y el precio en azul (16/11), la letra grande con el total que
      ya no sale cortado (20/11), y el precio por unidad en 15 y negrita con el subtotal en 18 (23/11).
      Está en la PC del local, copiada a mano, y Matías confirmó el 26/11 que anda bien. La Caja del
      pendrive de emergencia lo recibe con el build completo (paso 16 de la guía).
- [ ] **ARCA, encontrado leyendo el código y SIN PROBAR** (no se toca hasta tener Homologación):
      la Factura B se arma con `ImpIVA` en 0 y sin el detalle de alícuotas (para un Responsable
      Inscripto ARCA la rechaza; la C está bien); falta `CondicionIVAReceptorId` (RG 5616); la
      fecha del comprobante es la de la VENTA, y ARCA rechaza más de 5 días de diferencia al
      reintentar tarde; el candado de facturación es por proceso (la Caja y el Panel son dos); y
      si ARCA autoriza pero la respuesta no llega, la venta queda "sin facturar" y reintentar
      emite otra (habría que consultar el comprobante antes).
- [ ] **La conciliación de PRECIOS del USB del Dueño no es confiable.** Compara `actualizado_en`,
      que lo pisa cualquier movimiento de stock (también cada venta en el Maestro): un pendrive con
      el catálogo viejo en el que se movió stock puede figurar "más reciente" y pisar un precio
      nuevo del Maestro, y un cambio de precio hecho en el USB después de su primera exportación no
      viaja. El resumen previo muestra cada conflicto y quién gana: leerlo. Arreglarlo de verdad
      pide una fecha propia del precio.
- [ ] **`tickets\` crece sin tope.** Sin impresora configurada cada venta deja un `.txt`. No es un
      problema hoy, pero en un año son decenas de miles de archivos: cuando se configure la POS-58,
      o antes, borrar los de más de N días desde el servicio.
- [ ] **`test_config_atomico.py` falla en Windows cuando la máquina está cargada** (11/11/2026, en
      la laptop de Matías: sobrevivieron 159 y 157 de 160 claves, en dos corridas seguidas). **No
      es un flake**: `_candado_config` espera 2 s por el candado entre procesos y, si no lo
      consigue, guarda igual sin candado — a propósito, por la regla 6. El propio comentario del
      código ya lo medía ("con la PC cargada se les agotaban los 2 s y guardaban sin candado,
      perdiendo claves"). En Linux pasa siempre; en Windows depende de la carga. El riesgo en el
      local es bajo (el test fuerza 4 procesos x 40 guardados, y ahí el config.ini se escribe
      cuando el dueño cambia algo), pero **la prueba no puede quedar en rojo para siempre**: o se
      hace que al perder el candado se reintente la operación entera, o el test deja de exigir las
      160 bajo carga y mide lo que de verdad importa. Decisión pendiente, es código de la API del
      celular.
- [x] **Correr `scripts/blindar_local.ps1` en la PC del local.** HECHO el 9/9/2026: las 7 filas
      en SI (servicio en Automatic, watchdog Ready, Tailscale unattended por CLI, servicio
      corriendo, puerto 8765 respondiendo). Encontró el servicio parado por tercera vez y lo
      levantó. **La prueba final también está hecha y PASÓ** (9/9/2026): se reinició la PC, se
      dejó en la pantalla de bloqueo SIN iniciar sesión, y desde el celular `/health` contestó
      `{"ok": false, "error": "token inválido"}` — que rechace el token es la prueba de que está
      vivo, porque el navegador no lo manda. Queda confirmado en producción que el servicio
      arranca solo con Windows y que Tailscale sigue conectado sin sesión iniciada.
      **Reiniciar es mejor prueba que cerrar sesión**: prueba las dos cosas de una.
- [x] **Desplegar el carrito que baja solo + copiar el código de un producto.** HECHO el
      15/9/2026 en la PC del local, con el `OtterActualizador` corrido como administrador.
      **Matías reportó la revisión final entera en SI** (servicio en Automatic, servicio corriendo,
      puerto contestando, antivirus excluido, respaldo al día). La lista de precios ya se había
      importado unos días antes.
- [x] **Actualizar `DuenoRemoto` en la laptop de Leo.** HECHO el 21/9/2026, junto con la PC del
      local. Leo ya tiene el `Ctrl+C` para copiar códigos.
- [ ] **Hacer el inventario físico, en serio.** El log del servicio está lleno de
      `StockInsuficienteError: disponible 0, se pidió descontar 1`: el catálogo entró con stock 0,
      así que **ninguna venta descuenta stock**. La plata se cobra bien (sale de `self.carrito` y
      `cerrar_ticket` graba la venta), pero el control de stock no está funcionando en la práctica
      y las alertas de Telegram nunca van a servir. Es el pendiente que hace que media mitad del
      sistema no rinda.
- [x] **Que el USB de Mantenimiento no asuma "Maestro" por descarte.** HECHO el 13/11/2026: la
      carpeta del Dueño Remoto se reconoce y no se le toca nada (`tipo_de_instalacion` devuelve
      `DUENO_REMOTO` / `DESCONOCIDA`, y el informe dice por qué).
- [ ] **Desplegar la reimportación de la lista de precios.** APLICADA en la PC del local el
      11/11/2026 (ver "Dónde quedó el trabajo"). Falta actualizar la laptop de Leo, y los 99 sin
      resolver: los ~86 códigos agregados a un producto se crean solos con el despliegue de la
      auditoría (pasos 7 a 10 de la guía), y los 12 códigos compartidos se corrigen a mano (paso 11).
- [ ] **Rotar los dos tokens del cliente**: el de `[remoto]` y el del bot de Telegram quedaron
      visibles en una captura de pantalla mandada por chat. El de Telegram se revoca con `/revoke`
      en @BotFather; el de `[remoto]` se cambia en `C:\SistemaDual\config.ini`, se reinicia el
      servicio **y hay que cargar el nuevo también en la laptop de Leo** (si no, se queda sin
      panel). Hacerlo cuando estén las dos máquinas a mano.
- [ ] Probar el circuito de emergencia de punta a punta desde pendrives de verdad: vender offline
      → "Preparar sincronización" → conciliar en el Maestro con `Ctrl+Shift+M`. **El 13/11/2026 se
      probó por código por primera vez** (`tests/test_emergencia_conciliacion.py`: tres bases, se
      vende, se exporta y se concilia) y aparecieron tres fallas, ya arregladas: ventas que no
      llegaban, stock duplicado y producto nuevo contado dos veces. El 14/11 apareció la cuarta:
      con el servicio de stock corriendo (como está siempre en el local), el stock de lo vendido
      en la emergencia bajaba dos veces (`tests/test_servicio_stock.py`). Falta la prueba con los
      pendrives físicos, regrabados con esta versión, **y con stock cargado**: con el catálogo en
      0, ni el pendrive ni el Maestro descuentan nada y esto no se ve.
- [ ] Configurar la impresora térmica POS-58 en la PC del local.
- [ ] Escribir las ACLs de Tailscale antes de sumar un segundo cliente.
- [x] Cargar el token y el chat_id del bot de Telegram del cliente. HECHO — y en cuanto se
      empezó a usar apareció el bug del umbral que no se podía apagar (ver arriba).
- [x] **Actualizar la PC del local con el arreglo del umbral.** HECHO el 21/9/2026. **Matías
      reportó que quedó todo bien**: el cooldown mudado a su tabla, los botones nuevos de alertas
      andando y el bot de Telegram de vuelta en funcionamiento.
      **Quedó sin contar cuántos umbrales propios había de verdad en la base del cliente.** Se
      venía diciendo "2529" por deducción y nunca se verificó — el número real lo muestra el
      título de la lista de umbrales propios en el Panel. Si alguna vez vuelven alertas que nadie
      configuró, mirar ahí primero.
- [x] **Recompilar y actualizar la PC del local con el respaldo diario y el cartel de arranque.**
      HECHO el 10/9/2026. Se compiló en la laptop de Matías con Python 3.12.10 (tenía 3.14
      instalada; se puso 3.12 al lado con `py -3.12`), se pasó `dist\` por pendrive y se corrió el
      `OtterActualizador` en el local. Confirmado en la máquina real:
      `C:\SistemaDual\backups\stock_2026-09-10.db` (2,7 MB) y en el log
      `[RESPALDO] Copia diaria OK`. **No hace falta esperar 24 hs para verificarlo**: el respaldo
      se intenta apenas arranca el servicio, así que la copia aparece a los segundos.
- [ ] **Decidir dónde va una copia FUERA de la PC.** Las copias diarias protegen contra la base
      dañada, un borrado o un bug, pero **están en el mismo disco**: no cubren que el disco muera
      ni que se roben la máquina. Las dos opciones sensatas son un pendrive que quede puesto
      siempre, o copiar a la PC de Matías por Tailscale. Es una decisión, no código.
- [ ] **Nadie se entera de nada.** Telegram solo avisa umbrales de stock (`revisar_umbrales_y_alertar`)
      y encima está sin configurar. No hay ningún aviso de "el servicio se cayó", "hace 3 días que
      no hay copia" ni "el disco está lleno": todo queda escrito en logs que nadie lee. La app
      Semáforo Clientes tapa una parte, pero solo mientras Matías la mire. Cuando esté el token de
      Telegram, lo barato es mandar por ahí lo que hoy va al `watchdog.log`.
- [x] **Excluir `C:\SistemaDual` del antivirus.** Ya no es un paso a mano: lo hace la revisión
      final del `OtterActualizador` (y lo confirma releyendo la lista de exclusiones). Reportado en
      SI el 15/9/2026.
- [x] Traer al repo un test que arme el carrito, agregue una línea y lea `celda.get()` de cada
      columna (no solo el dato en `self.carrito`) — el bug del carrito en blanco pasó screening
      precisamente porque ningún test anterior releía el texto real dibujado en pantalla.
      Hecho: `tests/test_usb_caja.py` (y ocho pruebas más, ver `tests/README.md`).

**ARCA (facturación electrónica):**
- [ ] El cliente **ya tiene un certificado real** de su sistema viejo en `c:\mmarket\feafip\`
      (`certificado.crt` + `clave.key`). Recuperarlos.
- [ ] Probar contra **Homologación** antes de tocar Producción.
- [ ] Confirmar las URLs actuales de WSAA/WSFEv1 en el portal de ARCA (vienen migrando de
      `afip.gov.ar` a `arca.gob.ar`).

**Catálogo:**
- [ ] Se extrajo el catálogo real del POS viejo (Visual FoxPro, `.DBF` leídos con `dbfread`; los
      archivos están en `github.com/MatiasPiti/proyect`) y se entregó
      `Lista_Precios_El_Galpon.xlsx` — **4587 productos**, con stock y proveedor en blanco a
      pedido de Matías.
- [ ] Quedaron **8 productos afuera por colisión de código**: cargarlos a mano.
- [ ] Hacer el inventario físico: el catálogo entra con stock 0.

## Las herramientas de Matías (consola RG35XX-DS y celular)

Dejaron de estar postergadas: la RG35XX-DS **corre Android 14**, así que son apps Android normales
y andan igual en el celular. **Viven en repos propios, uno por app** — no en este repo, que es el
del sistema del cliente. Matías las pidió así: separadas y ordenadas.

| App | Repo | Para qué |
|---|---|---|
| **Semáforo Clientes** | `MatiasPiti/semaforo-clientes` | Lista de clientes; para cada uno consulta `GET /health` de su `remote_api` cada 20s. Verde = OK, amarillo = PC viva con el servicio caído, violeta = token mal, rojo = sin respuesta. |
| **Chuleta Otter** | `MatiasPiti/chuletas_diagnosticos` | Ocho secciones de diagnóstico, **offline**. Sin permiso de INTERNET a propósito: es la garantía de que funciona con la red caída. El contenido está todo en `Chuleta.kt`. |
| **Ventas Otter** | `MatiasPiti/dashboard-ventas` | Total vendido hoy, más vendidos, y stock ≤ 5. Usa `reports.resumen_dashboard` y `products.listar_stock`, que **ya estaban en la allowlist**: se instala y anda, sin recompilar nada en el local. El stock va en un botón aparte porque trae el catálogo entero (4587 productos). |
| **Precios Otter** | `MatiasPiti/calculadora-precios` | La cadena Costo S/IVA → Precio Costo → % Ganancia → Precio Final, **offline**. `Precios.kt` es un port de `pos_core/precios.py`, **verificado contra el original con 1037 casos al azar, cero diferencias**. |
| **Presupuestos Otter** | `MatiasPiti/presupuestos-otter` | Cotizar un cliente nuevo, **offline**. Ver abajo: es la única que toca el negocio de Matías, no el del cliente. |

**Se compilan sin PC.** Ninguna necesita Android Studio: cada repo tiene
`.github/workflows/apk.yml`, que en cada push a `main` compila el APK en los servidores de GitHub
y lo publica como *release*. Desde el navegador del celular se toca el `.apk` y se instala (hay
que permitir "apps de origen desconocido"). Es un APK de debug: uso propio, no Play Store.

Los datos de cada cliente (IP de Tailscale, puerto, token) se cargan a mano en la app, en el
dispositivo. No están en ningún repo. **Costo asumido de tenerlas separadas: al rotar un token
hay que cargarlo en cada app que lo use** (hoy el semáforo y el dashboard), además de la laptop
de Leo. Matías eligió repos y APKs separadas a propósito, para tener todo seccionado.

**Ninguna se probó todavía contra el local real** — compilan y el APK sale solo, pero el primer
contacto con la API lo hace Matías. La excepción es Precios Otter, que no habla con nadie y sí
está verificada: ver abajo.

**Cómo se verificó Precios Otter, y por qué se puede hacer de nuevo.** Desde este entorno
`dl.google.com` está bloqueado (por eso no se puede compilar un APK acá), pero **Maven Central y
el portal de plugins de Gradle sí responden**: alcanza para compilar y correr Kotlin puro en la
JVM. Como el cálculo de precios no tiene nada de Android, se compiló y se corrió contra
`pos_core/precios.py` con casos al azar comparando los cuatro números — 428 de lectura de números
tecleados (`1.500,50`, `$ 2.499,00`, `.500`, basura) y 609 de la cadena completa con los borde
(margen −100, costos en cero, todo vacío). Cero diferencias, redondeo incluido. La verificación
vive en `verificacion/` de ese repo y **compila el mismo archivo que usa la app**, no una copia,
así que no puede haber deriva. Se le metió un bug a propósito para confirmar que tiene dientes:
agarró el caso caro, `761.917` leído como 761,92.

**El criterio, para la próxima app:** si una parte de la lógica se puede escribir sin dependencias
de Android, conviene separarla así — se verifica de verdad en vez de compilarse a ciegas. Se
aplicó también en Presupuestos Otter.

### Cuánto cobra Matías por el sistema (para Presupuestos Otter)

Esto es el negocio de Matías, no el del cliente, y **es dato suyo**: si cambia, cambia acá y en la
app (los precios son editables adentro de la app y quedan guardados).

- **Instalación: la suma de las partes que el cliente pida.** El sistema completo —el que se le
  instaló a El Galpón Del Nono— son **USD 800**.
- **Abono mensual: USD 95, para todos, obligatorio.** Cubre mantenimiento, soporte y
  actualizaciones personalizadas.
- El reparto por módulo que trae la app de fábrica suma exactamente esos 800 y **lo propuso
  Claude, no Matías**: 350 el núcleo (Caja + Panel), 90 el servicio de stock + Telegram, 90 el
  Dueño Remoto, 80 los USBs, 120 ARCA y 70 la migración del catálogo. Es un punto de partida para
  editar, no un precio acordado.
- Se cotiza **en USD y en pesos**. La cotización del dólar se carga a mano —nunca desde una API,
  que puede romperse o quedar bloqueada— y la app avisa cuando la última tiene más de una semana.

La pantalla del cliente describe cada parte **por lo que le resuelve al negocio**, no por cómo se
llama el ejecutable ("seguís vendiendo desde un pendrive si la computadora falla", no
"`USB_Caja`"), y va rotada 180° para leerla desde el otro lado del mostrador. Si el aparato expone
una segunda pantalla (la de arriba de la RG35XX-DS) el resumen va ahí; **eso no se pudo probar**,
así que si no la encuentra usa la pantalla completa y un toque da vuelta el resumen.

### Evaluado y postergado: la app de góndola

Escanear un código de barras con la cámara para ver y cambiar precios caminando el local. Es la
idea original de Matías (venía de querer un lector en la consola). **Matías la postergó**, pero el
análisis ya está hecho:

- Sale **sin tocar la PC del cliente**: `precios.buscar_para_precios` y `precios.actualizar_precios`
  ya están en la allowlist.
- **Solo celular, no la RG:** la consola no tiene cámara.
- **Escribe en la base real del negocio**, así que la confirmación tiene que mostrar el nombre del
  producto en grande y el precio de antes y después: un escaneo equivocado más un precio mal
  tecleado cambia lo que cobra la caja al instante.
- **`actualizar_precios` no registra quién cambió el precio** — solo pisa `actualizado_en`. Con el
  Panel del Dueño alcanzaba (una PC, en el local); con un celular en el bolsillo, ya no tanto.
  Arreglarlo implica tocar el sistema del cliente y recompilar: es una decisión aparte.

**Lo que NO se puede hacer, y por qué** (evaluado, descartado): una app en la RG conectada **por
USB** que repare la PC sola. Cuando se conecta la RG a la PC, Windows es el *host* y la RG el
*dispositivo*: en esa dirección Android no puede ejecutar nada en Windows. Las vueltas posibles
son hacerse pasar por un teclado USB (escribe a ciegas, no puede leer la respuesta, así que no hay
"comprueba y rehace") o compartir red por USB, que es lo mismo que ya da Tailscale. Y hay una
trampa de fondo: **la API remota vive adentro del `StockService`, así que si lo que se cayó es el
servicio, ninguna app puede pedirle que se arranque a sí mismo.** Por eso el watchdog corre en la
PC y no en la consola. Si algún día se hace un "arreglar desde la app", va con reglas fijas y
lista blanca de acciones, nunca con un modelo decidiendo solo: un agente con permiso para ejecutar
cosas en la PC de la caja es exactamente lo que puede dejar el negocio cerrado a las 8 de la
mañana.

**Postergado (evaluado, no decidido):** hacer opcional el control de stock (toggle
`[general] control_stock` en `config.ini`) para clientes que no quieren cargarlo (compran sin
factura, no restan por rotura/vencimiento). Sin ese servicio no hay alertas de Telegram — eso ya
se aceptó como consecuencia obvia. Recomendación cuando se retome: modificar el sistema actual en
vez de bifurcarlo, un solo punto de control en `sales.cerrar_ticket()` + ocultar pestañas, con
regresión completa antes de tocar producción.

## Cómo probar

Las pruebas viven en `tests/` (scripts sueltos, sin framework: cada uno termina con código 0 si
pasó). Detalle de qué cuida cada una en `tests/README.md`.

```bash
python3.12 -m venv venv && venv/bin/pip install -r requirements.txt
xvfb-run -a venv/bin/python tests/correr_todos.py   # las apps son Tkinter, necesitan display
xvfb-run -a venv/bin/python tests/test_usb_caja.py  # una sola, con su salida completa
```

En Linux hace falta `python3-tk` instalado en el sistema y crear el venv con
`--system-site-packages` (o el venv queda sin `tkinter` y no abre ninguna app).

Las apps se pueden instanciar directo (`AppCaja()`, `AppDueno(backend=...)`) y manejar con
`app.update()`; para probar la API remota se levanta con `remote_api.iniciar_servidor(...)` en un
puerto libre. Los `messagebox` se reemplazan por stubs para que no bloqueen. Para crear un
producto de prueba sin pelearse con el esquema de `Productos`, usar
`pos_core.products.crear_producto(codigo=..., nombre=..., precio_venta=..., stock_inicial=...,
usuario=...)` en vez de un `INSERT` a mano (tiene columnas `NOT NULL` como `uuid_unico` que ese
helper completa solo). Para aislar la base, `pos_core.paths.set_base_override(ruta_temporal)`
antes de `pos_core.db.preparar_base()`.

**Al agregar una prueba, que mire lo que se ve, no solo lo que se guardó**: ya hubo un bug (el
carrito en blanco) que un test de "¿se agregó al `self.carrito`?" no hubiera agarrado — hacía
falta releer el texto real dibujado en pantalla con `celda.get()`.

**Para medir en Linux lo que se ve en Windows** (dónde cae un botón, cuántas líneas entran): la Caja
usa Segoe UI, que en Linux no está, y Tk cae a otra letra con otras medidas. **Selawik** (de
Microsoft, licencia OFL) tiene las mismas medidas que Segoe UI y viene en el paquete npm
`@reductoai/portable-fonts`: `npm pack` en una carpeta aparte, copiar `files/Selawik-*.ttf` a
`~/.local/share/fonts`, un alias en `~/.config/fontconfig/fonts.conf` (`<alias binding="same">
<family>Segoe UI</family><prefer><family>Selawik</family></prefer></alias>`), `fc-cache -f`, y
`xvfb-run -s "-screen 0 1366x768x24 -dpi 96"`. Así se midió el cartel del 1/12/2026. Las pruebas
no lo necesitan: miden contra la pantalla que simulan, con la letra que haya.

**Las apps del celular también se prueban acá** (no hace falta esperar al CI). El SDK de Flutter se
baja de `storage.googleapis.com` (el `dl.google.com` del SDK de Android está bloqueado: el APK solo
lo compila el CI). Misma versión que el CI:

```bash
cd /tmp && curl -sO https://storage.googleapis.com/flutter_infra_release/releases/stable/linux/flutter_linux_3.47.6-stable.tar.xz
tar -xf flutter_linux_3.47.6-stable.tar.xz && export PATH=/tmp/flutter/bin:$PATH
git config --global --add safe.directory /tmp/flutter
for app in movil_comun movil_dueno movil_deposito; do (cd apps/$app && flutter pub get && flutter analyze); done
(cd apps/movil_dueno && flutter test) && (cd apps/movil_deposito && flutter test)
```

## Cómo trabajar en este repo

- **El repo es PÚBLICO** (`MatiasPiti/1`, verificado el 29/11/2026). Nada real del cliente entra
  nunca: ni token, ni IP de Tailscale, ni PIN, ni la clave de firma de los APK (se crea fuera de
  la carpeta del repo). Por lo mismo, un Release se baja desde cualquier celular sin iniciar sesión.
- **La rama por defecto del repo en GitHub es la vieja (`claude/dual-pos-portable-emergency-dvt5ym`),
  no `main`** (visto el 4/12/2026). Un `git clone` sin `-b main` cae ahí: le pasó a la laptop nueva
  (`git pull origin main` frenó gracias a `pull.ff only`, que evitó un merge, y el script del
  pendrive no existía). Además Actions muestra el workflow con el nombre que tiene en esa rama
  ("Panel Dueño", no "Otter (pruebas + app del celular)") y "Run workflow" ofrece esa rama primero.
  La guía de la laptop clona con `-b main`. Matías aceptó pasar la rama por defecto a `main`, pero
  **desde la sesión de Claude no se puede** (el proxy contesta "Repository settings writes are not
  permitted", aunque el token diga admin): lo hace él, en GitHub → Settings → General → Default
  branch. Se le dieron los pasos el 4/12 y la web contestó **"Could not change default branch"**,
  sin que haya nada visible que lo trabe (sin rulesets, ninguna rama protegida, sin Pages, `main`
  existe, el repo es personal). Se le dijo que probara una vez más y, si no, dejarlo: con el clon en
  `main` y la guía con `-b main` no hace falta. Confirmar con `gh api repos/MatiasPiti/1 --jq
  .default_branch`.
- Commits y explicaciones **en español**, describiendo el problema real del negocio, no la
  mecánica del código ("quitar un artículo suelto borraba todos los artículos sueltos", no
  "refactor de la lista del carrito").
- Los comentarios en el código explican **por qué**, sobre todo cuando algo parece raro pero
  tiene un motivo (ver `build_all.bat` y el `--noconsole`).
- Matías prefiere respuestas **cortas y concretas**. Cuando pide un resumen de lo hecho, que sea
  breve de verdad.
- Matías despliega él mismo, guiado paso a paso por consola: en su laptop **Linux (CachyOS, la
  consola es fish)** y en las PCs del local y de Leo (Windows, PowerShell). No tiene acceso de shell
  a este repo desde su lado salvo `git`. Cuando haga falta un comando, dárselo completo y copiable,
  no en pasos sueltos para armar. **En la laptop, que ande en fish**: de a una línea, sin
  `if ...; then`, `for ...; do`, heredocs ni `$?` (lo que necesite bash va adentro de un script).
- **Los `.exe` los compila GitHub desde el 3/12/2026**: la laptop nueva de Matías es Linux y
  PyInstaller solo arma programas para el sistema donde corre. El job `exe-windows` ("Los .exe para
  el local (Windows)") de `.github/workflows/panel-dueno.yml` corre `build\build_all.bat` en
  `windows-latest`, **solo de `main` y solo si pasaron las pruebas en Linux y en Windows**; falla si
  falta un `.exe`, si ApiCelular no pasó su autoprueba o si quedó un dato de prueba en `dist\`
  (regla 3), y sube `dist\` como artefacto `otter-windows-<commit>` (dura 14 días; "Run workflow" lo
  rehace) con un `BUILD.txt` (commit, fecha, Python, PyInstaller). Matías lo pasa al pendrive con
  **`scripts/pasar_build_al_pendrive.sh`** (las 8 carpetas del Actualizador; una app suelta por
  nombre; `--emergencia USB_Caja|USB_Dueno` para un pendrive de emergencia): elige el build cuyo
  código es el de `main` hoy (un commit que solo toca documentos o guías `.txt` de `scripts/` usa el
  anterior: no disparan build), lo baja a `~/otter_builds`, verifica el commit de
  `BUILD.txt`, copia cada carpeta a `<app>.copiando` y la renombra al final (una copia cortada no
  deja una app a medias con su nombre de siempre), y expulsa el pendrive. Sus rutas del build son
  las del `paths` del workflow (`!scripts/**.txt` allá es `:(exclude)scripts/*.txt` acá): si cambia
  una, cambiar la otra. La única diferencia: el script saltea también a sí mismo, su prueba,
  `tests/README.md`, **las apps del celular (`apps/movil_*`, desde el 5/12/2026)** y lo de actualizar
  por SSH (`actualizar_por_ssh.sh`, `otter_remoto.ps1` y su prueba, 12/12/2026) y el examen de la voz
  (`examen_voz.py` y su prueba, 31/12/2026), que no cambian ningún `.exe` (el workflow sí corre con ellos, para probarlos y armar los APK). Así, un arreglo del
  script o de una app del celular no obliga a bajar otros 750 MB: si hay varios builds del mismo
  código, usa el ya bajado. **Ojo: lo que cuenta es el script de la laptop**: con uno anterior al
  5/12, un cambio de la app del depósito en `main` le pide el build nuevo; `git pull` antes. **La vuelta atrás, sin otra computadora** (el Actualizador borra
  `<app>.anterior` cuando termina bien, así que en el local no queda nada): `--guardar` copia a
  `~/otter_builds/guardado` las 8 apps del pendrive sin tocarlo (con `GUARDADO.txt`: la fecha de cada
  `.exe`) y nunca pisa uno ya guardado; `--build <carpeta>` copia ese build en vez del de GitHub.
  Si una app no se puede leer, `--guardar` guarda el resto y anota lo que falta, y `--guardar
  --desde <carpeta>` le agrega solo eso (nunca el `config.ini` ni la base); `--build` no usa una
  vuelta atrás incompleta, porque el Actualizador necesita la Caja, el Panel y el servicio juntos.
  La excepción son las herramientas, que no se instalan en el local: sin el Actualizador, `--build`
  deja el del pendrive; sin el USB de Mantenimiento, saca el del pendrive (el del build nuevo
  repararía el local con la versión nueva). `--build` mira las carpetas que hay, no `GUARDADO.txt`
  (a mano se le puede sacar algo), y a una vuelta atrás ya guardada `--guardar` no le agrega
  herramientas salvo nombradas (las del pendrive pueden ser de otro build).
  Y un `.exe` idéntico al de un build bajado de GitHub no entra nunca en la vuelta atrás (es el
  build nuevo: `--guardar` sobre el pendrive ya actualizado, o las apps sacadas del local después
  del Actualizador).
  Lo guardado se renueva a mano (`rm -r` + `--guardar`) cuando un build ya anduvo en el local, antes
  de copiar el siguiente. Si GitHub no deja bajar el build por permisos (un `gh` con un token pegado
  a mano: lista los builds pero no los baja), frena y manda a `gh auth login` por navegador en vez
  de a reintentar. **La bajada sigue desde donde quedó** (4/12/2026: se cortó a los 6 minutos y
  `gh run download` empezaba de cero): pide a la API el link firmado del zip (vence enseguida: uno
  por intento), lo baja con `curl -C -` a `~/otter_builds/<commit>-<id>.zip`, reintenta mientras
  avance, y si no avanza frena dejando lo bajado: la vez siguiente sigue con ese mismo build aunque
  GitHub haya compilado otro del mismo código. Al final compara el zip con la huella sha256 que da
  GitHub (`digest`) y lo descomprime con Python, con la hora del build en cada archivo. Lo cuida `tests/test_build_al_pendrive.py`. **Desde la sesión de Claude no
  se puede bajar el artefacto** (el proxy no deja salir a `*.blob.core.windows.net`): el script se
  probó contra pendrives simulados, y contra el artefacto real la primera vez es la de Matías.
  Guía de la laptop, con las equivalencias de los
  comandos de Windows de las guías viejas: `scripts/laptop_nueva_PASOS.txt`. **Sin confirmar todavía
  que el primer build de GitHub ande en el local** (lleva las librerías más nuevas que permite
  `requirements.txt`, probadas por el CI; la laptop vieja compilaba con las suyas).
- `build_all.bat` es lo que corre el CI. Anda en cualquier Windows, pero no hay una laptop con
  Windows para eso: no es un camino de despliegue. Compila con `venv\Scripts\python.exe` si
  existe (en una laptop recién instalada, el `python` del PATH es otro Python o el atajo de la Store)
  y **frena antes de compilar** si ese Python no tiene PyInstaller o no es AMD64: un Python ARM
  (laptop Snapdragon) arma `.exe` que en el local no abren. Lo cuida `tests/test_despliegue_celular.py`.
