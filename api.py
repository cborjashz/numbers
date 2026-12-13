from fastapi import FastAPI, HTTPException, Request, Header
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from datetime import datetime
import psycopg2
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
import io
import os
from datetime import timezone, timedelta
import json
import random
import secrets  # Para generar tokens seguros
#from dotenv import load_dotenv

#load_dotenv()

# ===== CONFIGURACIÓN =====
DATABASE_URL = os.getenv("DATABASE_URL")

app = FastAPI(title="Sistema de Lotería - PDV")
templates = Jinja2Templates(directory="templates")

# ===== MODELOS =====
class LoginRequest(BaseModel):
    usuario: str
    password: str
    cerrar_la_mas_antigua: bool = False

class VentaRequest(BaseModel):
    nombre_vendedor: str
    cliente: str
    items: list[dict]  # Lista de objetos {"numero": "05", "precio": 10.0}
    cierre_elegido: str | None = None

# ===== LÓGICA DE CIERRES =====
def calcular_cierre(hora_venta: int) -> str:
    if hora_venta < 11:
        return "Cierre 1 (11am)"
    elif 11 <= hora_venta < 15:
        return "Cierre 2 (3pm)"
    elif 15 <= hora_venta < 21:
        return "Cierre 3 (9pm)"
    else:
        return "Cierre 1 (11am - Día siguiente)"


def generar_recibo_pdf(
    num_recibo: int, 
    fecha_emision: str, 
    cliente: str, 
    agrupado: dict[float, list[str]],  # {precio: [numeros]}
    total: float, 
    cierre: str, 
    vendedor: str
) -> io.BytesIO:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter


    # Colores base
    color_oro = (0.85, 0.65, 0.13)          # Para las líneas decorativas
    color_verde_oscuro = (0.10, 0.35, 0.20)  # Nuevo color sólido
    color_oscuro = (0.15, 0.15, 0.15)
    color_gris = (0.4, 0.4, 0.4)

    # Margen izquierdo
    margin_x = 50

    # Fuentes y tamaños
    FUENTE_NORMAL = "Helvetica"
    FUENTE_NEGRITA = "Helvetica-Bold"
    TAMANO_GRANDE = 24
    TAMANO_NUMEROS = 44
    TAMANO_PRECIO_SUBTOTAL = 28
    TAMANO_PIE = 26
    TAMANO_PEQUENO = 15

    # === ENCABEZADO ===
    c.setStrokeColor(color_oro)
    c.setLineWidth(3)
    c.line(margin_x, height - 50, width - margin_x, height - 50)

    c.setFont(FUENTE_NORMAL, TAMANO_GRANDE)
    c.setFillColor(color_oscuro)
    c.drawCentredString(width / 2, height - 90, "COMPROBANTE DE COMPRA")

    c.setFont(FUENTE_NEGRITA, TAMANO_GRANDE)
    c.setFillColor(color_verde_oscuro)
    c.drawCentredString(width / 2, height - 120, cierre.upper())

    c.setStrokeColor((0.8, 0.8, 0.8))
    c.setLineWidth(0.5)
    c.line(margin_x, height - 140, width - margin_x, height - 140)

    # === DATOS GENERALES ===
    y_meta = height - 175
    line_height = 30

    c.setFont(FUENTE_NORMAL, TAMANO_GRANDE)
    c.setFillColor(color_gris)
    c.drawString(margin_x, y_meta, "CLIENTE:")
    c.setFillColor(color_oscuro)
    c.drawString(margin_x + 130, y_meta, cliente.title()[:20])

    c.setFont(FUENTE_NORMAL, TAMANO_GRANDE)
    c.setFillColor(color_gris)
    c.drawString(margin_x, y_meta - line_height, "RECIBO N°:")
    c.setFillColor(color_oscuro)
    c.drawString(margin_x + 180, y_meta - line_height, str(num_recibo))

    c.setFont(FUENTE_NORMAL, TAMANO_GRANDE)
    c.setFillColor(color_gris)
    c.drawString(margin_x, y_meta - (line_height * 2), "FECHA:")
    c.setFillColor(color_oscuro)
    c.drawString(margin_x + 130, y_meta - (line_height * 2), fecha_emision[:16])

    # Separador
    y_line = y_meta - (line_height * 2) - 25
    c.setStrokeColor(color_oro)
    c.setLineWidth(1)
    c.line(margin_x, y_line, width - margin_x, y_line)

    # Encabezado de detalle
    y_table = y_line - 25
    c.setFont(FUENTE_NORMAL, TAMANO_PEQUENO)
    c.setFillColor(color_oscuro)
    c.drawString(margin_x, y_table, "DETALLE DE JUGADAS")

    c.setStrokeColor((0.85, 0.85, 0.85))
    c.setLineWidth(0.5)
    c.line(margin_x, y_table - 6, width - margin_x, y_table - 6)

    # === NÚMEROS JUGADOS ===
    y = y_table - 35
    precios_ordenados = sorted(agrupado.keys(), reverse=True)
    total_numeros_jugados = 0
    MAX_NUMEROS_POR_FILA = 4

    for precio in precios_ordenados:
        numeros = agrupado[precio]
        cant_numeros = len(numeros)
        total_numeros_jugados += cant_numeros
        subtotal_grupo = precio * cant_numeros

        # 1. Si el espacio vertical es muy poco, saltamos de página ANTES de dibujar el grupo
        if y < 150:
            c.showPage()
            y = height - 100

        bloques = [numeros[i:i + MAX_NUMEROS_POR_FILA] for i in range(0, len(numeros), MAX_NUMEROS_POR_FILA)]

        for idx, bloque in enumerate(bloques):
            texto_bloque = ", ".join(bloque)

            # 2. Verificamos que haya espacio para esta línea de números antes de dibujarla
            if y < 80:
                c.showPage()
                y = height - 100

            if idx == 0:
                c.setFont(FUENTE_NEGRITA, TAMANO_NUMEROS)
                c.setFillColor(color_oscuro)
                c.drawString(margin_x, y, texto_bloque)

                if precio == int(precio):
                    precio_str = str(int(precio))
                else:
                    precio_str = f"{precio:.2f}"

                c.setFont(FUENTE_NEGRITA, TAMANO_PRECIO_SUBTOTAL)
                c.setFillColor(color_oscuro)
                texto_derecho = f"A {precio_str} = {subtotal_grupo:.2f}"
                c.drawRightString(width - margin_x, y, texto_derecho)
            else:
                c.setFont(FUENTE_NEGRITA, TAMANO_NUMEROS)
                c.setFillColor(color_oscuro)
                c.drawString(margin_x, y, texto_bloque)

            y -= 60

        y -= 18

    # === TOTAL Y PIE DE PÁGINA ===
    if y < 200:
        c.showPage()
        y = height - 100

    c.setStrokeColor(color_oro)
    c.setLineWidth(1)
    c.line(margin_x, y + 20, width - margin_x, y + 20)

    y_totales = y - 10

    c.setFont(FUENTE_NORMAL, TAMANO_PEQUENO)
    c.setFillColor(color_gris)
    c.drawString(margin_x, y_totales, f"Cantidad total de números: {total_numeros_jugados}")

    c.setFillColor(color_oscuro)
    c.setFont(FUENTE_NORMAL, TAMANO_GRANDE)
    c.drawString(margin_x, y_totales - 40, "Total L.")

    c.setFont(FUENTE_NEGRITA, TAMANO_GRANDE + 8)
    c.setFillColor(color_verde_oscuro)
    c.drawRightString(width - margin_x, y_totales - 40, f"{total:.2f}")

    # === PIE DE PÁGINA ===
    y_pie = y_totales - 100

    if y_pie < 50:
        c.showPage()
        y_pie = height - 100

    c.setStrokeColor((0.8, 0.8, 0.8))
    c.setLineWidth(0.5)
    c.line(margin_x, y_pie + 20, width - margin_x, y_pie + 20)

    c.setFont(FUENTE_NEGRITA, TAMANO_PIE)
    c.setFillColor(color_verde_oscuro)
    c.drawString(margin_x, y_pie, vendedor)

    fecha_impresion = datetime.now(timezone(timedelta(hours=-6))).strftime("%d-%m-%Y %H:%M:%S")
    c.setFont(FUENTE_NEGRITA, TAMANO_PIE)
    c.setFillColor(color_verde_oscuro)
    c.drawRightString(width - margin_x, y_pie, fecha_impresion)

    c.save()
    buffer.seek(0)
    return buffer


