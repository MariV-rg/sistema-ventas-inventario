import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import formats, timezone
from django.views.decorators.http import require_POST

from accounts.decorators import rol_requerido
from accounts.models import Rol
from .models import Categoria, LineaRecepcion, Producto, Recepcion


def a_decimal(texto, limite):
    '''
    Convierte el texto que escribió el usuario a Decimal.
    Devuelve None si no es un número válido, si es negativo o si es demasiado grande.
    '''
    try:
        numero = Decimal(texto)
    except (InvalidOperation, TypeError):
        return None
    if not numero.is_finite() or numero < 0 or numero >= limite:
        return None
    return numero


def validar_producto(post, excluir_id=None):
    '''
    Revisa los datos del formulario de producto (son los mismos al registrar y al editar).
    Devuelve (errors, limpios):
      - errors: lista de mensajes. Si está vacía, los datos son válidos.
      - limpios: los datos ya convertidos, listos para guardar.
    excluir_id: al editar, el id del propio producto (para que no choque con su mismo nombre).
    '''
    errors = []

    nombre = post.get('nombre', '').strip()
    categoria_id = post.get('categoria', '')
    precio = post.get('precio', '')
    unidad_base = post.get('unidad_base', '')
    stock_minimo = post.get('stock_minimo', '') or '0'   # 5F: si se deja vacío, queda en 0
    recibe_cambio = post.get('recibe_cambio') == 'on'    # HU17: casilla "el proveedor recibe cambios"

    # 5B: campos obligatorios
    if not nombre:
        errors.append('El nombre es obligatorio.')
    elif len(nombre) > 100:
        errors.append('El nombre no puede tener más de 100 caracteres.')
    else:
        # 5C: no repetir productos (sin importar mayúsculas, tampoco en letras con tilde)
        # solo se comparan los productos activos: el nombre de uno eliminado queda libre
        otros = Producto.objects.filter(activo=True).exclude(id=excluir_id).values_list('nombre', flat=True)
        if nombre.casefold() in [otro.casefold() for otro in otros]:
            errors.append('Ya existe un producto con ese nombre.')

    categoria = None
    if categoria_id.isdigit():
        categoria = Categoria.objects.filter(id=categoria_id).first()
    if categoria is None:
        errors.append('Selecciona una categoría.')

    precio_dec = a_decimal(precio, 10 ** 8)
    if precio_dec is None:
        errors.append('El precio es obligatorio y debe ser un número mayor o igual a 0.')

    stock_dec = a_decimal(stock_minimo, 10 ** 7)
    if stock_dec is None:
        errors.append('El stock mínimo debe ser un número mayor o igual a 0.')

    # 5D / 5E: la unidad base solo se pide si la categoría se vende por peso
    if categoria is not None and categoria.es_peso_variable:
        if unidad_base not in dict(Producto.UNIDAD_BASE_CHOICES):
            errors.append('Esta categoría se vende por peso: elige la unidad base (kilo o gramo).')
    else:
        unidad_base = ''

    limpios = {
        'nombre': nombre,
        'categoria': categoria,
        'precio': precio_dec,
        'unidad_base': unidad_base,
        'stock_minimo': stock_dec,
        'recibe_cambio': recibe_cambio,
    }
    return errors, limpios


@login_required
def home(request):
    return render(request, 'home.html')


@rol_requerido(Rol.ADMINISTRADOR)
def lista_productos(request):
    # HU8: los productos activos se muestran agrupados por categoría
    # (HU7: "eliminar" los pone en activo=False y por eso no salen)
    grupos = []
    for categoria in Categoria.objects.all():
        productos = list(Producto.objects.filter(activo=True, categoria=categoria))
        if productos:
            grupos.append({'categoria': categoria, 'productos': productos})
    return render(request, 'productos_lista.html', {'grupos': grupos})

