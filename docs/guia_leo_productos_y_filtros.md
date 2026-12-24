# Guía para Leo: crear un producto y meterlo en un filtro

Todo esto se hace en el **Dueño Remoto** (la laptop) o en el **Panel** de la PC del local: las
pantallas son las mismas. El ejemplo es ITAMARATY, pero sirve para cualquier producto.

En todas las listas, **lo que elegís queda en negrita**: así se ve de un vistazo en cuál estás.

---

## 1. Crear un producto nuevo

1. Entrá a la pestaña **Stock**.
2. Buscá el recuadro **"Alta de producto nuevo (no registrado antes)"**.
3. Completá:
   - **Código:** pasale el lector al código de barras del envase (o escribilo). El cursor pasa solo
     al Nombre.
   - **Nombre:** cómo se llama, por ejemplo `ITAMARATY`.
   - **Stock inicial:** dejá el `0`.
   - **Los costos (opcionales):** Costo S/IVA, IVA % (viene en 21; cambialo si es 10,5), Precio
     Costo y % Ganancia. Se calculan entre ellos como en Precios: si ponés el costo sin IVA y la
     ganancia, el **Precio Venta** sale solo.
   - **Precio Venta:** a cuánto se vende, por ejemplo `1200`. Si no cargás costos, con esto alcanza.
   - Proveedor, Marca y Categoría son opcionales.
4. Apretá **"Agregar producto"**. Con **Enter** se pasa de un campo al siguiente y, en el botón,
   un Enter más da de alta el producto.
5. Si tiene varios sabores con códigos distintos, repetí los pasos 3 y 4 con cada código.

> Si al poner el código aparece un aviso de que **ya existe**, no hace falta crearlo: ya está cargado.

---

## 2. Meterlo en un filtro que ya existe

1. Entrá a la pestaña **"Filtros / Edición Masiva"**.
2. Arriba, en **Buscar**, escribí el nombre del filtro (por ejemplo `itamaraty`).
3. **Doble clic** sobre el filtro en la lista. Se carga y, a la derecha, en **"En este filtro"**,
   aparecen los productos que ya tiene.
4. A la izquierda, en **"Todos los productos"**, escribí en el buscador el código o el nombre del
   producto nuevo.
5. **Doble clic** sobre el producto: pasa a la lista de la derecha.
6. Repetí los pasos 4 y 5 con cada producto que quieras sumar.
7. Fijate que abajo, en **"Nombre del filtro"**, siga diciendo el **mismo nombre** (`ITAMARATY`).
   Si lo cambiás, se crea un filtro nuevo en vez de actualizar este.
8. Apretá **"Guardar filtro"**. Tiene que salir el cartel
   *"Filtro 'ITAMARATY' guardado con 4 productos"*.

**Más rápido, escaneando:** con el filtro cargado, poné el cursor en **"Escaneá para agregar"**
(arriba de la lista de la derecha) y pasale el lector a cada envase: cada uno se suma al filtro.
Si el código **no está cargado** en el sistema, se abre una ventanita para darlo de alta ahí mismo
(nombre, stock, costos y precio); al apretar **"Dar de alta y sumar al filtro"** queda creado y
adentro del filtro. **Esc** la cierra sin crear nada. Al final, **"Guardar filtro"**.

**Para sacar un producto del filtro:** doble clic sobre él en la lista de la derecha y
**"Guardar filtro"**.

---

## 3. Armar un filtro nuevo desde cero

1. En **"Filtros / Edición Masiva"**, apretá **"Nuevo (vaciar)"**.
2. Agregá los productos con doble clic desde la lista de la izquierda.
3. Escribí el nombre en **"Nombre del filtro"** y apretá **"Guardar filtro"**.

---

## 4. Cambiarle el precio a todo el filtro de una vez

1. Cargá el filtro (doble clic).
2. Abajo, en **"Aplicar a los productos del filtro"**:
   - **Por porcentaje:** escribí `10` y apretá **"Aplicar %"** (sube 10 %; `-5` baja 5 %).
   - **Por monto fijo:** escribí `100` y apretá **"Aplicar $"**.

**Poner la misma ganancia a todo el filtro:** más abajo, en **"Costos del filtro"**, escribí la
ganancia en **"Misma ganancia para todo el filtro"** (por ejemplo `40`) y apretá **"Aplicar
ganancia"**. Antes de cambiar nada te muestra ejemplos y cuántos no tienen costo (esos no se tocan).
El precio de venta sale del costo y se redondea para arriba a la centena.

---

## 4 bis. Ver y cambiar los costos de los productos de un filtro

Con el filtro cargado, bajá hasta **"Costos del filtro (IVA y ganancia)"**:

- La lista muestra de cada producto el **Costo S/IVA**, el **IVA**, el **Precio costo**, el
  **% Ganancia**, cuánto **gana en pesos** y el **Precio venta**. Una raya (—) es que no tiene
  costo cargado. **En rojo**, los que se venden por debajo del costo.
- Arriba, un resumen: cuántos tienen costo, la ganancia promedio y cuántos están a pérdida.
- **Clic en un producto** (queda en negrita): abajo aparecen sus números para cambiarlos, como en
  Precios. Con **Enter** se pasa de un campo al otro y en **"Guardar en este producto"** un Enter
  más guarda.
- Si mientras lo tenías abierto alguien lo cambió (una factura, el celular), no se pisa: avisa, lo
  recarga y lo guardás de nuevo.

---

## 5. Cambiar el precio o el costo de un producto

1. Pestaña **Stock**, recuadro de arriba **"Actualización de precios"**.
2. Escaneá el producto o escribí el nombre y Enter (si salen varios, doble clic en el que es).
3. Aparecen el **Costo S/IVA**, el **Precio Costo**, el **% Ganancia** y el **Precio Venta Final**.
   - **Solo el precio:** el cursor ya está en el Precio Final. Escribís el precio y **Enter, Enter**:
     queda guardado.
   - **El costo:** clic en el costo, escribís y **Enter, Enter…** hasta **GUARDAR CAMBIOS** (se pone
     más oscuro), y un **Enter** más guarda. Al cambiar el costo, el precio final se recalcula
     manteniendo la ganancia.
4. Después escaneá el próximo: no hace falta limpiar nada.