# ===== RUTAS WEB =====
@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")

async def validar_token(token: str):
    """
    Valida que el token exista, esté activo, no haya expirado,
    y que el usuario esté activo y no haya expirado.
    Retorna (id_usuario, nombre_usuario) si es válido.
    """
    conn = psycopg2.connect(DATABASE_URL, sslmode='require')
    cursor = conn.cursor()
    cursor.execute("SET TIMEZONE = 'America/Managua'")
    try:
        cursor.execute("""
            SELECT 
                s.id_usuario,
                u.nombre_usuario,
                s.fecha_expiracion,
                u.fecha_expiracion AS usuario_expiracion,
                u.activo AS usuario_activo
            FROM sesiones_activas s
            JOIN usuarios u ON s.id_usuario = u.id_usuario
            WHERE s.token = %s AND s.activo = TRUE
        """, (token,))
        resultado = cursor.fetchone()
        conn.close()

        if not resultado:
            raise HTTPException(status_code=401, detail="Token inválido o sesión cerrada")

        id_usuario = resultado[0]
        nombre_usuario = resultado[1]
        fecha_expiracion_token = resultado[2]
        fecha_expiracion_usuario = resultado[3]
        usuario_activo = resultado[4]

        ahora = datetime.now(timezone(timedelta(hours=-6)))

        # Verificar expiración del token (si pasó 30 minutos de inactividad, se cierra)
        if fecha_expiracion_token < ahora:
            # Marcar la sesión como inactiva
            conn = psycopg2.connect(DATABASE_URL, sslmode='require')
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE sesiones_activas
                SET activo = FALSE
                WHERE token = %s AND activo = TRUE
            """, (token,))
            conn.commit()
            conn.close()
            raise HTTPException(status_code=401, detail="Token expirado por inactividad")

        # Verificar que el usuario esté activo
        if not usuario_activo:
            raise HTTPException(status_code=401, detail="Usuario desactivado")

        # Verificar que el usuario no haya expirado
        if fecha_expiracion_usuario and fecha_expiracion_usuario < ahora:
            raise HTTPException(status_code=401, detail="Licencia del usuario expirada")

        # Actualizar la fecha de expiración (renovar por 30 minutos más)
        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        cursor = conn.cursor()
        nueva_expiracion = ahora + timedelta(minutes=30)
        cursor.execute("""
            UPDATE sesiones_activas
            SET fecha_expiracion = %s
            WHERE token = %s AND activo = TRUE
        """, (nueva_expiracion, token))
        conn.commit()
        conn.close()

        return id_usuario, nombre_usuario

    except Exception as e:
        conn.close()
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail="Error validando token")

# ===== API =====
@app.post("/api/login")
async def login(data: LoginRequest):
    conn = None
    try:
        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        cursor = conn.cursor()
        cursor.execute("SET TIMEZONE = 'America/Managua'")

        # 1. Validar credenciales y obtener datos del usuario (INCLUIMOS id_mayorista y domingo)
        cursor.execute("""
            SELECT id_usuario, nombre_usuario, limite_venta, fecha_expiracion, max_sesiones, activo, id_mayorista, domingo
            FROM usuarios 
            WHERE nombre_usuario = %s AND password_hash = %s
        """, (data.usuario, data.password))
        resultado = cursor.fetchone()
        if not resultado:
            raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")

        id_usuario = resultado[0]
        nombre_usuario = resultado[1]
        limite_venta = resultado[2]
        fecha_expiracion = resultado[3]
        max_sesiones = resultado[4]
        activo = resultado[5]
        id_mayorista = resultado[6]
        domingo = resultado[7]

        # 2. Verificar que el usuario esté activo
        if not activo:
            raise HTTPException(status_code=401, detail="Usuario desactivado")

        # 3. Verificar que la licencia no haya expirado
        ahora = datetime.now(timezone(timedelta(hours=-6)))
        if fecha_expiracion and fecha_expiracion < ahora:
            raise HTTPException(status_code=401, detail="Licencia del usuario expirada")

        # 4. Limpieza previa de sesiones caducadas (para no contar fantasmas)
        cursor.execute("""
            UPDATE sesiones_activas
            SET activo = FALSE
            WHERE activo = TRUE AND fecha_expiracion < %s
        """, (ahora,))
        
        # NUEVO: Borrar registros inactivos de días anteriores (al cambiar de día se limpian los de ayer)
        cursor.execute("""
            DELETE FROM sesiones_activas
            WHERE activo = FALSE 
              AND DATE(fecha_expiracion AT TIME ZONE 'UTC' AT TIME ZONE 'America/Managua') < CURRENT_DATE
        """)
        conn.commit()

        # 5. Contar sesiones activas válidas y verificar límite
        cursor.execute("""
            SELECT COUNT(*) FROM sesiones_activas 
            WHERE id_usuario = %s 
              AND activo = TRUE 
              AND fecha_expiracion >= %s
        """, (id_usuario, ahora))
        sesiones_activas = cursor.fetchone()[0]

        if sesiones_activas >= max_sesiones:
            # Si el usuario ya confirmó en el frontend que quiere cerrar la más antigua
            if data.cerrar_la_mas_antigua:
                # Buscar la sesión más antigua y cerrarla
                cursor.execute("""
                    SELECT id_sesion FROM sesiones_activas
                    WHERE id_usuario = %s AND activo = TRUE AND fecha_expiracion >= %s
                    ORDER BY fecha_creacion ASC
                    LIMIT 1
                """, (id_usuario, ahora))
                sesion_vieja = cursor.fetchone()
                if sesion_vieja:
                    cursor.execute("""
                        UPDATE sesiones_activas
                        SET activo = FALSE
                        WHERE id_sesion = %s
                    """, (sesion_vieja[0],))
                    conn.commit()
            else:
                # No ha confirmado. Lanzamos el aviso especial para que el frontend pregunte.

                raise HTTPException(
                    status_code=403, 
                    detail="LIMITE_ALCANZADO"
                )

        # 5. Generar token único
        token = secrets.token_hex(32)

        # 6. Definir expiración del token
        expiracion_token = ahora + timedelta(minutes=45)

        # 7. Insertar la nueva sesión
        cursor.execute("""
            INSERT INTO sesiones_activas (id_usuario, token, fecha_expiracion)
            VALUES (%s, %s, %s)
        """, (id_usuario, token, expiracion_token))

        conn.commit()
        conn.close()

        # 8. Devolver token, datos, id_mayorista y domingo
        return {
            "usuario": nombre_usuario,
            "limite_venta": limite_venta,
            "token": token,
            "expiracion": expiracion_token.isoformat(),
            "id_mayorista": id_mayorista,
            "domingo": domingo
        }

    except Exception as e:
        if conn:
            conn.rollback()
            conn.close()
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/opciones")
async def get_opciones(authorization: str = Header(None)):
    # Validar token
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token no proporcionado")
    token = authorization.replace("Bearer ", "")
    _, _ = await validar_token(token)  # Solo validamos, no necesitamos el usuario aquí

    conn = psycopg2.connect(DATABASE_URL, sslmode='require')
    cursor = conn.cursor()
    cursor.execute("SET TIMEZONE = 'America/Managua'")
    cursor.execute("SELECT nombre_opcion, numeros_incluidos FROM opciones_rapidas ORDER BY id_opcion")
    filas = cursor.fetchall()
    conn.close()
    return [{"nombre_opcion": f[0], "numeros_incluidos": f[1]} for f in filas]

@app.post("/api/vender")
async def vender(venta: VentaRequest, authorization: str = Header(None)):
    # Validar token
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token no proporcionado")
    token = authorization.replace("Bearer ", "")
    id_usuario, nombre_vendedor = await validar_token(token)

    venta.nombre_vendedor = nombre_vendedor

    conn = None
    try:
        # === VALIDACIÓN DE ITEMS Y PRECIOS ===
        if not venta.items:
            raise HTTPException(status_code=400, detail="La venta no contiene ítems")

        for item in venta.items:
            if "numero" not in item or "precio" not in item:
                raise HTTPException(status_code=400, detail="Estructura de ítem inválida (falta numero o precio)")
            
            # Validar número (debe ser string de 2 dígitos, del 00 al 99)
            numero_str = str(item["numero"])
            if len(numero_str) != 2 or not numero_str.isdigit() or int(numero_str) < 0 or int(numero_str) > 99:
                raise HTTPException(status_code=400, detail=f"Número inválido: '{item['numero']}'. Debe ser del 00 al 99.")
            
            # Validar precio numérico y mayor a cero
            if not isinstance(item["precio"], (int, float)) or item["precio"] <= 0:
                raise HTTPException(status_code=400, detail="Todos los precios deben ser numéricos y mayores a 0")

        # === VALIDACIÓN DE CLIENTE ===
        if not venta.cliente or venta.cliente.strip() == "":
            venta.cliente = "Cliente Final"

        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        conn.autocommit = False
        cursor = conn.cursor()
        cursor.execute("SET TIMEZONE = 'America/Managua'")

        managua_tz = timezone(timedelta(hours=-6))
        ahora = datetime.now(managua_tz)

        # ============================================================
        # CAPA 1: Obtener el campo "domingo" del usuario DESDE LA BD
        # (nunca confiar en el frontend para esta decisión)
        # ============================================================
        cursor.execute("SELECT domingo FROM usuarios WHERE id_usuario = %s", (id_usuario,))
        resultado_domingo = cursor.fetchone()
        if not resultado_domingo:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")
        es_domingo = resultado_domingo[0]

        # ============================================================
        # CAPA 2: Calcular el cierre en el BACKEND (no confiar en el frontend)
        # ============================================================
        cierre = None

        if es_domingo:
            # Si el usuario tiene domingo = true, calcular el cierre en el backend
            # con la fecha del próximo domingo, ignorando el cierre_elegido del frontend
            dia_semana = ahora.weekday()  # 0 = lunes, ..., 6 = domingo
            dias_para_domingo = (6 - dia_semana) % 7
            if dias_para_domingo == 0 and ahora.hour >= 12:
                # Si hoy es domingo después del mediodía, el cierre es el domingo de la próxima semana
                dias_para_domingo = 7
            domingo = ahora + timedelta(days=dias_para_domingo)
            meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio",
                     "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
            cierre = f"Cierre Domingo {domingo.day} {meses[domingo.month - 1]} {domingo.year}"
        else:
            # Si no es domingo, usar el cierre elegido del frontend (con validación)
            if venta.cierre_elegido:
                cierres_validos = ["Cierre 1 (11am)", "Cierre 2 (3pm)", "Cierre 3 (9pm)"]
                if venta.cierre_elegido not in cierres_validos:
                    raise HTTPException(status_code=400, detail="Cierre elegido no válido")
                hora_actual = ahora.hour
                if venta.cierre_elegido == "Cierre 1 (11am)" and hora_actual >= 11:
                    raise HTTPException(status_code=400, detail="El Cierre 1 (11am) ya pasó.")
                elif venta.cierre_elegido == "Cierre 2 (3pm)" and hora_actual >= 15:
                    raise HTTPException(status_code=400, detail="El Cierre 2 (3pm) ya pasó.")
                elif venta.cierre_elegido == "Cierre 3 (9pm)" and hora_actual >= 21:
                    raise HTTPException(status_code=400, detail="El Cierre 3 (9pm) ya pasó.")
                cierre = venta.cierre_elegido
            else:
                # CAPA 4: Fallback seguro. Calcular el cierre automático si no viene nada.
                cierre = calcular_cierre(ahora.hour)

        # ============================================================
        # CAPA 3: Revalidación FINAL justo antes del INSERT
        # (garantizar que el cierre no haya cambiado entre operaciones)
        # ============================================================
        if es_domingo:
            # Recalcular el cierre domingo (por si acaso)
            dia_semana = ahora.weekday()
            dias_para_domingo = (6 - dia_semana) % 7
            if dias_para_domingo == 0 and ahora.hour >= 12:
                dias_para_domingo = 7
            domingo = ahora + timedelta(days=dias_para_domingo)
            meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio",
                     "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
            cierre = f"Cierre Domingo {domingo.day} {meses[domingo.month - 1]} {domingo.year}"
        elif not cierre or cierre == "":
            cierre = calcular_cierre(ahora.hour)

        # ============================================================
        # CAPA 5: Log de auditoría
        # ============================================================
        print(f"AUDITORÍA: Usuario {nombre_vendedor} (id={id_usuario}, domingo={es_domingo}) → cierre_asignado='{cierre}'")

        # 2. Agrupar los items por precio
        grupos = {}
        for item in venta.items:
            precio = item["precio"]
            numero = item["numero"]
            if precio not in grupos:
                grupos[precio] = []
            grupos[precio].append(numero)

        # 3. Construir el detalle JSON (fuente de verdad)
        detalle_venta = []
        for precio, numeros in grupos.items():
            detalle_venta.append({
                "precio": precio,
                "numeros": numeros
            })
        detalle_json = json.dumps(detalle_venta)

        # 4. Calcular total
        total = sum(item["precio"] for item in venta.items)

        # 5. Obtener límite de venta y mayorista
        cursor.execute(
            "SELECT limite_venta, id_mayorista FROM usuarios WHERE id_usuario = %s",
            (id_usuario,)
        )
        resultado = cursor.fetchone()
        if not resultado:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")
        
        # Forzar a float para evitar problemas de comparación con el Decimal de psycopg2
        limite_venta = float(resultado[0]) if resultado[0] is not None else None
        id_mayorista = resultado[1]

        # Validar límite por número (usamos el precio más alto de la venta)
        # Nota: max() es seguro aquí porque ya validamos que venta.items no está vacío
        precio_maximo = max(item["precio"] for item in venta.items)
        if limite_venta is not None and precio_maximo > limite_venta:
            raise HTTPException(
                status_code=400,
                detail=f"El precio máximo (L. {precio_maximo}) supera el límite permitido de L. {limite_venta}"
            )

        # 6. Generar número de recibo
        num_recibo = int(f"{(int(ahora.timestamp() * 1000) % 10000000)}{random.randint(100, 999)}")

        # 7. Preparar datos para la BD
        numeros_planos = [item["numero"] for item in venta.items]
        numeros_json = json.dumps(numeros_planos)
        primer_precio = venta.items[0]["precio"] if venta.items else 0

        # 8. Guardar en la BD (con el cierre revalidado)
        sql_insert = """
            INSERT INTO ventas (
                num_recibo, id_usuario, cliente, fecha_hora,
                cierre_asignado, id_mayorista, total,
                numero_jugado, precio_unitario, detalle_venta
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        cursor.execute(sql_insert, (
            num_recibo,
            id_usuario,
            venta.cliente,
            ahora,
            cierre,              # <--- Cierre revalidado (blindado)
            id_mayorista,
            total,
            numeros_json,
            primer_precio,
            detalle_json
        ))

        conn.commit()

        # 9. Generar PDF usando el diccionario agrupado
        fecha_str = ahora.strftime("%d-%m-%Y %H:%M:%S")
        pdf_buffer = generar_recibo_pdf(
            num_recibo=num_recibo,
            fecha_emision=fecha_str,
            cliente=venta.cliente,
            agrupado=grupos,
            total=total,
            cierre=cierre,
            vendedor=venta.nombre_vendedor
        )

        return StreamingResponse(
            pdf_buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=recibo_{num_recibo}.pdf"}
        )

    except Exception as e:
        if conn:
            conn.rollback()
            conn.close()
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/recibo/{num_recibo}")
async def obtener_recibo(num_recibo: int, authorization: str = Header(None)):
    # Validar token
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token no proporcionado")
    token = authorization.replace("Bearer ", "")
    _, _ = await validar_token(token)

    conn = None
    try:
        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        cursor = conn.cursor()
        cursor.execute("SET TIMEZONE = 'America/Managua'")

        cursor.execute("""
            SELECT detalle_venta
            FROM ventas
            WHERE num_recibo = %s
        """, (num_recibo,))

        resultado = cursor.fetchone()
        if not resultado:
            raise HTTPException(status_code=404, detail="Recibo no encontrado")

        detalle_venta_json = resultado[0]
        if not detalle_venta_json:
            raise HTTPException(status_code=400, detail="El recibo no tiene detalle de precios")

        # Verificar si psycopg2 ya parseó el JSONB a list/dict o si viene como str
        if isinstance(detalle_venta_json, str):
            grupos = json.loads(detalle_venta_json)
        else:
            grupos = detalle_venta_json

        conn.close()

        # Formato para el frontend: lista de objetos {numero, precio} para llenar la tabla
        items = []
        for grupo in grupos:
            precio = grupo["precio"]
            for numero in grupo["numeros"]:
                items.append({"numero": numero, "precio": precio})

        return {
            "items": items
        }

    except Exception as e:
        if conn:
            conn.close()
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))
    