@rol_requerido(Rol.ADMINISTRADOR)
def registrar_producto(request):
    categorias = Categoria.objects.all()
    errors = []
    datos = {'stock_minimo': 0}   # valor inicial del formulario

    if request.method == 'POST':
        # Si algo sale mal, el formulario conserva lo que el usuario escribió
        datos = request.POST

        errors, limpios = validar_producto(request.POST)

        # 5A: si todo está bien, se registra el producto
        if not errors:
            producto = Producto.objects.create(
                nombre=limpios['nombre'],
                categoria=limpios['categoria'],
                precio=limpios['precio'],
                unidad_base=limpios['unidad_base'],
                stock_minimo=limpios['stock_minimo'],
                recibe_cambio=limpios['recibe_cambio'],
            )
            messages.success(request, f'Producto "{producto.nombre}" registrado correctamente.')
            return redirect('registrar_producto')

    return render(request, 'registrar_producto.html', {
        'categorias': categorias,
        'errors': errors,
        'datos': datos,
    })

#HU6: editar producto

@rol_requerido(Rol.ADMINISTRADOR)
def editar_producto(request, id):
    # Solo se pueden editar productos activos (los "eliminados" de HU7 no aparecen)
    producto = get_object_or_404(Producto, id=id, activo=True)
    categorias = Categoria.objects.all()
    errors = []

    # Datos que se muestran en el formulario: los actuales del producto
    datos = {
        'nombre': producto.nombre,
        'categoria': str(producto.categoria_id),
        'precio': format(producto.precio, 'f'),
        'unidad_base': producto.unidad_base,
        'stock_minimo': format(producto.stock_minimo.normalize(), 'f'),
        'recibe_cambio': producto.recibe_cambio,
    }

    if request.method == 'POST':
        # Si algo sale mal, el formulario conserva lo que el usuario escribió
        datos = request.POST

        # 6B: las mismas validaciones del registro (HU5).
        # excluir_id evita que choque con su propio nombre.
        errors, limpios = validar_producto(request.POST, excluir_id=producto.id)

        # 6A: si todo está bien, se actualiza el producto
        if not errors:
            producto.nombre = limpios['nombre']
            producto.categoria = limpios['categoria']
            producto.precio = limpios['precio']
            producto.unidad_base = limpios['unidad_base']
            producto.stock_minimo = limpios['stock_minimo']
            producto.recibe_cambio = limpios['recibe_cambio']
            producto.save()

            messages.success(request, f'Producto "{producto.nombre}" actualizado correctamente.')
            return redirect('lista_productos')

    return render(request, 'editar_producto.html', {
        'producto': producto,
        'categorias': categorias,
        'errors': errors,
        'datos': datos,
    })


# HU7: eliminar producto

@rol_requerido(Rol.ADMINISTRADOR)
@require_POST
def eliminar_producto(request, id):
    # 7B: "eliminar" = marcar como inactivo (no se borra de la base de datos)
    producto = get_object_or_404(Producto, id=id, activo=True)
    producto.activo = False
    producto.save(update_fields=['activo'])

    messages.success(request, f'Producto "{producto.nombre}" eliminado correctamente.')
    return redirect('lista_productos')


# HU9: consultar inventario

@rol_requerido(Rol.ADMINISTRADOR)
def consultar_inventario(request):
    # 9A: todos los productos activos con su cantidad disponible
    productos = Producto.objects.filter(activo=True).select_related('categoria')
    # HU10: cuántos están por debajo de su mínimo (para el aviso de arriba)
    cantidad_alertas = productos.filter(stock__lt=F('stock_minimo')).count()
    stock_normal = productos.count() - cantidad_alertas
    return render(request, 'inventario_lista.html', {
        'productos': productos,
        'cantidad_alertas': cantidad_alertas,
        'stock_normal': stock_normal,
    })


# HU10: alertas de stock bajo

@rol_requerido(Rol.ADMINISTRADOR)
def alertas_stock(request):
    # 10A: productos cuyo stock está por debajo del mínimo definido.
    # 10C: la lista se calcula cada vez que se abre, así que al reabastecer (HU11)
    # el producto desaparece solo.
    productos = Producto.objects.filter(
        activo=True, stock__lt=F('stock_minimo')
    ).select_related('categoria')
    return render(request, 'alertas_stock.html', {'productos': productos})


# HU11: registrar ingreso de nuevas unidades

