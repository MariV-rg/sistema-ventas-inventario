/*
 * Buscadores de la aplicación.
 *
 * 1) Lista o tabla:  <input data-buscador="#id-de-la-tabla">
 *    Filtra las filas marcadas con data-fila mientras se escribe. No distingue mayúsculas ni tildes
 *    ("fríjol" encuentra "frijol") y se pueden escribir varias palabras ("papa pastusa").
 *      - data-extra="texto"   : texto extra de la fila que también se busca (por ejemplo, la categoría).
 *      - data-grupo="N" y data-en-grupo="N": los encabezados de grupo se ocultan si se quedan sin filas.
 *      - data-vacio="#id"     : mensaje que se muestra cuando nada coincide.
 *
 * 2) Lista desplegable:  <input data-filtrar-select="#id-del-select">
 *    Deja en el desplegable solo las opciones que coinciden, y si queda una sola, la elige.
 *
 * Atajos: la tecla "/" lleva al buscador de la página y "Esc" borra lo escrito.
 */
(function () {
    function limpiar(texto) {
        return (texto || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\s+/g, ' ').trim();
    }
    function palabrasDe(texto) {
        return limpiar(texto).split(' ').filter(Boolean);
    }
    function coincide(haystack, palabras) {
        return palabras.every(function (p) { return haystack.indexOf(p) !== -1; });
    }

    // 1) buscador de listas y tablas
    document.querySelectorAll('input[data-buscador]').forEach(function (input) {
        var contenedor = document.querySelector(input.dataset.buscador);
        if (!contenedor) return;
        var filas = Array.from(contenedor.querySelectorAll('[data-fila]'));
        var grupos = Array.from(contenedor.querySelectorAll('[data-grupo]'));
        var vacio = input.dataset.vacio ? document.querySelector(input.dataset.vacio) : null;
        var textos = filas.map(function (f) { return limpiar(f.textContent + ' ' + (f.dataset.extra || '')); });

        function filtrar() {
            var palabras = palabrasDe(input.value);
            var visibles = 0;
            filas.forEach(function (fila, i) {
                var ok = coincide(textos[i], palabras);
                fila.classList.toggle('hidden', !ok);
                if (ok) visibles++;
            });
            grupos.forEach(function (grupo) {
                var hay = filas.some(function (f) {
                    return f.dataset.enGrupo === grupo.dataset.grupo && !f.classList.contains('hidden');
                });
                grupo.classList.toggle('hidden', !hay);
            });
            if (vacio) vacio.classList.toggle('hidden', visibles > 0 || palabras.length === 0);
        }

        input.addEventListener('input', filtrar);
        input.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') { input.value = ''; filtrar(); }
            if (e.key === 'Enter') e.preventDefault();          // que Enter no envíe un formulario por accidente
        });
        filtrar();
    });

    // 2) buscador dentro de una lista desplegable
    document.querySelectorAll('input[data-filtrar-select]').forEach(function (input) {
        var select = document.querySelector(input.dataset.filtrarSelect);
        if (!select) return;
        var opciones = Array.from(select.options).filter(function (o) { return o.value !== ''; });
        var textos = opciones.map(function (o) { return limpiar(o.textContent); });

        input.addEventListener('input', function () {
            var palabras = palabrasDe(input.value);
            var visibles = [];
            opciones.forEach(function (opcion, i) {
                var ok = coincide(textos[i], palabras);
                opcion.hidden = !ok;
                opcion.disabled = !ok && !opcion.selected;
                if (ok) visibles.push(opcion);
            });
            if (palabras.length && visibles.length === 1 && select.value !== visibles[0].value) {
                select.value = visibles[0].value;                       // si solo queda una, se elige sola
                select.dispatchEvent(new Event('change', { bubbles: true }));
            }
        });
        input.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') e.preventDefault();
            if (e.key === 'Escape') { input.value = ''; input.dispatchEvent(new Event('input')); }
        });
    });

    // atajo: "/" enfoca el buscador de la página
    document.addEventListener('keydown', function (e) {
        var activo = document.activeElement ? document.activeElement.tagName : '';
        if (e.key === '/' && !/^(INPUT|TEXTAREA|SELECT)$/.test(activo)) {
            var primero = document.querySelector('input[data-buscador], #buscador-producto');
            if (primero) { e.preventDefault(); primero.focus(); }
        }
    });
})();