@app.get("/api/reimprimir/{num_recibo}")
async def reimprimir_recibo(num_recibo: int, authorization: str = Header(None)):
    # Validar token
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token no proporcionado")
    token = authorization.replace("Bearer ", "")
    id_usuario, _ = await validar_token(token)

    conn = None
    try:
        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        cursor = conn.cursor()
        cursor.execute("SET TIMEZONE = 'America/Managua'")

        # Consultar la venta y los datos del vendedor
        cursor.execute("""
            SELECT 
                v.fecha_hora,
                v.cliente,
                v.detalle_venta,
                v.total,
                v.cierre_asignado,
                u.nombre_usuario
            FROM ventas v
            JOIN usuarios u ON v.id_usuario = u.id_usuario
            WHERE v.num_recibo = %s
        """, (num_recibo,))

        resultado = cursor.fetchone()
        conn.close()

        if not resultado:
            raise HTTPException(status_code=404, detail="Recibo no encontrado")

        fecha_hora, cliente, detalle_venta_json, total, cierre, vendedor = resultado

        if not detalle_venta_json:
            raise HTTPException(status_code=400, detail="El recibo no tiene detalle de precios registrado")

        # Parsear detalle_venta si viene como string o list desde psycopg2
        if isinstance(detalle_venta_json, str):
            grupos_list = json.loads(detalle_venta_json)
        else:
            grupos_list = detalle_venta_json

        # Reconstruir la estructura {precio: [numeros]} que necesita generar_recibo_pdf
        agrupado = {}
        for grupo in grupos_list:
            precio = float(grupo["precio"])
            numeros = grupo["numeros"]
            agrupado[precio] = numeros

        # Formatear fecha para el PDF
        fecha_str = fecha_hora.strftime("%d-%m-%Y %H:%M:%S")

        # Generar el PDF del recibo
        pdf_buffer = generar_recibo_pdf(
            num_recibo=num_recibo,
            fecha_emision=fecha_str,
            cliente=cliente,
            agrupado=agrupado,
            total=float(total),
            cierre=cierre,
            vendedor=vendedor
        )

        return StreamingResponse(
            pdf_buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=recibo_{num_recibo}.pdf"}
        )

    except Exception as e:
        if conn:
            conn.close()
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/logout")
async def logout(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token no proporcionado")
    
    token = authorization.replace("Bearer ", "")
    
    conn = None
    try:
        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        cursor = conn.cursor()
        cursor.execute("SET TIMEZONE = 'America/Managua'")
        
        # Marcar la sesión como inactiva
        cursor.execute("""
            UPDATE sesiones_activas
            SET activo = FALSE
            WHERE token = %s AND activo = TRUE
        """, (token,))
        
        # Si no se actualizó ninguna fila, el token no existía o ya estaba inactivo
        if cursor.rowcount == 0:
            conn.close()
            raise HTTPException(status_code=404, detail="Sesión no encontrada o ya cerrada")
        
        conn.commit()
        conn.close()
        
        return {"detail": "Sesión cerrada exitosamente"}
        
    except Exception as e:
        if conn:
            conn.rollback()
            conn.close()
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/tablero-estado")
async def tablero_estado(
    authorization: str = Header(None),
    fecha: str = None,
    cierre: str = None
):
    # Validar token
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token no proporcionado")
    token = authorization.replace("Bearer ", "")
    id_usuario, _ = await validar_token(token)

    conn = None
    try:
        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        cursor = conn.cursor()
        cursor.execute("SET TIMEZONE = 'America/Managua'")

        # Obtener el porcentaje de beneficio del usuario
        cursor.execute("SELECT porcentaje_beneficio FROM usuarios WHERE id_usuario = %s", (id_usuario,))
        resultado_porcentaje = cursor.fetchone()
        porcentaje_beneficio = float(resultado_porcentaje[0]) if resultado_porcentaje else 0.0

        # 1. Determinar fecha y cierre
        managua_tz = timezone(timedelta(hours=-6))
        ahora = datetime.now(managua_tz)

        if fecha:
            fecha_consulta = datetime.strptime(fecha, "%Y-%m-%d").date()
        else:
            fecha_consulta = ahora.date()

        if cierre:
            cierre_consulta = cierre
        else:
            cierre_consulta = calcular_cierre(ahora.hour)

        # 2. Consulta SQL: Si el cierre empieza con "Cierre Domingo", ignorar el filtro de fecha
        if cierre_consulta.startswith("Cierre Domingo"):
            cursor.execute("""
                SELECT 
                    num_individual AS numero,
                    SUM((detalle->>'precio')::numeric) AS monto_total
                FROM ventas v,
                LATERAL jsonb_array_elements(v.detalle_venta) AS detalle,
                LATERAL jsonb_array_elements_text(detalle->'numeros') AS num_individual
                WHERE v.cierre_asignado = %s
                  AND v.id_usuario = %s
                GROUP BY num_individual
            """, (cierre_consulta, id_usuario))
        else:
            cursor.execute("""
                SELECT 
                    num_individual AS numero,
                    SUM((detalle->>'precio')::numeric) AS monto_total
                FROM ventas v,
                LATERAL jsonb_array_elements(v.detalle_venta) AS detalle,
                LATERAL jsonb_array_elements_text(detalle->'numeros') AS num_individual
                WHERE v.cierre_asignado = %s
                  AND v.id_usuario = %s
                  AND DATE(v.fecha_hora AT TIME ZONE 'UTC' AT TIME ZONE 'America/Managua') = %s
                GROUP BY num_individual
            """, (cierre_consulta, id_usuario, fecha_consulta))

        filas = cursor.fetchall()
        conn.close()

        numeros = {}
        total_general = 0.0
        for num, monto in filas:
            numeros[num] = float(monto)
            total_general += float(monto)

        return {
            "numeros": numeros,
            "total": total_general,
            "porcentaje_beneficio": porcentaje_beneficio
        }

    except Exception as e:
        if conn:
            conn.close()
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/reporte-ventas-cliente")
async def reporte_ventas_cliente(
    authorization: str = Header(None),
    fecha_inicio: str = None,
    fecha_fin: str = None,
    cliente_filtro: str = None,
    numero_filtro: str = None,
    cierre_filtro: str = None  # <-- NUEVO PARÁMETRO

):
    # Validar token
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token no proporcionado")
    token = authorization.replace("Bearer ", "")
    id_usuario, _ = await validar_token(token)

    conn = None
    try:
        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        cursor = conn.cursor()
        cursor.execute("SET TIMEZONE = 'America/Managua'")

        # Obtener el porcentaje de beneficio del usuario
        cursor.execute("SELECT porcentaje_beneficio FROM usuarios WHERE id_usuario = %s", (id_usuario,))
        porcentaje_beneficio = float(cursor.fetchone()[0] or 0)

        # 1. Determinar rango de fechas
        managua_tz = timezone(timedelta(hours=-6))
        hoy = datetime.now(managua_tz).date()

        if fecha_inicio:
            fecha_inicio_dt = datetime.strptime(fecha_inicio, "%Y-%m-%d").date()
        else:
            fecha_inicio_dt = hoy

        if fecha_fin:
            fecha_fin_dt = datetime.strptime(fecha_fin, "%Y-%m-%d").date()
        else:
            fecha_fin_dt = hoy

        # 2. Construir la consulta SQL base (Sin GROUP BY, para traer el detalle exacto de cada venta)
        sql = """
            SELECT 
                v.num_recibo,
                v.cliente,
                v.cierre_asignado,
                v.fecha_hora,
                v.detalle_venta,
                v.cantidad AS total_numeros,
                v.total AS total_monto
            FROM ventas v
            WHERE v.id_usuario = %s
              AND DATE(v.fecha_hora AT TIME ZONE 'UTC' AT TIME ZONE 'America/Managua') BETWEEN %s AND %s
        """
        params = [id_usuario, fecha_inicio_dt, fecha_fin_dt]

        # 3. Filtro por cliente (ILIKE)
        if cliente_filtro and cliente_filtro.strip() != "":
            sql += " AND v.cliente ILIKE %s"
            params.append(f"%{cliente_filtro.strip()}%")

        # 4. Filtro por número (búsqueda dentro del JSONB detalle_venta)
        if numero_filtro and numero_filtro.strip() != "":
            sql += """
                AND EXISTS (
                    SELECT 1
                    FROM jsonb_array_elements(v.detalle_venta) AS detalle
                    CROSS JOIN jsonb_array_elements_text(detalle->'numeros') AS num_individual
                    WHERE num_individual = %s
                )
            """
            params.append(numero_filtro.strip())

        # 5. NUEVO: Filtro por cierre
        if cierre_filtro and cierre_filtro.strip() != "":
            sql += " AND v.cierre_asignado = %s"
            params.append(cierre_filtro.strip())

        # 6. Completar la consulta (Ordenar por fecha, la más reciente primero)
        sql += " ORDER BY v.fecha_hora DESC"

        cursor.execute(sql, params)
        filas = cursor.fetchall()
        conn.close()

        # 7. Formatear respuesta
        resultado = []
        total_general = 0.0

        for num_recibo, cliente, cierre, fecha_hora, detalle_json, total_numeros, total_monto in filas:
            total_general += float(total_monto)
            
            # Construir el texto de desglose (ej. "2 de 50, 3 de 70")
            desglose_texto = ""
            if detalle_json:
                # Si psycopg2 lo trae como string, lo pasamos a dict, si ya es dict lo usamos
                detalle = json.loads(detalle_json) if isinstance(detalle_json, str) else detalle_json
                partes = []
                for grupo in detalle:
                    cant = len(grupo["numeros"])
                    precio = grupo["precio"]
                    # Formatear el precio para que no muestre .00 si es entero
                    precio_str = int(precio) if float(precio).is_integer() else precio
                    partes.append(f"{cant} nmros de {precio_str}")
                desglose_texto = ", ".join(partes)
            else:
                desglose_texto = str(total_numeros) # Respaldo por si no hay detalle

            resultado.append({
                "num_recibo": num_recibo,
                "cliente": cliente,
                "cierre": cierre,
                "fecha_hora": fecha_hora.strftime("%d-%m-%Y %I:%M %p"),
                "desglose": desglose_texto, # <--- Enviamos el texto armado
                "total_numeros": int(total_numeros),
                "total_monto": float(total_monto)
            })

        beneficio_general = total_general * (porcentaje_beneficio / 100.0)

        # Retornamos un objeto con las ventas y los totales globales
        return {
            "ventas": resultado,
            "total_general": total_general,
            "porcentaje_beneficio": porcentaje_beneficio,
            "beneficio_general": beneficio_general
        }

    except Exception as e:
        if conn:
            conn.close()
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/reporte-ventas-cliente-pdf")
async def reporte_ventas_cliente_pdf(
    authorization: str = Header(None),
    fecha_inicio: str = None,
    fecha_fin: str = None
):
    # Validar token
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token no proporcionado")
    token = authorization.replace("Bearer ", "")
    id_usuario, _ = await validar_token(token)

    conn = None
    try:
        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        cursor = conn.cursor()
        cursor.execute("SET TIMEZONE = 'America/Managua'")

        # Obtener el porcentaje de beneficio del usuario
        cursor.execute("SELECT porcentaje_beneficio FROM usuarios WHERE id_usuario = %s", (id_usuario,))
        porcentaje_beneficio = float(cursor.fetchone()[0] or 0)

        # 1. Determinar rango de fechas
        managua_tz = timezone(timedelta(hours=-6))
        hoy = datetime.now(managua_tz).date()

        if fecha_inicio:
            fecha_inicio_dt = datetime.strptime(fecha_inicio, "%Y-%m-%d").date()
        else:
            fecha_inicio_dt = hoy

        if fecha_fin:
            fecha_fin_dt = datetime.strptime(fecha_fin, "%Y-%m-%d").date()
        else:
            fecha_fin_dt = hoy

        # 2. Consulta SQL: Detalle exacto de ventas, sin agrupar
        cursor.execute("""
            SELECT 
                cliente,
                cierre_asignado,
                fecha_hora,
                detalle_venta,  -- <-- AGREGADO
                cantidad AS total_numeros,
                total AS total_monto
            FROM ventas
            WHERE id_usuario = %s
              AND DATE(fecha_hora AT TIME ZONE 'UTC' AT TIME ZONE 'America/Managua') BETWEEN %s AND %s
            ORDER BY fecha_hora DESC
        """, (id_usuario, fecha_inicio_dt, fecha_fin_dt))

        filas = cursor.fetchall()
        conn.close()

        # 3. Generar PDF
        buffer = io.BytesIO()
        c = canvas.Canvas(buffer, pagesize=letter)
        width, height = letter

        # Título
        c.setFont("Helvetica-Bold", 18)
        c.drawCentredString(width / 2, height - 50, "Reporte de Ventas por Cliente")

        # Fechas
        c.setFont("Helvetica", 12)
        c.drawString(50, height - 80, f"Desde: {fecha_inicio_dt.strftime('%d/%m/%Y')}")
        c.drawString(250, height - 80, f"Hasta: {fecha_fin_dt.strftime('%d/%m/%Y')}")

        # Encabezados de tabla
        y = height - 120
        c.setFont("Helvetica-Bold", 12)
        c.drawString(50, y, "Cliente")
        c.drawString(150, y, "Fecha/Hora") # NUEVA
        c.drawString(260, y, "Cierre")
        c.drawString(380, y, "Desglose")
        c.drawString(480, y, "Total L.")
        c.line(50, y - 5, 550, y - 5)

        # Datos
        y -= 25
        c.setFont("Helvetica", 11)
        total_general = 0

        for cliente, cierre, fecha_hora, detalle_json, total_numeros, total_monto in filas:
            # Si estamos cerca del borde inferior, creamos una nueva página
            if y < 60:
                c.showPage()
                y = height - 50
                c.setFont("Helvetica", 11)

            # Formatear la fecha
            fecha_str = fecha_hora.strftime("%d-%m-%Y %H:%M")

            # Procesar el desglose
            desglose_texto = ""
            if detalle_json:
                detalle = json.loads(detalle_json) if isinstance(detalle_json, str) else detalle_json
                partes = []
                for grupo in detalle:
                    cant = len(grupo["numeros"])
                    precio = grupo["precio"]
                    precio_str = int(precio) if float(precio).is_integer() else precio
                    partes.append(f"{cant} de {precio_str}")
                desglose_texto = ", ".join(partes)
            else:
                desglose_texto = str(total_numeros)

            # Dibujar los datos principales
            c.drawString(50, y, cliente[:20])          
            c.drawString(150, y, fecha_str)            
            c.drawString(260, y, cierre[:20])          

            # Lógica mejorada para dividir el desglose
            # Si el texto supera los 25 caracteres, lo dividimos en dos líneas
            if len(desglose_texto) > 25:
                corte = desglose_texto.rfind(',', 0, 25)
                if corte == -1:
                    corte = 25 
                
                linea1 = desglose_texto[:corte]
                linea2 = desglose_texto[corte:].lstrip(', ')
                
                c.drawString(370, y, linea1)           # Primera línea en la coordenada X=370
                c.drawString(370, y - 12, linea2)      # Segunda línea más abajo
            else:
                c.drawString(370, y, desglose_texto)   # Si es corto, una sola línea

            # Dibujar el monto total alineado a la derecha (X=550)
            c.drawRightString(550, y, f"{total_monto:.2f}") 
            
            total_general += total_monto
            
            # Bajar el puntero Y (si hubo dos líneas en el desglose, bajamos más para no montar la siguiente fila)
            if len(desglose_texto) > 25:
                y -= 30
            else:
                y -= 20

        # Total general y Beneficio
        y -= 10
        c.setFont("Helvetica-Bold", 12)
        c.line(50, y - 5, 550, y - 5)
        
        beneficio_general = float(total_general) * (float(porcentaje_beneficio) / 100.0)
        
        c.drawString(300, y, "TOTAL GENERAL")
        c.drawString(450, y, f"{float(total_general):.2f}")
        
        y -= 20
        c.setFont("Helvetica-Bold", 12)
        c.drawString(300, y, f"BENEFICIO ({float(porcentaje_beneficio):.2f}%)")
        c.drawString(450, y, f"{float(beneficio_general):.2f}")

        c.save()
        buffer.seek(0)

        return StreamingResponse(
            buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=reporte_ventas_{fecha_inicio_dt.strftime('%Y%m%d')}_a_{fecha_fin_dt.strftime('%Y%m%d')}.pdf"}
        )

    except Exception as e:
        if conn:
            conn.close()
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/reporte-cierre")
async def reporte_cierre(
    authorization: str = Header(None),
    fecha: str = None,
    cierre: str = None
):
    # Validar token
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token no proporcionado")
    token = authorization.replace("Bearer ", "")
    id_usuario, nombre_vendedor = await validar_token(token)

    conn = None
    try:
        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        cursor = conn.cursor()
        cursor.execute("SET TIMEZONE = 'America/Managua'")

        # 1. Obtener el porcentaje de beneficio del usuario
        cursor.execute("SELECT porcentaje_beneficio FROM usuarios WHERE id_usuario = %s", (id_usuario,))
        resultado_porcentaje = cursor.fetchone()
        porcentaje_beneficio = float(resultado_porcentaje[0]) if resultado_porcentaje else 0.0

        # 2. Determinar fecha y cierre
        managua_tz = timezone(timedelta(hours=-6))
        ahora = datetime.now(managua_tz)

        if fecha:
            fecha_consulta = datetime.strptime(fecha, "%Y-%m-%d").date()
        else:
            fecha_consulta = ahora.date()

        if not cierre:
            raise HTTPException(status_code=400, detail="Debe seleccionar un cierre válido")

        # 3. Consulta SQL: Si el cierre empieza con "Cierre Domingo", ignorar el filtro de fecha
        if cierre.startswith("Cierre Domingo"):
            cursor.execute("""
                SELECT 
                    num_individual AS numero,
                    SUM((detalle->>'precio')::numeric) AS monto_total
                FROM ventas v,
                LATERAL jsonb_array_elements(v.detalle_venta) AS detalle,
                LATERAL jsonb_array_elements_text(detalle->'numeros') AS num_individual
                WHERE v.cierre_asignado = %s
                  AND v.id_usuario = %s
                GROUP BY num_individual
                ORDER BY num_individual ASC
            """, (cierre, id_usuario))
        else:
            cursor.execute("""
                SELECT 
                    num_individual AS numero,
                    SUM((detalle->>'precio')::numeric) AS monto_total
                FROM ventas v,
                LATERAL jsonb_array_elements(v.detalle_venta) AS detalle,
                LATERAL jsonb_array_elements_text(detalle->'numeros') AS num_individual
                WHERE v.cierre_asignado = %s
                  AND v.id_usuario = %s
                  AND DATE(v.fecha_hora AT TIME ZONE 'UTC' AT TIME ZONE 'America/Managua') = %s
                GROUP BY num_individual
                ORDER BY num_individual ASC
            """, (cierre, id_usuario, fecha_consulta))

        filas = cursor.fetchall()
        conn.close()

        # 4. Construir el diccionario de resultados
        numeros = {}
        total_general = 0.0
        for num, monto in filas:
            numeros[num] = float(monto)
            total_general += float(monto)

        # 5. Calcular el beneficio del vendedor
        monto_beneficio = total_general * (porcentaje_beneficio / 100.0)

        # 6. Asegurar que todos los números del 00 al 99 estén presentes (con 0 si no hay ventas)
        for i in range(100):
            num_str = f"{i:02d}"
            if num_str not in numeros:
                numeros[num_str] = 0.0

        # 7. Ordenar los números
        numeros_ordenados = {k: numeros[k] for k in sorted(numeros.keys())}

        return {
            "vendedor": nombre_vendedor,
            "cierre": cierre,
            "fecha": fecha_consulta.strftime("%d-%m-%Y"),
            "numeros": numeros_ordenados,
            "total": total_general,
            "porcentaje_beneficio": porcentaje_beneficio,
            "monto_beneficio": monto_beneficio
        }

    except Exception as e:
        if conn:
            conn.close()
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/reporte-cierre-pdf")
async def reporte_cierre_pdf(
    authorization: str = Header(None),
    fecha: str = None,
    cierre: str = None
):
    # Validar token
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token no proporcionado")
    token = authorization.replace("Bearer ", "")
    id_usuario, nombre_vendedor = await validar_token(token)

    conn = None
    try:
        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        cursor = conn.cursor()
        cursor.execute("SET TIMEZONE = 'America/Managua'")

        # 1. Obtener el porcentaje de beneficio del usuario
        cursor.execute("SELECT porcentaje_beneficio FROM usuarios WHERE id_usuario = %s", (id_usuario,))
        resultado_porcentaje = cursor.fetchone()
        porcentaje_beneficio = float(resultado_porcentaje[0]) if resultado_porcentaje else 0.0

        # 2. Determinar fecha y cierre
        managua_tz = timezone(timedelta(hours=-6))
        ahora = datetime.now(managua_tz)

        if fecha:
            fecha_consulta = datetime.strptime(fecha, "%Y-%m-%d").date()
        else:
            fecha_consulta = ahora.date()

        if not cierre:
            conn.close()
            raise HTTPException(status_code=400, detail="Debe seleccionar un cierre válido")

        # 3. Consulta SQL: Si el cierre empieza con "Cierre Domingo", ignorar el filtro de fecha
        if cierre.startswith("Cierre Domingo"):
            cursor.execute("""
                SELECT 
                    num_individual AS numero,
                    SUM((detalle->>'precio')::numeric) AS monto_total
                FROM ventas v,
                LATERAL jsonb_array_elements(v.detalle_venta) AS detalle,
                LATERAL jsonb_array_elements_text(detalle->'numeros') AS num_individual
                WHERE v.cierre_asignado = %s
                  AND v.id_usuario = %s
                GROUP BY num_individual
                ORDER BY num_individual ASC
            """, (cierre, id_usuario))
        else:
            cursor.execute("""
                SELECT 
                    num_individual AS numero,
                    SUM((detalle->>'precio')::numeric) AS monto_total
                FROM ventas v,
                LATERAL jsonb_array_elements(v.detalle_venta) AS detalle,
                LATERAL jsonb_array_elements_text(detalle->'numeros') AS num_individual
                WHERE v.cierre_asignado = %s
                  AND v.id_usuario = %s
                  AND DATE(v.fecha_hora AT TIME ZONE 'UTC' AT TIME ZONE 'America/Managua') = %s
                GROUP BY num_individual
                ORDER BY num_individual ASC
            """, (cierre, id_usuario, fecha_consulta))

        filas = cursor.fetchall()
        conn.close()

        # 4. Construir diccionario de números y calcular total
        numeros = {}
        total_general = 0.0
        for num, monto in filas:
            numeros[num] = float(monto)
            total_general += float(monto)

        # 5. Calcular el beneficio del vendedor
        monto_beneficio = total_general * (porcentaje_beneficio / 100.0)

        # 6. Generar PDF
        buffer = io.BytesIO()
        c = canvas.Canvas(buffer, pagesize=letter)
        width, height = letter

        color_oro = (0.85, 0.65, 0.13)
        color_oscuro = (0.15, 0.15, 0.15)
        color_gris = (0.4, 0.4, 0.4)
        color_verde_oscuro = (0.10, 0.35, 0.20)

        c.setStrokeColor(color_oro)
        c.setLineWidth(2)
        c.line(50, height - 50, width - 50, height - 50)

        c.setFont("Helvetica-Bold", 18)
        c.setFillColor(color_oscuro)
        c.drawCentredString(width / 2, height - 80, "REPORTE DE CIERRE")

        c.setFont("Helvetica", 10)
        c.setFillColor(color_gris)
        c.drawCentredString(width / 2, height - 100, f"Generado el {datetime.now(managua_tz).strftime('%d-%m-%Y %H:%M:%S')}")

        y = height - 140
        c.setFont("Helvetica-Bold", 11)
        c.setFillColor(color_oscuro)
        c.drawString(50, y, f"Vendedor: {nombre_vendedor}")
        c.drawString(250, y, f"Cierre: {cierre}")
        c.drawString(450, y, f"Fecha: {fecha_consulta.strftime('%d-%m-%Y')}")

        y -= 40
        c.setFont("Helvetica-Bold", 10)
        c.setFillColor(color_oscuro)
        c.drawString(50, y, "Número")
        c.drawRightString(width - 50, y, "Monto")

        c.setStrokeColor((0.8, 0.8, 0.8))
        c.setLineWidth(0.5)
        c.line(50, y - 5, width - 50, y - 5)

        y -= 20
        c.setFont("Helvetica", 10)
        for num, monto in sorted(numeros.items()):
            if y < 100:
                c.showPage()
                y = height - 50
                c.setFont("Helvetica", 10)
            
            c.drawString(50, y, num)
            if monto > 0:
                c.drawRightString(width - 50, y, f"L. {monto:.2f}")
            y -= 15

        y -= 15
        c.setStrokeColor(color_oro)
        c.setLineWidth(1)
        c.line(50, y - 5, width - 50, y - 5)

        y -= 15
        c.setFont("Helvetica-Bold", 14)
        c.setFillColor(color_oscuro)
        c.drawString(50, y, "TOTAL DEL CIERRE:")
        c.setFont("Helvetica-Bold", 16)
        c.setFillColor(color_oro)
        c.drawRightString(width - 50, y, f"L. {total_general:.2f}")

        # === BENEFICIO DEL VENDEDOR ===
        y -= 30
        c.setStrokeColor(color_verde_oscuro)
        c.setLineWidth(1)
        c.line(50, y + 10, width - 50, y + 10)

        c.setFont("Helvetica-Bold", 14)
        c.setFillColor(color_oscuro)
        c.drawString(50, y - 10, "BENEFICIO DEL VENDEDOR:")
        c.setFont("Helvetica", 12)
        c.setFillColor(color_gris)
        c.drawString(50, y - 30, f"Porcentaje: {porcentaje_beneficio:.2f}%")
        c.setFont("Helvetica-Bold", 16)
        c.setFillColor(color_verde_oscuro)
        c.drawRightString(width - 50, y - 10, f"L. {monto_beneficio:.2f}")

        c.save()
        buffer.seek(0)

        return StreamingResponse(
            buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=reporte_cierre_{fecha_consulta.strftime('%Y%m%d')}_{cierre.replace(' ', '_')}.pdf"}
        )

    except Exception as e:
        if conn:
            conn.close()
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))