@rol_requerido(Rol.ADMINISTRADOR)
def ingresar_unidades(request, id):
    """
    Ingreso de unidades identificado con la factura del proveedor.
    El ingreso queda guardado (factura, quién y cuándo) y, si esa factura ya trajo este producto,
    se avisa cuánto entró y se pregunta si se quiere agregar más.
    """
    producto = get_object_or_404(Producto.objects.select_related('categoria'), id=id, activo=True)
    errors = []
    datos = {}
    aviso = None

    if request.method == 'POST':
        # Si algo sale mal, el formulario conserva lo que el usuario escribió
        datos = request.POST
        proveedor = ' '.join(request.POST.get('proveedor', '').split())
        factura = request.POST.get('numero_factura', '').strip()
        confirmar = request.POST.get('confirmar') == '1'

        # 11B: la cantidad tiene que ser válida (mayor que 0, decimales según el producto)
        error_cantidad, cantidad = validar_cantidad_ingreso(request.POST.get('cantidad', ''), producto)
        if error_cantidad:
            errors.append(error_cantidad)
        elif producto.stock + cantidad >= 10 ** 7:
            errors.append('Con esa cantidad el stock superaría el máximo permitido.')

        # la factura identifica el ingreso
        if not proveedor:
            errors.append('El proveedor es obligatorio.')
        elif len(proveedor) > 100:
            errors.append('El nombre del proveedor no puede tener más de 100 caracteres.')
        if not factura:
            errors.append('El número de factura es obligatorio.')
        elif len(factura) > 50:
            errors.append('El número de factura no puede tener más de 50 caracteres.')

        if not errors:
            recepcion = Recepcion.objects.filter(proveedor__iexact=proveedor, numero_factura__iexact=factura).first()
            previas = (list(recepcion.lineas.filter(producto=producto).select_related('ingresada_por'))
                       if recepcion else [])

            if previas and not confirmar:
                # esa factura ya trajo este producto: se avisa y se pregunta
                aviso = {
                    'recepcion': recepcion,
                    'previas': previas,
                    'ya_ingresado': sum((l.cantidad for l in previas if l.ingresada), Decimal('0')),
                    'por_ingresar': sum((l.cantidad for l in previas if not l.ingresada), Decimal('0')),
                    'proveedor': proveedor,
                    'factura': factura,
                    'cantidad': cantidad,
                    'cantidad_texto': format(cantidad.normalize(), 'f'),     # para el campo oculto, sin formato regional
                    'unidad': unidad_de(producto),
                }
            else:
                if recepcion is None:
                    recepcion = Recepcion.objects.create(
                        proveedor=proveedor, numero_factura=factura,
                        fecha=timezone.localdate(), registrada_por=request.user)
                with transaction.atomic():
                    # 11A: la cantidad se suma al stock actual y queda registrada con la factura
                    Producto.objects.filter(id=producto.id).update(stock=F('stock') + cantidad)
                    LineaRecepcion.objects.create(
                        recepcion=recepcion, producto=producto, cantidad=cantidad,
                        ingresada=True, ingresada_por=request.user, ingresada_en=timezone.now())
                producto.refresh_from_db()
                # 10C: como las alertas se calculan al abrirlas, el producto sale solo si ya supera el mínimo.
                messages.success(
                    request,
                    f'Ingreso registrado con la factura {factura}: {formats.localize(cantidad.normalize())} '
                    f'para "{producto.nombre}". Stock actual: {formats.localize(producto.stock.normalize())}.'
                )
                return redirect('consultar_inventario')

    proveedores = list(Recepcion.objects.order_by('proveedor').values_list('proveedor', flat=True).distinct())
    return render(request, 'ingresar_unidades.html', {
        'producto': producto,
        'errors': errors,
        'datos': datos,
        'aviso': aviso,
        'proveedores': proveedores,
    })


# ---------------------------------------------------------------
# HU23: gestionar categorías (solo administrador)
# ---------------------------------------------------------------

def normalizar_nombre(texto):
    """Para comparar nombres sin importar mayúsculas ni tildes: 'Frutería' = 'FRUTERIA'."""
    sin_tildes = unicodedata.normalize('NFD', texto)
    return ''.join(c for c in sin_tildes if unicodedata.category(c) != 'Mn').casefold().strip()


