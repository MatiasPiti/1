-- =====================================================================
-- SISTEMA DUAL DE CAJA Y STOCK - ESQUEMA MAESTRO
-- Compatible con: Maestro (PC fija), USB_Caja, USB_Dueño
-- Motor: SQLite3
-- =====================================================================

PRAGMA journal_mode = WAL;      -- lectura concurrente con escritura en curso
PRAGMA synchronous = FULL;      -- prioridad: cero pérdida de datos ante corte de luz/USB
PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- Productos
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Productos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid_unico      TEXT UNIQUE NOT NULL,      -- clave estable entre DBs (maestro/USBs)
    codigo          TEXT UNIQUE NOT NULL,      -- código de barras / EAN, clave natural
    nombre          TEXT NOT NULL,
    precio_venta    REAL NOT NULL DEFAULT 0,
    precio_compra   REAL NOT NULL DEFAULT 0,
    stock           INTEGER NOT NULL DEFAULT 0,
    stock_minimo    INTEGER NOT NULL DEFAULT 0,   -- umbral stoploss
    stock_maximo    INTEGER NOT NULL DEFAULT 0,   -- umbral sobre-stock (0 = sin límite)
    proveedor       TEXT,
    marca           TEXT,
    categoria       TEXT,                          -- "Rubro" en la pantalla de precios
    subrubro        TEXT,                          -- subdivisión del rubro (opcional)
    costo_sin_iva   REAL NOT NULL DEFAULT 0,       -- costo neto; precio_compra es el mismo con IVA
    margen_ganancia REAL NOT NULL DEFAULT 0,       -- % sobre precio_compra que da precio_venta
    activo          INTEGER NOT NULL DEFAULT 1,
    creado_en       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%f', 'now', 'localtime')),
    actualizado_en  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%f', 'now', 'localtime')),
    version         INTEGER NOT NULL DEFAULT 1,     -- versionado optimista (evita carreras de escritura)
    origen          TEXT NOT NULL DEFAULT 'MAESTRO' CHECK (origen IN ('MAESTRO','USB_CAJA','USB_DUENO')),
    sincronizado    INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_productos_codigo ON Productos(codigo);
CREATE INDEX IF NOT EXISTS idx_productos_nombre ON Productos(nombre);

-- ---------------------------------------------------------------------
-- Usuarios (cajeros / dueño / dev)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Usuarios (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre      TEXT UNIQUE NOT NULL,
    pin_hash    TEXT NOT NULL,
    rol         TEXT NOT NULL CHECK (rol IN ('CAJERO','DUEÑO','DEV')),
    activo      INTEGER NOT NULL DEFAULT 1
);

-- ---------------------------------------------------------------------
-- Ventas (cabecera de ticket)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Ventas (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid_unico      TEXT UNIQUE NOT NULL,      -- generado en el momento del cobro (UUID4)
    fecha_hora      TEXT NOT NULL,             -- hora ORIGINAL del cobro (no la de importación)
    total           REAL NOT NULL,
    metodo_pago     TEXT NOT NULL CHECK (metodo_pago IN ('EFECTIVO','TARJETA','TRANSFERENCIA','MIXTO')),
    usuario         TEXT NOT NULL,             -- quién cobró
    origen          TEXT NOT NULL DEFAULT 'MAESTRO' CHECK (origen IN ('MAESTRO','USB_CAJA')),
    anulada         INTEGER NOT NULL DEFAULT 0,
    sincronizado    INTEGER NOT NULL DEFAULT 1,
    importado_en    TEXT,  -- NULL si nació en esta DB; fecha real de conciliación si vino de un USB
    facturada           INTEGER NOT NULL DEFAULT 0,   -- 1 = tiene CAE de ARCA asociado
    tipo_comprobante     TEXT,     -- 'B' | 'C', según lo configurado al momento de facturar
    numero_comprobante   INTEGER,  -- número correlativo dentro del punto de venta/tipo
    cae                  TEXT,     -- Código de Autorización Electrónico que devuelve ARCA
    cae_vencimiento       TEXT,    -- 'YYYY-MM-DD', vencimiento del CAE
    arca_error            TEXT     -- motivo si se intentó facturar y ARCA lo rechazó (auditoría)
);
CREATE INDEX IF NOT EXISTS idx_ventas_fecha ON Ventas(fecha_hora);

