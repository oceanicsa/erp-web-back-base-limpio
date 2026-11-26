# PDF Templates

App dedicada para generación de PDFs usando **WeasyPrint**.

## 📁 Estructura

```
pdf_templates/
├── templates/
│   └── pdf_templates/
│       ├── base.html                      # Template base
│       ├── factura_electronica.html       # Template factura electrónica
│       └── css/
│           ├── base_inline.html           # CSS base inline
│           └── factura_electronica_inline.html
└── static/
    └── pdf_templates/
        └── css/
            ├── base.css                   # CSS base (referencia)
            └── factura_electronica.css    # CSS factura electrónica
```

## 🎨 CSS Reutilizable

### `base.css` - Clases disponibles:

#### Texto
- `.text-left`, `.text-center`, `.text-right`
- `.text-bold`, `.text-uppercase`
- `.text-primary`, `.text-danger`, `.text-success`, etc.

#### Espaciado
- `.m-0`, `.m-1`, `.m-2`, `.m-3` (margin)
- `.mt-1`, `.mb-2` (margin-top, margin-bottom)
- `.p-1`, `.p-2`, `.p-3` (padding)

#### Layout
- `.two-columns` - Grid de 2 columnas
- `.three-columns` - Grid de 3 columnas
- `.flex-between` - Flexbox space-between
- `.flex-center` - Flexbox centrado

#### Componentes
- `.box` - Caja con borde
- `.box-header` - Header de caja (fondo oscuro)
- `.info-block` - Bloque informativo (azul)
- `.warning-block` - Bloque de advertencia (amarillo)
- `.danger-block` - Bloque de peligro (rojo)

#### Tablas
- `.table-sm` - Tabla compacta
- `.table-bordered` - Tabla con borde grueso
- `.table-striped` - Tabla con rayas
- `.total-row` - Fila de totales (fondo gris)

#### Imágenes
- `.logo` - Logo (max 150px)
- `.logo-sm` - Logo pequeño (max 100px)
- `.qr-code` - Código QR (80x80px)

#### Utilidades
- `.divider` - Línea divisoria
- `.page-break` - Salto de página
- `.no-break` - Evitar salto de página

## 🚀 Uso

### Ejemplo básico:

```python
from django.template.loader import render_to_string
from weasyprint import HTML
from django.http import FileResponse
from io import BytesIO

def generar_pdf(request, documento_id):
    documento = Documento.objects.get(id=documento_id)
    
    context = {
        'documento': documento,
        'items': documento.documentos_items.all(),
        'empresa': request.user.empresa,
        'logo_base64': get_logo_base64(),
    }
    
    html_string = render_to_string('pdf_templates/factura_electronica.html', context)
    pdf_bytes = HTML(string=html_string).write_pdf()
    
    return FileResponse(
        BytesIO(pdf_bytes),
        content_type='application/pdf',
        filename='factura.pdf'
    )
```

### Crear nuevo template:

1. **Crear archivo HTML** en `templates/pdf_templates/mi_documento.html`:

```html
{% extends "pdf_templates/base.html" %}

{% block title %}Mi Documento{% endblock %}

{% block extra_css %}
<style>
    /* CSS específico aquí */
    .mi-clase-custom {
        color: red;
    }
</style>
{% endblock %}

{% block content %}
<div class="two-columns">
    <div class="box">
        <h3>Columna 1</h3>
        <p>Contenido...</p>
    </div>
    <div class="box">
        <h3>Columna 2</h3>
        <p>Contenido...</p>
    </div>
</div>

<table class="table-striped">
    <thead>
        <tr>
            <th>Col 1</th>
            <th>Col 2</th>
        </tr>
    </thead>
    <tbody>
        {% for item in items %}
        <tr>
            <td>{{ item.campo1 }}</td>
            <td>{{ item.campo2 }}</td>
        </tr>
        {% endfor %}
    </tbody>
</table>
{% endblock %}
```

2. **Renderizar en Python:**

```python
html = render_to_string('pdf_templates/mi_documento.html', context)
pdf = HTML(string=html).write_pdf()
```

## 🖼️ Manejo de imágenes

### Logo en base64:

```python
import base64

def get_logo_base64():
    with open('path/to/logo.png', 'rb') as f:
        return base64.b64encode(f.read()).decode()
```

En el template:
```html
<img src="data:image/png;base64,{{ logo_base64 }}" class="logo" />
```

### QR Code:

```python
import qrcode
from io import BytesIO

def generar_qr_base64(data):
    qr = qrcode.QRCode(version=1, box_size=10, border=2)
    qr.add_data(data)
    qr.make(fit=True)
    
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = BytesIO()
    img.save(buffer, format='PNG')
    return base64.b64encode(buffer.getvalue()).decode()
```

## 📄 Paginación

```css
@page {
    size: Letter;
    margin: 1.5cm;
    
    @top-center {
        content: "Encabezado repetido";
    }
    
    @bottom-right {
        content: "Página " counter(page) " de " counter(pages);
    }
}
```

## 🎯 Tips

1. **Evitar saltos de página no deseados:**
   ```html
   <div class="no-break">
       <!-- Contenido que no debe partirse -->
   </div>
   ```

2. **Forzar salto de página:**
   ```html
   <div class="page-break"></div>
   ```

3. **Tablas largas:**
   WeasyPrint maneja automáticamente el salto de página en tablas largas.

4. **Imágenes grandes:**
   Usar `max-width` y `height: auto` para que se ajusten.

## 📦 Dependencias

- `weasyprint==62.3`
- `qrcode[pil]==7.4.2`

Instaladas en `requirements/base.txt`.

## 🔧 Configuración Docker

Asegúrate de tener las dependencias del sistema:

```dockerfile
RUN apt-get update && apt-get install -y \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libharfbuzz0b \
    libfribidi0
```