def validar_categoria(post, excluir_id=None):
    """Devuelve (lista de errores, datos limpios)."""
    errors = []
    nombre = ' '.join(post.get('nombre', '').split())      # quita los espacios de más
    if not nombre:
        errors.append('El nombre es obligatorio.')                                    # 23C
    elif len(nombre) > 50:
        errors.append('El nombre no puede tener más de 50 caracteres.')
    else:
        for otra in Categoria.objects.exclude(id=excluir_id):
            if normalizar_nombre(otra.nombre) == normalizar_nombre(nombre):
                errors.append(f'Ya existe una categoría llamada "{otra.nombre}".')    # 23C
                break
    return errors, {'nombre': nombre, 'es_peso_variable': post.get('es_peso_variable') == 'on'}


@rol_requerido(Rol.ADMINISTRADOR)
def lista_categorias(request):
    # 23A: cada categoría con su cantidad de productos y si se vende por peso
    categorias = list(Categoria.objects.annotate(
        total=Count('productos'),
        activos=Count('productos', filter=Q(productos__activo=True)),
    ))
    for categoria in categorias:
        categoria.eliminados = categoria.total - categoria.activos
    return render(request, 'categorias_lista.html', {'categorias': categorias})


@rol_requerido(Rol.ADMINISTRADOR)
def crear_categoria(request):
    errors = []
    datos = {}
    if request.method == 'POST':
        datos = request.POST
        errors, limpios = validar_categoria(request.POST)
        if not errors:
            Categoria.objects.create(**limpios)                                         # 23B
            messages.success(request, f'Categoría "{limpios["nombre"]}" creada.')
            return redirect('lista_categorias')
    return render(request, 'categoria_form.html', {
        'modo': 'crear', 'categoria': None, 'tiene_productos': False, 'errors': errors, 'datos': datos,
    })


@rol_requerido(Rol.ADMINISTRADOR)
def editar_categoria(request, id):
    categoria = get_object_or_404(Categoria, id=id)
    tiene_productos = categoria.productos.exists()
    errors = []
    datos = {'nombre': categoria.nombre, 'es_peso_variable': categoria.es_peso_variable}

    if request.method == 'POST':
        datos = request.POST
        errors, limpios = validar_categoria(request.POST, excluir_id=categoria.id)
        # 23E: cambiar si se vende por peso cambiaría cómo se leen las cantidades de sus productos
        if tiene_productos and limpios['es_peso_variable'] != categoria.es_peso_variable:
            errors.append('No puedes cambiar si se vende por peso: la categoría ya tiene productos y '
                          'cambiaría cómo se leen sus cantidades.')
        if not errors:
            categoria.nombre = limpios['nombre']                                        # 23D
            categoria.es_peso_variable = limpios['es_peso_variable']
            categoria.save()
            messages.success(request, f'Categoría "{categoria.nombre}" actualizada.')
            return redirect('lista_categorias')

    return render(request, 'categoria_form.html', {
        'modo': 'editar', 'categoria': categoria, 'tiene_productos': tiene_productos,
        'errors': errors, 'datos': datos,
    })


@rol_requerido(Rol.ADMINISTRADOR)
@require_POST
def eliminar_categoria(request, id):
    categoria = get_object_or_404(Categoria, id=id)
    total = categoria.productos.count()
    if total:                                                                           # 23F
        mensaje = (f'No se puede eliminar "{categoria.nombre}" porque tiene {total} '
                   f'producto{"s" if total != 1 else ""} asociado{"s" if total != 1 else ""}.')
        if categoria.productos.filter(activo=False).exists():
            mensaje += ' Algunos ya están eliminados, pero se conservan por su historial de ventas.'
        messages.error(request, mensaje)
    else:
        nombre = categoria.nombre
        categoria.delete()
        messages.success(request, f'Categoría "{nombre}" eliminada.')
    return redirect('lista_categorias')


# ---------------------------------------------------------------
# HU24: ingreso de mercancía por factura (administrador o vendedor)
# ---------------------------------------------------------------

PERSONAL = (Rol.ADMINISTRADOR, Rol.VENDEDOR)       # 24H: lo puede hacer todo el personal de la tienda


def unidad_de(producto):
    """Unidad en la que se cuenta el producto: kg, g o und."""
    if producto.categoria.es_peso_variable:
        return 'kg' if producto.unidad_base == Producto.UNIDAD_KILO else 'g'
    return 'und'