-- ---------------------------------------------------------------------
-- Detalle_Ventas (líneas de producto por ticket)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Detalle_Ventas (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    venta_uuid          TEXT NOT NULL REFERENCES Ventas(uuid_unico) ON DELETE CASCADE,
    producto_codigo     TEXT NOT NULL,   -- clave natural: sobrevive a IDs distintos entre DBs
    producto_nombre     TEXT NOT NULL,   -- snapshot histórico (el nombre pudo cambiar después)
    cantidad            INTEGER NOT NULL,
    precio_unitario     REAL NOT NULL,   -- snapshot histórico del precio al momento de vender
    subtotal            REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_detalle_venta_uuid ON Detalle_Ventas(venta_uuid);

-- ---------------------------------------------------------------------
-- Movimientos_Stock (auditoría completa de todo cambio de stock)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Movimientos_Stock (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid_unico          TEXT UNIQUE NOT NULL,
    producto_codigo     TEXT NOT NULL,      -- clave natural (no id, ver sección de conciliación)
    tipo                TEXT NOT NULL CHECK (tipo IN (
                            'ENTRADA_MANUAL','ENTRADA_PDF','ENTRADA_EXCEL',
                            'SALIDA_MANUAL','SALIDA_VENTA','AJUSTE_BULK')),
    cantidad            INTEGER NOT NULL,       -- siempre positivo; el signo lo da 'tipo'
    stock_resultante    INTEGER NOT NULL,       -- stock luego de aplicar el movimiento (auditoría)
    motivo              TEXT,
    ticket_uuid         TEXT,                   -- FK lógica a Ventas.uuid_unico si tipo=SALIDA_VENTA
    usuario             TEXT NOT NULL,
    origen              TEXT NOT NULL DEFAULT 'MAESTRO' CHECK (origen IN ('MAESTRO','USB_CAJA','USB_DUENO')),
    fecha_hora          TEXT NOT NULL,
    sincronizado        INTEGER NOT NULL DEFAULT 1,
    importado_en        TEXT
);
CREATE INDEX IF NOT EXISTS idx_movimientos_producto ON Movimientos_Stock(producto_codigo);
CREATE INDEX IF NOT EXISTS idx_movimientos_fecha ON Movimientos_Stock(fecha_hora);

-- ---------------------------------------------------------------------
-- Configuracion_Alertas (umbrales por producto para el bot de Telegram)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Configuracion_Alertas (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    producto_codigo     TEXT UNIQUE,     -- NULL = valores globales por defecto
    stock_minimo        INTEGER NOT NULL DEFAULT 5,
    stock_maximo        INTEGER NOT NULL DEFAULT 0,
    telegram_chat_id    TEXT,
    activo              INTEGER NOT NULL DEFAULT 1,
    ultima_alerta_enviada TEXT     -- evita spamear la misma alerta cada pocos segundos
);

-- ---------------------------------------------------------------------
-- Alertas_Enviadas (cuándo se mandó la última alerta de cada producto)
--
-- Vive aparte de Configuracion_Alertas a propósito. Antes el "no repetir
-- la misma alerta por 4 horas" se anotaba EN la fila de umbrales, y para
-- un producto que usaba el umbral global eso obligaba a crearle una fila
-- propia: a partir de ese momento el producto quedaba pegado al número
-- que el global tenía ESE día, y cambiar el global no le hacía nada. Al
-- dueño le pasó exactamente eso — puso 20/20, salieron las alertas, y
-- después no hubo forma de apagarlas poniendo 0/0.
--
-- Acá el cooldown es solo cooldown: no configura nada.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Alertas_Enviadas (
    producto_codigo       TEXT PRIMARY KEY,
    ultima_alerta_enviada TEXT NOT NULL
);

-- ---------------------------------------------------------------------
-- Filtros_Guardados (filtros anidados reutilizables del panel del dueño)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Filtros_Guardados (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre          TEXT UNIQUE NOT NULL,
    definicion_json TEXT NOT NULL,   -- árbol de condiciones AND/OR, ver pos_core/filters.py
    creado_en       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%f', 'now', 'localtime'))
);

-- ---------------------------------------------------------------------
-- Log_Sincronizacion (trazabilidad de cada conciliación aplicada)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Log_Sincronizacion (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha_hora          TEXT NOT NULL,
    origen_usb          TEXT NOT NULL,       -- 'USB_CAJA' | 'USB_DUENO'
    ventas_importadas   INTEGER NOT NULL DEFAULT 0,
    ventas_omitidas     INTEGER NOT NULL DEFAULT 0,
    movimientos_importados INTEGER NOT NULL DEFAULT 0,
    precios_actualizados INTEGER NOT NULL DEFAULT 0,
    detalle_json        TEXT
);

-- ---------------------------------------------------------------------
-- Lineas_Eliminadas (auditoría anti-robo: cada "Quitar línea" en la Caja)
-- Solo visible desde el Panel del Dueño, nunca desde la Caja.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Lineas_Eliminadas (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid_unico          TEXT UNIQUE NOT NULL,
    producto_codigo     TEXT NOT NULL,
    producto_nombre     TEXT NOT NULL,
    cantidad            INTEGER NOT NULL,
    precio_unitario     REAL NOT NULL,
    subtotal            REAL NOT NULL,
    usuario             TEXT NOT NULL,
    origen              TEXT NOT NULL DEFAULT 'MAESTRO' CHECK (origen IN ('MAESTRO','USB_CAJA')),
    fecha_hora          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lineas_eliminadas_fecha ON Lineas_Eliminadas(fecha_hora);

-- ---------------------------------------------------------------------
-- Ofertas (promociones/rebajas temporales con vencimiento automático)
-- El precio "normal" (Productos.precio_venta) NUNCA se toca: el
-- descuento se calcula al vuelo mientras la oferta está vigente, así que
-- "volver a la normalidad" al vencer no requiere ninguna tarea de fondo.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Ofertas (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid_unico          TEXT UNIQUE NOT NULL,
    producto_codigo     TEXT NOT NULL,
    tipo_descuento      TEXT NOT NULL CHECK (tipo_descuento IN ('PORCENTAJE','MONTO_FIJO','PRECIO_FIJO')),
    valor               REAL NOT NULL,
    descripcion         TEXT,
    fecha_inicio        TEXT NOT NULL,   -- 'YYYY-MM-DD'
    fecha_fin           TEXT NOT NULL,   -- 'YYYY-MM-DD', fecha_inicio + dias
    activa              INTEGER NOT NULL DEFAULT 1,   -- permite cancelarla antes de tiempo a mano
    creado_por          TEXT NOT NULL,
    creado_en           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ofertas_producto ON Ofertas(producto_codigo);

-- =====================================================================
-- DEPÓSITOS (app "Otter Depósito" del empleado, noviembre 2026)
--
-- Todo lo de abajo son tablas NUEVAS: no cambia ninguna de las de arriba.
-- Una base vieja las recibe sola con init_db() (CREATE TABLE IF NOT
-- EXISTS), y un programa viejo que abra una base nueva no se entera.
--
-- El stock del LOCAL sigue siendo Productos.stock (el que descuenta la
-- Caja). Lo que hay en cada depósito vive aparte, en Stock_Deposito, y
-- solo llega a la Caja con un traspaso "al local" (ver pos_core/depositos.py).
-- =====================================================================

-- ---------------------------------------------------------------------
-- Depositos (los galpones de la ciudad)
-- Eliminar uno lo deja activo = 0, no borra la fila: el historial de
-- Movimientos_Deposito sigue diciendo de qué depósito era cada cosa.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Depositos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid_unico      TEXT UNIQUE NOT NULL,
    nombre          TEXT NOT NULL,
    nombre_clave    TEXT NOT NULL,       -- nombre normalizado (matching.normalizar): no hay dos activos iguales
    activo          INTEGER NOT NULL DEFAULT 1,
    creado_en       TEXT NOT NULL,
    actualizado_en  TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_depositos_nombre_activo ON Depositos(nombre_clave) WHERE activo = 1;

-- ---------------------------------------------------------------------
-- Stock_Deposito (cuánto hay de cada producto en cada depósito)
-- El producto va por uuid_unico y NO por código a propósito: la
-- reimportación de la lista le cambia el código a un producto cuando en
-- el sistema viejo le cambiaron el código de barras (pasó con PUGLISI
-- CABALLA), y por código el depósito perdería ese stock sin avisar.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Stock_Deposito (
    deposito_id     INTEGER NOT NULL REFERENCES Depositos(id),
    producto_uuid   TEXT NOT NULL,
    cantidad        INTEGER NOT NULL DEFAULT 0 CHECK (cantidad >= 0),
    actualizado_en  TEXT NOT NULL,
    PRIMARY KEY (deposito_id, producto_uuid)
);
CREATE INDEX IF NOT EXISTS idx_stock_deposito_producto ON Stock_Deposito(producto_uuid);

-- ---------------------------------------------------------------------
-- Movimientos_Deposito (auditoría de todo lo que pasa en un depósito)
-- `operacion` es el número que genera el celular para cada cosa que
-- manda: si se corta la señal y la app reintenta, la segunda vez se
-- reconoce y no suma dos veces. Un traspaso deja dos filas con la misma
-- operación (la salida de un depósito y la entrada del otro).
-- Sin CHECK sobre `tipo` a propósito: agregar un tipo después obligaría
-- a rehacer la tabla en la base real (lo que se evita con Movimientos_Stock).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Movimientos_Deposito (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid_unico          TEXT UNIQUE NOT NULL,
    operacion           TEXT NOT NULL,
    deposito_id         INTEGER NOT NULL,
    tipo                TEXT NOT NULL,
    producto_uuid       TEXT,            -- NULL en lo que es del depósito en sí (crear, renombrar, eliminar)
    producto_codigo     TEXT,            -- snapshot: el código pudo cambiar después
    producto_nombre     TEXT,            -- snapshot
    cantidad            INTEGER NOT NULL DEFAULT 0,   -- cuánto se movió (siempre positivo; el signo lo da el tipo)
    cantidad_resultante INTEGER,         -- lo que quedó en el depósito
    destino             TEXT,            -- traspasos: nombre del otro depósito o "local"
    detalle             TEXT,            -- motivo, nombre anterior, etc.
    usuario             TEXT NOT NULL,
    fecha_hora          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_mov_deposito_operacion ON Movimientos_Deposito(operacion);
CREATE INDEX IF NOT EXISTS idx_mov_deposito_deposito ON Movimientos_Deposito(deposito_id, fecha_hora);

-- ---------------------------------------------------------------------
-- Accesos_Deposito (PIN del empleado del depósito)
-- Aparte de Usuarios a propósito: ahí el rol tiene un CHECK que no
-- admite otro valor sin rehacer la tabla, y separado es imposible que un
-- token del empleado pase por uno del dueño (la API de Leo solo mira
-- Usuarios). Mismo formato de hash que el PIN del dueño
-- (pos_core/acceso_celular.py): PBKDF2 con sal y la pimienta de afuera.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Accesos_Deposito (
    nombre          TEXT PRIMARY KEY,
    pin_hash        TEXT NOT NULL,
    activo          INTEGER NOT NULL DEFAULT 1,
    actualizado_en  TEXT NOT NULL
);

-- ---------------------------------------------------------------------
-- Cambios_Precio (los avisos de precio de la app del depósito)
-- La llena SOLO el trigger de abajo: cualquier camino que cambie un
-- precio de venta (pantalla de precios, ajuste masivo, reimportación de
-- la lista, carga de Excel, conciliación del pendrive, el celular de Leo,
-- el Dueño Remoto, y lo que se agregue mañana) deja su renglón sin que
-- nadie se tenga que acordar de anotarlo. Una venta nunca toca
-- precio_venta, así que nunca lo dispara. La poda (30 días) la hace el
-- servicio de stock.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Cambios_Precio (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    producto_uuid   TEXT,
    producto_codigo TEXT NOT NULL,
    producto_nombre TEXT NOT NULL,
    precio_antes    REAL NOT NULL,
    precio_despues  REAL NOT NULL,
    fecha_hora      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%f', 'now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_cambios_precio_fecha ON Cambios_Precio(fecha_hora);

-- Medio centavo de tolerancia: un precio reescrito con la "pelusa" de los
-- REAL (3300 contra 3300.0000000004) no es un cambio y no tiene que avisar.
-- Si algún día hay que cambiar el trigger, va con OTRO nombre y la
-- migración borra este: CREATE TRIGGER IF NOT EXISTS no pisa uno viejo.
CREATE TRIGGER IF NOT EXISTS trg_cambios_precio
AFTER UPDATE OF precio_venta ON Productos
WHEN abs(NEW.precio_venta - OLD.precio_venta) >= 0.005
BEGIN
    INSERT INTO Cambios_Precio (producto_uuid, producto_codigo, producto_nombre, precio_antes, precio_despues)
    VALUES (NEW.uuid_unico, NEW.codigo, NEW.nombre, OLD.precio_venta, NEW.precio_venta);
END;

-- =====================================================================
-- VENCIMIENTOS (diciembre 2026)
--
-- Opcional de punta a punta: un producto sin fecha anotada sigue igual que
-- siempre, y ninguna pantalla obliga a cargar una. Tablas NUEVAS, ninguna
-- de las de arriba cambia: una base vieja las recibe con init_db() y un
-- programa viejo que abra una base nueva no se entera.
--
-- Al empleado le salta el aviso en la app del depósito (con la app
-- abierta, como los avisos de precio); a Leo le aparece SOLO en la pestaña
-- "Vencimientos" del Panel: sin Telegram ni carteles (lo pidió Matías).
-- La lógica vive en pos_core/vencimientos.py.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Vencimientos (cada fecha anotada: "de este producto, tantos vencen tal día")
-- Una fila por tanda que llega, no una fecha por producto: la leche que
-- entró el lunes y la que entró el jueves vencen distinto.
-- El producto va por uuid_unico, como en los depósitos: la reimportación
-- de la lista le puede cambiar el código. Código y nombre son snapshot.
-- Darlo por resuelto (se vendió, se tiró, se anotó mal) no borra la fila:
-- queda con resuelto = 1 y quién y por qué.
-- Anotar otra vez el mismo producto con la misma fecha y en el mismo lugar
-- no duplica la fila: se le suma la cantidad (ver Operaciones_Vencimientos).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Vencimientos (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid_unico          TEXT UNIQUE NOT NULL,
    producto_uuid       TEXT NOT NULL,
    producto_codigo     TEXT NOT NULL,       -- snapshot
    producto_nombre     TEXT NOT NULL,       -- snapshot
    fecha_vencimiento   TEXT NOT NULL,       -- 'YYYY-MM-DD'
    cantidad            INTEGER,             -- opcional: cuántos vencen ese día
    deposito_id         INTEGER,             -- NULL = en el local (o no se dijo dónde)
    nota                TEXT,
    usuario             TEXT NOT NULL,
    creado_en           TEXT NOT NULL,
    resuelto            INTEGER NOT NULL DEFAULT 0,
    resuelto_por        TEXT,
    resuelto_en         TEXT,
    resolucion          TEXT                 -- "Se vendió o pasó al local", "Se tiró", "Se anotó mal"...
);
CREATE INDEX IF NOT EXISTS idx_vencimientos_pendientes ON Vencimientos(resuelto, fecha_vencimiento);
CREATE INDEX IF NOT EXISTS idx_vencimientos_producto ON Vencimientos(producto_uuid);

-- ---------------------------------------------------------------------
-- Operaciones_Vencimientos (el número de operación de cada anotación que
-- mandó el celular). Si se corta la señal y la app reintenta, la segunda
-- vez se reconoce y no se anota ni se suma de nuevo. Va en su propia tabla
-- y no como columna de Vencimientos porque una anotación puede sumarse a
-- una fila que ya existía, y esa fila ya tiene su número.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Operaciones_Vencimientos (
    operacion       TEXT PRIMARY KEY,
    vencimiento_id  INTEGER NOT NULL,
    fecha_hora      TEXT NOT NULL
);

-- ---------------------------------------------------------------------
-- Ajustes_Vencimientos (con cuántos días de anticipación avisar)
-- En la base y no en config.ini: lo leen el Panel, el Dueño Remoto (por la
-- API remota) y la API del celular, y la base es lo único que comparten
-- seguro. Sin fila, vale el de siempre: 14 días (dos semanas).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Ajustes_Vencimientos (
    clave           TEXT PRIMARY KEY,        -- hoy solo 'dias_aviso'
    valor           TEXT NOT NULL,
    actualizado_por TEXT,
    actualizado_en  TEXT NOT NULL
);

-- =====================================================================
-- LA VOZ (diciembre 2026): preguntarle al sistema hablando, desde la app
-- de Leo. No cambia nada de lo de arriba: solo lee.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Voz_Apodos (cómo llama Leo a cada producto)
-- La Natura viene de 118, 237, 475 y 950 g. La primera vez que dice "la
-- mayonesa natura grande" se le pregunta cuál es; lo que elige queda acá y
-- la próxima vez no se pregunta. `clave` es lo que dijo, con cada palabra
-- cambiada por la del nombre del producto (ver voz_apodos.clave). El producto
-- va por uuid_unico y no por código, por lo mismo que Stock_Deposito.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Voz_Apodos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    clave           TEXT NOT NULL UNIQUE,
    dicho           TEXT NOT NULL,           -- como lo dijo, para mostrarlo en la app
    producto_uuid   TEXT NOT NULL,
    producto_nombre TEXT NOT NULL,           -- snapshot
    usuario         TEXT NOT NULL,
    creado_en       TEXT NOT NULL
);

-- ---------------------------------------------------------------------
-- Voz_Uso (cuántas veces por día se le preguntó a la IA, y cuánto texto)
-- La IA se paga por uso. Sirve para el tope por día y para que la app diga
-- cuántas consultas van en el mes.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS Voz_Uso (
    dia             TEXT NOT NULL,           -- 'YYYY-MM-DD', la fecha de la PC del local
    modelo          TEXT NOT NULL,
    consultas       INTEGER NOT NULL DEFAULT 0,
    tokens_entrada  INTEGER NOT NULL DEFAULT 0,
    tokens_salida   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (dia, modelo)
);