def validar_cantidad_ingreso(texto, producto):
    """Devuelve (error, cantidad). Las reglas son las mismas del ingreso de unidades."""
    cantidad = a_decimal(texto.strip(), 10 ** 7)
    if cantidad is None or cantidad <= 0:
        return 'La cantidad debe ser un número mayor que 0.', None
    if cantidad.as_tuple().exponent < -3:
        return 'La cantidad puede tener máximo 3 decimales.', None
    if not producto.categoria.es_peso_variable and cantidad != cantidad.to_integral_value():
        return 'Este producto se maneja por unidades: ingresa un número entero.', None
    return None, cantidad


@rol_requerido(*PERSONAL)
def lista_recepciones(request):
    recepciones = list(Recepcion.objects.select_related('registrada_por').annotate(
        total=Count('lineas'),
        ingresadas=Count('lineas', filter=Q(lineas__ingresada=True)),
    ))
    for r in recepciones:
        r.completa = r.total > 0 and r.ingresadas == r.total
        r.porcentaje = int(r.ingresadas * 100 / r.total) if r.total else 0

    estado = request.GET.get('estado', '')
    if estado == 'pendientes':
        recepciones = [r for r in recepciones if not r.completa]
    elif estado == 'completas':
        recepciones = [r for r in recepciones if r.completa]
    return render(request, 'recepciones_lista.html', {'recepciones': recepciones, 'estado': estado})


@rol_requerido(*PERSONAL)
def crear_recepcion(request):
    errors = []
    existente = None
    datos = {'fecha': timezone.localdate().isoformat()}

    if request.method == 'POST':
        datos = request.POST
        proveedor = ' '.join(request.POST.get('proveedor', '').split())
        factura = request.POST.get('numero_factura', '').strip()
        fecha = None

        if not proveedor:
            errors.append('El proveedor es obligatorio.')
        elif len(proveedor) > 100:
            errors.append('El nombre del proveedor no puede tener más de 100 caracteres.')
        if not factura:
            errors.append('El número de factura es obligatorio.')
        elif len(factura) > 50:
            errors.append('El número de factura no puede tener más de 50 caracteres.')
        try:
            fecha = date.fromisoformat(request.POST.get('fecha', ''))
            if fecha > timezone.localdate():
                errors.append('La fecha de la factura no puede ser futura.')
        except ValueError:
            errors.append('La fecha no es válida.')

        if not errors:
            # 24B: la misma factura del mismo proveedor no se registra dos veces
            existente = Recepcion.objects.filter(proveedor__iexact=proveedor, numero_factura__iexact=factura).first()
            if existente:
                errors.append('Esa factura ya está registrada para ese proveedor.')

        if not errors:
            try:
                recepcion = Recepcion.objects.create(                                       # 24A
                    proveedor=proveedor, numero_factura=factura, fecha=fecha, registrada_por=request.user)
            except IntegrityError:
                errors.append('Esa factura ya está registrada para ese proveedor.')
            else:
                messages.success(request, 'Recepción creada. Ahora agrega los productos de la factura.')
                return redirect('detalle_recepcion', id=recepcion.id)

    return render(request, 'recepcion_form.html', {'errors': errors, 'datos': datos, 'existente': existente})


@rol_requerido(*PERSONAL)
def detalle_recepcion(request, id):
    recepcion = get_object_or_404(Recepcion.objects.select_related('registrada_por'), id=id)
    lineas = list(recepcion.lineas.select_related('producto__categoria', 'ingresada_por'))
    filas = [{'linea': l, 'unidad': unidad_de(l.producto)} for l in lineas]

    total = len(lineas)
    ingresadas = sum(1 for l in lineas if l.ingresada)
    disponibles = [
        {'id': p.id, 'nombre': p.nombre, 'unidad': unidad_de(p)}
        for p in Producto.objects.filter(activo=True).select_related('categoria')
    ]
    return render(request, 'recepcion_detalle.html', {
        'recepcion': recepcion,
        'filas': filas,
        'total': total,
        'ingresadas': ingresadas,                                                           # 24F
        'pendientes': total - ingresadas,
        'completa': total > 0 and ingresadas == total,                                       # 24G
        'porcentaje': int(ingresadas * 100 / total) if total else 0,
        'disponibles': disponibles,
    })


@rol_requerido(*PERSONAL)
@require_POST
def agregar_linea_recepcion(request, id):
    recepcion = get_object_or_404(Recepcion, id=id)
    producto_id = request.POST.get('producto', '')
    producto = (Producto.objects.select_related('categoria').filter(id=producto_id, activo=True).first()
                if producto_id.isdigit() else None)
    if producto is None:
        messages.error(request, 'Elige el producto de la factura.')
        return redirect('detalle_recepcion', id=recepcion.id)

    error, cantidad = validar_cantidad_ingreso(request.POST.get('cantidad', ''), producto)
    if error:
        messages.error(request, error)
        return redirect('detalle_recepcion', id=recepcion.id)

    # Si esa factura ya tiene este producto, se avisa cuánto entró y se pregunta si se quiere agregar más
    previas = list(recepcion.lineas.filter(producto=producto).select_related('ingresada_por'))
    if previas and request.POST.get('confirmar') != '1':
        ya_ingresado = sum((l.cantidad for l in previas if l.ingresada), Decimal('0'))
        por_ingresar = sum((l.cantidad for l in previas if not l.ingresada), Decimal('0'))
        return render(request, 'recepcion_confirmar_mas.html', {
            'recepcion': recepcion,
            'producto': producto,
            'unidad': unidad_de(producto),
            'previas': previas,
            'ya_ingresado': ya_ingresado,
            'por_ingresar': por_ingresar,
            'cantidad': cantidad,
            'cantidad_texto': format(cantidad.normalize(), 'f'),        # para el campo oculto, sin formato regional
        })

    LineaRecepcion.objects.create(recepcion=recepcion, producto=producto, cantidad=cantidad)   # 24C
    if previas:
        messages.success(
            request,
            f'Se agregaron {formats.localize(cantidad.normalize())} {unidad_de(producto)} más de '
            f'"{producto.nombre}" a la factura. Quedan pendientes hasta que las ingreses.')
    else:
        messages.success(request, f'"{producto.nombre}" agregado a la factura como pendiente.')
    return redirect('detalle_recepcion', id=recepcion.id)


@rol_requerido(*PERSONAL)
@require_POST
def ingresar_linea_recepcion(request, id, linea_id):
    with transaction.atomic():
        # se bloquea la línea para que dos personas no la ingresen al mismo tiempo
        linea = (LineaRecepcion.objects.select_for_update().select_related('producto', 'recepcion')
                 .filter(id=linea_id, recepcion_id=id).first())
        if linea is None:
            raise Http404
        producto = linea.producto
        if linea.ingresada:                                                                   # 24E
            messages.error(request, f'"{producto.nombre}" ya se ingresó con esta factura. No se vuelve a sumar.')
        elif not producto.activo:
            messages.error(request, f'"{producto.nombre}" fue eliminado del catálogo y no se puede ingresar.')
        elif producto.stock + linea.cantidad >= 10 ** 7:
            messages.error(request, 'Con esa cantidad el stock superaría el máximo permitido.')
        else:
            Producto.objects.filter(id=producto.id).update(stock=F('stock') + linea.cantidad)   # 24D
            linea.ingresada = True
            linea.ingresada_por = request.user
            linea.ingresada_en = timezone.now()
            linea.save(update_fields=['ingresada', 'ingresada_por', 'ingresada_en'])
            messages.success(
                request,
                f'Ingresado: {formats.localize(linea.cantidad.normalize())} {unidad_de(producto)} de "{producto.nombre}".')
    return redirect('detalle_recepcion', id=id)


@rol_requerido(*PERSONAL)
@require_POST
def quitar_linea_recepcion(request, id, linea_id):
    linea = get_object_or_404(LineaRecepcion, id=linea_id, recepcion_id=id)
    if linea.ingresada:
        messages.error(request, 'Esa línea ya se ingresó al inventario y no se puede quitar.')
    else:
        linea.delete()
        messages.success(request, 'Línea quitada de la factura.')
    return redirect('detalle_recepcion', id=id)