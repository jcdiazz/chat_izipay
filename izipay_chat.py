"""
Chat Izipay – POC de asistente conversacional con IA generativa (Izi).

La interfaz tiene dos vistas:
- 📱 WhatsApp: simula lo que verá el comercio en el canal final
  (burbujas, formato de WhatsApp, menús y límites del canal).
- 🔍 Evaluador: muestra la respuesta original del modelo y el detalle técnico
  (traza, fuentes, flags, latencia y alertas de formato) para evaluar el POC.
"""

import base64
import csv
import html
import io
import json
import re
import time
import uuid
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
import streamlit as st

# ============================================================================
# Configuración general
# ============================================================================

LIMA_TZ = ZoneInfo("America/Lima")

ASSETS_DIR = Path(__file__).parent / "assets"
LOGO_PATH = ASSETS_DIR / "logo_izipay.png"
AVATAR_PATH = ASSETS_DIR / "avatar_izi.png"

API_BASE_URL = "https://dev-chat-izipay-postventa-genai-api-460336703195.us-central1.run.app"
API_HEADERS = {
    "Content-Type": "application/json",
    "token": "dev-chatpgt-token-xbpr435",
}
API_TIMEOUT_S = 90

VISTA_WHATSAPP = "📱 WhatsApp"
VISTA_EVALUADOR = "🔍 Evaluador"

MENSAJE_ERROR = (
    "Lo siento, no pude responder en este momento 😕. "
    "Por favor, intenta nuevamente en unos segundos."
)

# Límites del canal WhatsApp (Cloud API)
WA_MAX_CARACTERES = 4096        # límite duro de un mensaje de texto
WA_CARACTERES_RECOMENDADOS = 1000  # sobre esto, el mensaje cuesta leerlo en celular
WA_MAX_FILAS_LISTA = 10         # filas totales en un mensaje de lista
WA_MAX_TITULO_FILA = 24         # caracteres del título de una fila de lista
WA_MAX_BOTONES = 3              # botones de respuesta rápida por mensaje
WA_MAX_TITULO_BOTON = 20        # caracteres del título de un botón

# ----------------------------------------------------------------------------
# Temáticas: única fuente de verdad para menú, API y preguntas sugeridas.
#   endpoint        -> ruta de la API ("conversation" o "bloque2")
#   titulo_wa       -> título corto para el menú de WhatsApp (≤ 24 caracteres)
#   sugerencias     -> (texto del botón ≤ 20 caracteres, pregunta enviada)
# ----------------------------------------------------------------------------
TEMATICAS = {
    "app_izipay": {
        "nombre": "App Izipay",
        "icono": "📱",
        "endpoint": "conversation",
        "knowledge_store": "dev_izipay_index_apiz_azureopenai",
        "sugerencias": [
            ("Descargar la app", "¿Cómo descargo e ingreso a la App Izipay?"),
            ("Ver mis ventas", "¿Cómo veo mis ventas en la App Izipay?"),
            ("Olvidé mi contraseña", "Olvidé mi contraseña de la App Izipay, ¿qué hago?"),
        ],
    },
    "izipay_ya": {
        "nombre": "Izipay YA",
        "icono": "🚀",
        "endpoint": "conversation",
        "knowledge_store": "dev_izipay_index_izya_azureopenai",
        "sugerencias": [
            ("¿Qué es Izipay YA?", "¿Qué es Izipay YA y cómo funciona?"),
            ("Cómo afiliarme", "¿Cómo me afilio a Izipay YA?"),
            ("Costos y comisiones", "¿Cuáles son los costos y comisiones de Izipay YA?"),
        ],
    },
    "soporte_tecnico": {
        "nombre": "Soporte técnico",
        "icono": "🛠️",
        "endpoint": "conversation",
        "knowledge_store": "dev_izipay_index_sote_azureopenai",
        "sugerencias": [
            ("Mi POS no enciende", "Mi POS no enciende, ¿qué puedo hacer?"),
            ("POS sin conexión", "Mi POS no se conecta a internet, ¿cómo lo soluciono?"),
            ("No imprime voucher", "Mi POS no imprime el voucher, ¿qué hago?"),
        ],
    },
    "agente_izipay": {
        "nombre": "Agente Izipay",
        "icono": "🏪",
        "endpoint": "conversation",
        "knowledge_store": "dev_izipay_index_agiz_azureopenai",
        "sugerencias": [
            ("Sobre Agente Izipay", "¿Qué es Agente Izipay y qué operaciones puedo hacer?"),
            ("Cómo ser agente", "¿Cómo me convierto en Agente Izipay?"),
            ("Comisiones", "¿Cuánto gano como Agente Izipay?"),
        ],
    },
    "retiro_inmediato": {
        "nombre": "Retiro inmediato",
        "icono": "💸",
        "endpoint": "conversation",
        "knowledge_store": "dev_izipay_index_rein_azureopenai",
        "sugerencias": [
            ("¿Cómo funciona?", "¿Cómo funciona el retiro inmediato?"),
            ("Costo del retiro", "¿Cuánto cuesta hacer un retiro inmediato?"),
            ("Retiro no llegó", "Hice un retiro inmediato y no llegó a mi cuenta, ¿qué hago?"),
        ],
    },
    "arisale": {
        "nombre": "Arisale",
        "icono": "💳",
        "endpoint": "conversation",
        "knowledge_store": "dev_izipay_index_aris_azureopenai",
        "sugerencias": [
            ("¿Qué es Arisale?", "¿Qué es Arisale?"),
            ("Cómo empezar", "¿Cómo empiezo a usar Arisale?"),
            ("Beneficios", "¿Qué beneficios tiene Arisale para mi negocio?"),
        ],
    },
    "compra_estatus_pedido": {
        "nombre": "Compra o estatus de mi pedido",
        "titulo_wa": "Compra o estado pedido",
        "icono": "📦",
        "endpoint": "conversation",
        "knowledge_store": "dev_izipay_index_coes_azureopenai",
        "sugerencias": [
            ("Comprar un POS", "¿Cómo compro un POS Izipay?"),
            ("Estado de mi pedido", "¿Cómo veo el estado de mi pedido?"),
            ("Pedido demorado", "Mi pedido está demorando, ¿qué hago?"),
        ],
    },
    "ventas_abonos": {
        "nombre": "Mis ventas y abonos",
        "icono": "💰",
        "endpoint": "bloque2",
        "knowledge_store": "dev_izipay_index_veab_azureopenai",
        "sugerencias": [
            ("¿Cuándo me abonan?", "¿Cuándo me abonan mis ventas?"),
            ("Abono incompleto", "Me llegó un abono incompleto, ¿por qué?"),
            ("Consultar ventas", "¿Cómo consulto mis ventas del día?"),
        ],
    },
    "datos_comercio": {
        "nombre": "Mis datos de comercio",
        "icono": "🏢",
        "endpoint": "bloque2",
        "knowledge_store": "dev_izipay_index_daco_azureopenai",
        "sugerencias": [
            ("Cambiar mi cuenta", "¿Cómo cambio la cuenta bancaria donde me abonan?"),
            ("Actualizar datos", "¿Cómo actualizo los datos de mi comercio?"),
            ("Ver mis datos", "¿Dónde veo los datos registrados de mi comercio?"),
        ],
    },
    "productos_virtuales": {
        "nombre": "Otros productos virtuales",
        "titulo_wa": "Otros prod. virtuales",
        "icono": "🌐",
        "endpoint": "bloque2",
        "knowledge_store": "dev_izipay_index_prvi_azureopenai",
        "sugerencias": [
            ("¿Qué productos hay?", "¿Qué otros productos virtuales ofrece Izipay?"),
            ("Link de pago", "¿Cómo genero un link de pago?"),
            ("Cobro con QR", "¿Cómo cobro con QR?"),
        ],
    },
    "solicitud_contometros": {
        "nombre": "Solicitud de contómetros",
        "titulo_wa": "Solicitud contómetros",
        "icono": "📄",
        "endpoint": "bloque2",
        "knowledge_store": "dev_izipay_index_soco_azureopenai",
        "sugerencias": [
            ("Solicitar contómetro", "¿Cómo solicito un contómetro?"),
            ("Requisitos", "¿Qué requisitos necesito para solicitar contómetros?"),
            ("Estado de solicitud", "¿Cómo veo el estado de mi solicitud de contómetros?"),
        ],
    },
}

# Agrupación para el POC. WhatsApp admite máx. 10 filas por mensaje de lista,
# por eso el menú es de dos niveles: categoría -> temática.
# En la solución final la temática se resolverá por detección de intención.
CATEGORIAS = {
    "Mis ventas y pagos": ["ventas_abonos", "retiro_inmediato"],
    "Mi POS y soporte": ["soporte_tecnico", "solicitud_contometros"],
    "Mi comercio": ["datos_comercio", "compra_estatus_pedido"],
    "Productos Izipay": ["app_izipay", "izipay_ya", "agente_izipay", "arisale", "productos_virtuales"],
}

CSAT_OPCIONES = [
    ("😊 Me ayudó", "me_ayudo"),
    ("😐 Más o menos", "regular"),
    ("😞 No me ayudó", "no_me_ayudo"),
]


def titulo_wa(clave):
    tematica = TEMATICAS[clave]
    return tematica.get("titulo_wa", tematica["nombre"])


def etiqueta_tematica(clave):
    return f"{TEMATICAS[clave]['icono']} {TEMATICAS[clave]['nombre']}"


def validar_configuracion():
    """Falla al iniciar si el menú no se puede llevar tal cual a WhatsApp."""
    asignadas = [t for tematicas in CATEGORIAS.values() for t in tematicas]
    if sorted(asignadas) != sorted(TEMATICAS):
        raise ValueError("Cada temática debe pertenecer a exactamente una categoría.")
    if len(CATEGORIAS) > WA_MAX_FILAS_LISTA:
        raise ValueError(f"WhatsApp admite máx. {WA_MAX_FILAS_LISTA} categorías por lista.")
    for categoria, tematicas in CATEGORIAS.items():
        if len(categoria) > WA_MAX_TITULO_FILA:
            raise ValueError(f"Categoría '{categoria}' supera {WA_MAX_TITULO_FILA} caracteres.")
        if len(tematicas) > WA_MAX_FILAS_LISTA:
            raise ValueError(f"Categoría '{categoria}' supera {WA_MAX_FILAS_LISTA} temáticas.")
    for clave, tematica in TEMATICAS.items():
        if len(titulo_wa(clave)) > WA_MAX_TITULO_FILA:
            raise ValueError(f"Título WhatsApp de '{clave}' supera {WA_MAX_TITULO_FILA} caracteres.")
        if len(tematica["sugerencias"]) > WA_MAX_BOTONES:
            raise ValueError(f"'{clave}' tiene más de {WA_MAX_BOTONES} sugerencias.")
        for boton, _ in tematica["sugerencias"]:
            if len(boton) > WA_MAX_TITULO_BOTON:
                raise ValueError(f"Botón '{boton}' supera {WA_MAX_TITULO_BOTON} caracteres.")


validar_configuracion()


# ============================================================================
# API de Izipay
# ============================================================================

def construir_payload(pregunta, user_id, session_id, tematica):
    return {
        "question": pregunta,
        "metadata": {
            "userId": user_id,
            "channelType": "Demo-Web",
            "sessionId": session_id,
        },
        "configuration": {
            "business_case": "Asistente virtual de Izipay",
            "prompt_params": {
                "assistant_name": "Izi",
                "assistant_role": "el experto digital en soluciones de pago",
                "company_name": "Izipay",
                "company_activity": "proveer las mejores soluciones de pago del mercado, incluyendo terminales POS (Izi Smart, Izi Jr), cobros online y gestión de ventas para emprendedores y empresas.",
                "company_mission": "Empoderar a los negocios con respuestas rápidas, fáciles de entender y soluciones efectivas.",
                "conversation_purpose": "Resolver dudas sobre el funcionamiento de los POS, tasas, afiliación y soporte técnico básico. Tu meta es que el usuario sienta que usar Izipay es fácil ('Izi').",
            },
            "config_params": {
                "maxMinutes": "None",
                "temperature": 0.3,
                "k_top_retrieval": 3,
            },
            "knowledge_stores": [TEMATICAS[tematica]["knowledge_store"]],
        },
    }


def call_api(pregunta, user_id, session_id, tematica):
    """Llama a la API y devuelve siempre un dict con `ok` y `latencia` (segundos)."""
    endpoint = f"{API_BASE_URL}/{TEMATICAS[tematica]['endpoint']}"
    inicio = time.perf_counter()

    def fallo(detalle):
        return {"ok": False, "error": detalle, "latencia": time.perf_counter() - inicio}

    try:
        response = requests.post(
            endpoint,
            headers=API_HEADERS,
            json=construir_payload(pregunta, user_id, session_id, tematica),
            timeout=API_TIMEOUT_S,
        )
        if response.status_code != 200:
            return fallo(f"Error API: {response.status_code} - {response.text[:1000]}")
        result = response.json()
    except requests.exceptions.Timeout:
        return fallo(f"La API no respondió en {API_TIMEOUT_S} s (timeout).")
    except requests.exceptions.RequestException as e:
        return fallo(f"Error de conexión: {e}")
    except ValueError:
        return fallo("La API respondió con un contenido que no es JSON válido.")
    except Exception as e:  # noqa: BLE001 – en un POC preferimos mostrar el error que caer
        return fallo(f"Error inesperado: {e}")

    return {
        "ok": True,
        "answer": result.get("answer") or "Sin respuesta disponible",
        "trace": result.get("trace", ""),
        "trace_description": result.get("trace_description", ""),
        "satisfaction": result.get("satisfaction", ""),
        "transfer": result.get("transfer", ""),
        "finish": result.get("finish", ""),
        "citations": result.get("citations") or [],
        "latencia": time.perf_counter() - inicio,
        "raw_response": result,
    }


def es_verdadero(valor):
    """Interpreta los flags del backend, que pueden llegar como bool, número o texto."""
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)):
        return valor != 0
    if isinstance(valor, str):
        return valor.strip().lower() in {"true", "1", "si", "sí", "yes", "y"}
    return False


# ============================================================================
# Formato WhatsApp
# ============================================================================

_RE_SEPARADOR_TABLA = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$")
_RE_LINEA_HORIZONTAL = re.compile(r"^([-*_])(\s*\1){2,}$")
_RE_ENCABEZADO = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")
_RE_LINK_MD = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def md_a_whatsapp(texto):
    """Convierte el Markdown típico de un LLM al formato que interpreta WhatsApp."""
    lineas = []
    for linea in texto.splitlines():
        limpia = linea.strip()
        es_separador_tabla = "-" in limpia and _RE_SEPARADOR_TABLA.match(limpia)
        if _RE_LINEA_HORIZONTAL.match(limpia) or es_separador_tabla:
            continue
        if limpia.startswith("|") and limpia.endswith("|") and len(limpia) > 1:
            celdas = [c.strip() for c in limpia.strip("|").split("|")]
            lineas.append("• " + " — ".join(c for c in celdas if c))
            continue
        encabezado = _RE_ENCABEZADO.match(linea)
        if encabezado:
            lineas.append(f"*{encabezado.group(1).strip('*').strip()}*")
            continue
        lineas.append(re.sub(r"^(\s*)[*+-]\s+", r"\1• ", linea))

    salida = "\n".join(lineas)
    salida = re.sub(r"\*\*(.+?)\*\*", r"*\1*", salida)
    salida = re.sub(r"__(.+?)__", r"*\1*", salida)
    salida = _RE_LINK_MD.sub(r"\1: \2", salida)
    salida = re.sub(r"\n{3,}", "\n\n", salida)
    return salida.strip()


def whatsapp_a_html(texto):
    """Renderiza el formato de WhatsApp (*negrita*, _cursiva_, ~tachado~) como HTML seguro."""
    t = html.escape(texto)
    t = re.sub(r"```(.+?)```", r"<code>\1</code>", t, flags=re.S)
    t = re.sub(r"(?<![\w*])\*(?=\S)([^*\n]*?\S)\*(?![\w*])", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w_])_(?=\S)([^_\n]*?\S)_(?![\w_])", r"<i>\1</i>", t)
    t = re.sub(r"(?<![\w~])~(?=\S)([^~\n]*?\S)~(?![\w~])", r"<s>\1</s>", t)
    t = re.sub(r"(https?://[^\s<]+)", r'<a href="\1" target="_blank" rel="noopener">\1</a>', t)
    return t.replace("\n", "<br>")


def revisar_formato_whatsapp(texto):
    """Devuelve alertas sobre lo que no se verá bien (o no cabe) en WhatsApp."""
    alertas = []
    largo = len(md_a_whatsapp(texto))
    if largo > WA_MAX_CARACTERES:
        alertas.append(f"Supera el límite de WhatsApp ({largo:,} de {WA_MAX_CARACTERES:,} caracteres): habría que dividirlo.")
    elif largo > WA_CARACTERES_RECOMENDADOS:
        alertas.append(f"Mensaje largo ({largo:,} caracteres): en celular conviene no pasar de ~{WA_CARACTERES_RECOMENDADOS:,}.")
    if re.search(r"^\s{0,3}#{1,6}\s", texto, flags=re.M):
        alertas.append("Usa encabezados Markdown (#), que WhatsApp no interpreta.")
    if "**" in texto:
        alertas.append("Usa **negrita** de Markdown; en WhatsApp la negrita es *así*.")
    if re.search(r"^\s*\|.*\|\s*$", texto, flags=re.M):
        alertas.append("Contiene tablas, que WhatsApp no puede mostrar.")
    if _RE_LINK_MD.search(texto):
        alertas.append("Contiene enlaces [texto](url); WhatsApp solo muestra la URL.")
    return [a.replace(",", ".") for a in alertas]  # separador de miles en español


# ============================================================================
# Estado de la sesión
# ============================================================================

def ahora():
    return datetime.now(LIMA_TZ)


def nuevo_id(prefijo):
    return f"{prefijo}-{ahora().strftime('%Y%m%d%H%M%S')}"


def crear_mensaje(role, content, **extra):
    return {
        "id": uuid.uuid4().hex[:10],
        "role": role,  # "user" | "assistant" | "evento"
        "content": content,
        "timestamp": ahora().strftime("%H:%M"),
        "tematica": st.session_state.tematica,
        **extra,
    }


def mensaje_bienvenida():
    nombre = TEMATICAS[st.session_state.tematica]["nombre"]
    return crear_mensaje(
        "assistant",
        f"¡Hola! 👋 Soy *Izi*, tu asistente virtual de Izipay.\n"
        f"Puedo ayudarte con tus consultas sobre *{nombre}*. "
        f"Elige una opción o escríbeme tu pregunta.",
        tipo="bienvenida",
    )


def iniciar_estado():
    ss = st.session_state
    ss.setdefault("user_id", nuevo_id("USER"))
    ss.setdefault("session_id", nuevo_id("SESSION"))
    ss.setdefault("tematica", "app_izipay")
    ss.setdefault("vista", VISTA_WHATSAPP)
    if "messages" not in ss:
        ss.messages = [mensaje_bienvenida()]


def buscar_mensaje(msg_id):
    return next((m for m in st.session_state.messages if m["id"] == msg_id), None)


# --- Callbacks (se ejecutan antes del siguiente render) ---------------------

def cambiar_tematica(clave):
    ss = st.session_state
    if clave == ss.tematica:
        return
    ss.tematica = clave
    # Sin conversación todavía: basta con actualizar la bienvenida.
    if not any(m["role"] == "user" for m in ss.messages):
        ss.messages = [mensaje_bienvenida()]
        return
    # Con conversación: se mantiene el historial y se marca el cambio.
    evento = crear_mensaje("evento", f"Cambiaste a {etiqueta_tematica(clave)}", tipo="cambio_tematica")
    if ss.messages[-1].get("tipo") == "cambio_tematica":
        ss.messages[-1] = evento  # evita separadores seguidos si se cambia varias veces
    else:
        ss.messages.append(evento)


def nueva_conversacion():
    st.session_state.session_id = nuevo_id("SESSION")
    st.session_state.messages = [mensaje_bienvenida()]
    st.session_state.pop("pendiente", None)


def nuevo_usuario():
    st.session_state.user_id = nuevo_id("USER")
    nueva_conversacion()


def enviar_sugerencia(pregunta):
    st.session_state.pendiente = {"pregunta": pregunta, "nuevo": True}


def reintentar(msg_id):
    msg = buscar_mensaje(msg_id)
    if msg is None:
        return
    st.session_state.messages.remove(msg)
    st.session_state.pendiente = {"pregunta": msg["pregunta"], "nuevo": False}


def guardar_feedback(msg_id):
    msg = buscar_mensaje(msg_id)
    if msg is not None:
        msg["feedback"] = st.session_state.get(f"fb_{msg_id}")


def guardar_comentario(msg_id):
    msg = buscar_mensaje(msg_id)
    if msg is not None:
        msg["comentario"] = st.session_state.get(f"fbc_{msg_id}", "").strip()


def guardar_csat(msg_id, valor):
    msg = buscar_mensaje(msg_id)
    if msg is not None:
        msg["csat"] = valor


# ============================================================================
# Exportación (evaluación del POC)
# ============================================================================

def filas_evaluacion(mensajes):
    etiquetas_csat = dict((v, k) for k, v in CSAT_OPCIONES)
    filas = []
    for m in mensajes:
        if m.get("tipo") not in ("respuesta", "error"):
            continue
        meta = m.get("meta", {})
        filas.append({
            "hora": m["timestamp"],
            "tematica": TEMATICAS[m["tematica"]]["nombre"],
            "pregunta": m.get("pregunta", ""),
            "respuesta": m["content"] if m["tipo"] == "respuesta" else "",
            "error": m.get("error_detalle", ""),
            "latencia_s": round(m.get("latencia", 0), 2),
            "caracteres": len(m["content"]) if m["tipo"] == "respuesta" else "",
            "util": {1: "si", 0: "no"}.get(m.get("feedback"), ""),
            "comentario": m.get("comentario", ""),
            "csat": etiquetas_csat.get(m.get("csat"), ""),
            "derivar": meta.get("transfer", ""),
            "finalizar": meta.get("finish", ""),
            "satisfaccion": meta.get("satisfaction", ""),
            "traza": meta.get("trace", ""),
        })
    return filas


def exportar_csv(mensajes):
    filas = filas_evaluacion(mensajes)
    buffer = io.StringIO()
    if filas:
        writer = csv.DictWriter(buffer, fieldnames=list(filas[0]))
        writer.writeheader()
        writer.writerows(filas)
    return buffer.getvalue().encode("utf-8-sig")  # BOM para que Excel lea las tildes


def exportar_json(mensajes):
    datos = {
        "user_id": st.session_state.user_id,
        "session_id": st.session_state.session_id,
        "exportado": ahora().isoformat(),
        "mensajes": mensajes,
    }
    return json.dumps(datos, ensure_ascii=False, indent=2, default=str).encode("utf-8")


# ============================================================================
# Estilos
# ============================================================================

@lru_cache(maxsize=4)
def imagen_base64(ruta):
    ruta = Path(ruta)
    return base64.b64encode(ruta.read_bytes()).decode() if ruta.exists() else ""


def aplicar_estilos(vista):
    ancho = "30rem" if vista == VISTA_WHATSAPP else "50rem"
    st.markdown(
        f"""<style>
/* Ancho del área principal: celular en WhatsApp, más amplio en Evaluador */
[data-testid="stMainBlockContainer"], .block-container {{ max-width: {ancho}; padding-top: 2.5rem; }}
[data-testid="stBottomBlockContainer"] {{ max-width: {ancho}; }}

/* Marca */
.badge-poc {{ display:inline-block; background:#D7F100; color:#333333; font-size:.75rem;
  font-weight:600; padding:.15rem .6rem; border-radius:999px; letter-spacing:.02em; }}
.seccion-menu {{ font-size:.75rem; font-weight:600; color:#5F6368; text-transform:uppercase;
  letter-spacing:.04em; margin:.4rem 0 0; }}
[class*="st-key-menu_"] [data-testid="stMarkdownContainer"] {{ margin-bottom:0; }}

/* ---- Simulador WhatsApp ---- */
.st-key-wa_telefono {{ gap:0; border-radius:16px; overflow:hidden;
  box-shadow:0 2px 12px rgba(0,0,0,.12); border:1px solid #E0E0E0; }}
.wa-header {{ background:#008069; color:#FFFFFF; display:flex; align-items:center; gap:10px; padding:10px 14px; }}
.wa-header img {{ width:38px; height:38px; border-radius:50%; background:#FFFFFF; object-fit:cover; }}
.wa-nombre {{ font-weight:600; font-size:15px; line-height:1.2; }}
.wa-verificado {{ display:inline-block; background:#25D366; color:#FFFFFF; border-radius:50%;
  width:15px; height:15px; font-size:10px; line-height:15px; text-align:center; margin-left:3px; }}
.wa-estado {{ font-size:12px; opacity:.9; }}
.st-key-wa_chat {{ background:#EFEAE2; padding:12px 10px 18px; gap:.3rem; min-height:22rem; }}
.st-key-wa_chat [data-testid="stVerticalBlock"] {{ gap:.3rem; }}
/* Streamlit aplica margin-bottom negativo al Markdown: se anula para que las burbujas no se monten */
.st-key-wa_telefono [data-testid="stMarkdownContainer"] {{ margin-bottom:0; }}
.wa-fila {{ display:flex; }}
.wa-fila.user {{ justify-content:flex-end; }}
.wa-burbuja {{ max-width:85%; padding:6px 9px 4px; border-radius:8px; font-size:14.5px; line-height:1.4;
  color:#111B21; box-shadow:0 1px .5px rgba(11,20,26,.13); overflow-wrap:anywhere; }}
.wa-fila.bot .wa-burbuja {{ background:#FFFFFF; border-top-left-radius:0; }}
.wa-fila.user .wa-burbuja {{ background:#D9FDD3; border-top-right-radius:0; }}
.wa-burbuja a {{ color:#027EB5; }}
.wa-burbuja code {{ background:rgba(0,0,0,.06); color:#111B21; padding:0 3px; border-radius:3px; }}
.wa-hora {{ font-size:11px; color:#667781; text-align:right; margin-top:2px; }}
.wa-check {{ color:#53BDEB; margin-left:3px; }}
.wa-alerta {{ font-size:12px; color:#B3261E; margin-top:4px; }}
.wa-evento {{ margin:6px auto; width:fit-content; max-width:90%; text-align:center; background:#FFFFFF;
  color:#54656F; font-size:12.5px; padding:5px 12px; border-radius:8px; box-shadow:0 1px .5px rgba(11,20,26,.13); }}
.wa-evento.aviso {{ background:#FFF3C4; color:#54656F; }}
.st-key-wa_chat .stButton button {{ background:#FFFFFF; color:#008069; border:0; font-weight:500;
  box-shadow:0 1px .5px rgba(11,20,26,.13); }}
.st-key-wa_chat .stButton button:hover {{ background:#F5F6F8; color:#006E5A; }}
.st-key-wa_chat [data-testid="stCaptionContainer"], .st-key-wa_chat label p {{ color:#54656F; }}
.wa-escribiendo {{ display:inline-flex; gap:3px; padding:4px 2px; }}
.wa-escribiendo span {{ width:7px; height:7px; border-radius:50%; background:#8696A0; animation:wa-punto 1.2s infinite; }}
.wa-escribiendo span:nth-child(2) {{ animation-delay:.2s; }}
.wa-escribiendo span:nth-child(3) {{ animation-delay:.4s; }}
@keyframes wa-punto {{ 0%,60%,100% {{ opacity:.35; transform:translateY(0); }} 30% {{ opacity:1; transform:translateY(-3px); }} }}
@media (prefers-reduced-motion: reduce) {{ .wa-escribiendo span {{ animation:none; }} }}

/* ---- Vista evaluador ---- */
.ev-evento {{ text-align:center; color:#5F6368; font-size:.85rem; margin:.5rem 0; }}
.ev-evento span {{ background:#F5F6F8; padding:.25rem .8rem; border-radius:999px; }}
</style>""",
        unsafe_allow_html=True,
    )


# ============================================================================
# Componentes de la conversación
# ============================================================================

def html_burbuja(contenido_html, lado, hora, extra=""):
    check = '<span class="wa-check">✓✓</span>' if lado == "user" else ""
    return (
        f'<div class="wa-fila {lado}"><div class="wa-burbuja">{contenido_html}'
        f'<div class="wa-hora">{hora}{check}</div>{extra}</div></div>'
    )


def html_evento(texto, clase="", vista=VISTA_WHATSAPP):
    if vista == VISTA_WHATSAPP:
        return f'<div class="wa-evento {clase}">{html.escape(texto)}</div>'
    return f'<div class="ev-evento"><span>{html.escape(texto)}</span></div>'


def avatar_izi():
    return str(AVATAR_PATH) if AVATAR_PATH.exists() else "🤖"


def control_feedback(msg):
    """👍/👎 por respuesta y comentario opcional cuando no fue útil."""
    clave = f"fb_{msg['id']}"
    if clave not in st.session_state and msg.get("feedback") is not None:
        st.session_state[clave] = msg["feedback"]
    st.feedback("thumbs", key=clave, on_change=guardar_feedback, args=(msg["id"],))
    if msg.get("feedback") == 0:
        clave_c = f"fbc_{msg['id']}"
        if clave_c not in st.session_state and msg.get("comentario"):
            st.session_state[clave_c] = msg["comentario"]
        st.text_input(
            "¿Qué faltó o estuvo mal? (opcional)",
            key=clave_c,
            on_change=guardar_comentario,
            args=(msg["id"],),
            placeholder="Ej.: la información está desactualizada",
        )


def eventos_de_flujo(msg, vista):
    """Muestra la derivación a asesor y el cierre según los flags del backend."""
    meta = msg.get("meta", {})
    if es_verdadero(meta.get("transfer")):
        texto = "🧑‍💼 Izi derivó la conversación a un asesor de Izipay"
        if vista == VISTA_WHATSAPP:
            st.markdown(html_evento(texto, "aviso"), unsafe_allow_html=True)
        else:
            st.info(texto)

    if not es_verdadero(meta.get("finish")):
        return
    st.markdown(html_evento("✅ Conversación finalizada", vista=vista), unsafe_allow_html=True)
    etiquetas = dict((v, k) for k, v in CSAT_OPCIONES)
    if msg.get("csat"):
        st.markdown(
            html_evento(f"Calificación del comercio: {etiquetas[msg['csat']]}", vista=vista),
            unsafe_allow_html=True,
        )
        return
    pregunta = "¿Te ayudó esta conversación?"
    if vista == VISTA_WHATSAPP:
        st.markdown(html_burbuja(pregunta, "bot", msg["timestamp"]), unsafe_allow_html=True)
    else:
        st.markdown(f"**{pregunta}**")
    columnas = st.columns(len(CSAT_OPCIONES)) if vista == VISTA_EVALUADOR else [st] * len(CSAT_OPCIONES)
    for columna, (etiqueta, valor) in zip(columnas, CSAT_OPCIONES):
        columna.button(
            etiqueta,
            key=f"csat_{msg['id']}_{valor}",
            on_click=guardar_csat,
            args=(msg["id"], valor),
            width="stretch",
        )


def controles_error(msg, es_ultimo):
    if es_ultimo:
        st.button("↻ Reintentar", key=f"retry_{msg['id']}", on_click=reintentar, args=(msg["id"],))
    with st.expander("Detalle técnico del error"):
        st.code(msg.get("error_detalle", "Sin detalle"), language=None, wrap_lines=True)


def panel_evaluacion(msg):
    meta = msg.get("meta", {})
    with st.expander("🔍 Detalle de evaluación"):
        col1, col2, col3 = st.columns(3)
        col1.metric("Latencia", f"{msg.get('latencia', 0):.1f} s")
        col2.metric("Caracteres", len(md_a_whatsapp(msg["content"])))
        col3.metric("Fuentes", len(meta.get("citations", [])))

        alertas = revisar_formato_whatsapp(msg["content"])
        if alertas:
            st.warning("**Formato WhatsApp**\n" + "\n".join(f"- {a}" for a in alertas))
        else:
            st.success("Formato compatible con WhatsApp")

        def flag(valor):
            return "—" if valor in ("", None) else f"`{valor}`"

        st.markdown(
            f"**Derivar:** {flag(meta.get('transfer'))} · "
            f"**Finalizar:** {flag(meta.get('finish'))} · "
            f"**Satisfacción:** {flag(meta.get('satisfaction'))}"
        )
        if meta.get("trace"):
            st.markdown(f"**Traza:** {meta['trace']}")
        if meta.get("trace_description"):
            st.markdown(f"**Descripción de la traza:** {meta['trace_description']}")

        citas = meta.get("citations", [])
        if citas:
            st.markdown("**Fuentes consultadas:**")
            for cita in citas[:3]:
                opcion = (cita.get("metadata") or {}).get("option", "N/A") if isinstance(cita, dict) else cita
                st.markdown(f"- {opcion}")
            st.json(citas, expanded=False)

        st.markdown("**Texto que se enviaría por WhatsApp:**")
        st.code(md_a_whatsapp(msg["content"]), language=None, wrap_lines=True)


def mostrar_sugerencias(vista):
    sugerencias = TEMATICAS[st.session_state.tematica]["sugerencias"]
    columnas = st.columns(len(sugerencias)) if vista == VISTA_EVALUADOR else [st] * len(sugerencias)
    for i, (columna, (boton, pregunta)) in enumerate(zip(columnas, sugerencias)):
        columna.button(
            boton,
            key=f"sug_{st.session_state.tematica}_{i}",
            help=pregunta,
            on_click=enviar_sugerencia,
            args=(pregunta,),
            width="stretch",
        )


def render_mensaje(msg, vista, es_ultimo):
    if msg["role"] == "evento":
        st.markdown(html_evento(msg["content"], vista=vista), unsafe_allow_html=True)
        return
    if vista == VISTA_WHATSAPP:
        render_mensaje_whatsapp(msg, es_ultimo)
    else:
        render_mensaje_evaluador(msg, es_ultimo)


def render_mensaje_whatsapp(msg, es_ultimo):
    if msg["role"] == "user":
        st.markdown(html_burbuja(whatsapp_a_html(msg["content"]), "user", msg["timestamp"]), unsafe_allow_html=True)
        return

    texto = md_a_whatsapp(msg["content"])
    extra = ""
    if len(texto) > WA_MAX_CARACTERES:
        extra = f'<div class="wa-alerta">⚠ {len(texto)} caracteres: supera el límite de WhatsApp</div>'
    st.markdown(html_burbuja(whatsapp_a_html(texto), "bot", msg["timestamp"], extra), unsafe_allow_html=True)

    if msg.get("tipo") == "error":
        controles_error(msg, es_ultimo)
    elif msg.get("tipo") == "respuesta":
        control_feedback(msg)
        eventos_de_flujo(msg, VISTA_WHATSAPP)


def render_mensaje_evaluador(msg, es_ultimo):
    es_bot = msg["role"] == "assistant"
    with st.chat_message(msg["role"], avatar=avatar_izi() if es_bot else None):
        if msg.get("tipo") == "error":
            st.error(msg["content"])
        elif msg.get("tipo") == "bienvenida":
            st.markdown(md_a_whatsapp(msg["content"]).replace("*", "**"))
        else:
            # Respuesta tal como la devuelve el modelo ($ escapado para que no se lea como LaTeX)
            st.markdown(msg["content"].replace("$", "\\$"))

        detalle = [msg["timestamp"], TEMATICAS[msg["tematica"]]["nombre"]]
        if msg.get("latencia") is not None:
            detalle.append(f"{msg['latencia']:.1f} s")
        st.caption(" · ".join(detalle))

        if msg.get("tipo") == "error":
            controles_error(msg, es_ultimo)
        elif msg.get("tipo") == "respuesta":
            control_feedback(msg)
            eventos_de_flujo(msg, VISTA_EVALUADOR)
            panel_evaluacion(msg)


def procesar_pregunta(pendiente, contenedor, vista):
    ss = st.session_state
    pregunta = pendiente["pregunta"]
    with contenedor:
        if pendiente["nuevo"]:
            msg_usuario = crear_mensaje("user", pregunta)
            ss.messages.append(msg_usuario)
            render_mensaje(msg_usuario, vista, es_ultimo=False)

        if vista == VISTA_WHATSAPP:
            indicador = st.empty()
            indicador.markdown(
                html_burbuja(
                    '<span class="wa-escribiendo" role="status" aria-label="Izi está escribiendo">'
                    "<span></span><span></span><span></span></span>",
                    "bot",
                    "Izi está escribiendo…",
                ),
                unsafe_allow_html=True,
            )
            resultado = call_api(pregunta, ss.user_id, ss.session_id, ss.tematica)
            indicador.empty()
        else:
            with st.chat_message("assistant", avatar=avatar_izi()):
                with st.spinner("Izi está respondiendo…", show_time=True):
                    resultado = call_api(pregunta, ss.user_id, ss.session_id, ss.tematica)

    if resultado["ok"]:
        ss.messages.append(crear_mensaje(
            "assistant",
            resultado["answer"],
            tipo="respuesta",
            pregunta=pregunta,
            latencia=resultado["latencia"],
            meta={k: resultado[k] for k in ("trace", "trace_description", "satisfaction", "transfer", "finish", "citations")},
            raw_response=resultado["raw_response"],
        ))
    else:
        ss.messages.append(crear_mensaje(
            "assistant",
            MENSAJE_ERROR,
            tipo="error",
            pregunta=pregunta,
            latencia=resultado["latencia"],
            error_detalle=resultado["error"],
        ))
    st.rerun()


# ============================================================================
# Barra lateral
# ============================================================================

def render_sidebar():
    ss = st.session_state
    with st.sidebar:
        st.markdown('<span class="badge-poc">POC · Ambiente DEV</span>', unsafe_allow_html=True)

        st.radio(
            "Vista",
            [VISTA_WHATSAPP, VISTA_EVALUADOR],
            key="vista",
            horizontal=True,
            captions=["Lo que ve el comercio", "Detalle técnico"],
        )

        st.divider()
        st.subheader("Temáticas")
        st.caption("En la solución final, Izi detectará la temática a partir de la pregunta.")
        for i, (categoria, tematicas) in enumerate(CATEGORIAS.items()):
            with st.container(key=f"menu_{i}", gap="small"):
                st.markdown(f'<p class="seccion-menu">{html.escape(categoria)}</p>', unsafe_allow_html=True)
                for clave in tematicas:
                    st.button(
                        etiqueta_tematica(clave),
                        key=f"tem_{clave}",
                        type="primary" if clave == ss.tematica else "secondary",
                        on_click=cambiar_tematica,
                        args=(clave,),
                        width="stretch",
                    )

        st.divider()
        with st.popover("＋ Nueva conversación", width="stretch"):
            st.markdown("Se borrará el chat actual y se iniciará una sesión nueva.")
            st.button("Sí, empezar de nuevo", type="primary", on_click=nueva_conversacion, width="stretch")

        with st.expander("⚙️ Opciones avanzadas"):
            st.caption("Usuario")
            st.code(ss.user_id, language=None)
            st.caption("Sesión")
            st.code(ss.session_id, language=None)
            st.button(
                "Simular nuevo usuario",
                help="Genera un nuevo User ID e inicia una conversación nueva",
                on_click=nuevo_usuario,
                width="stretch",
            )

        render_resumen_evaluacion()


def render_resumen_evaluacion():
    ss = st.session_state
    respuestas = [m for m in ss.messages if m.get("tipo") == "respuesta"]
    errores = [m for m in ss.messages if m.get("tipo") == "error"]
    calificadas = [m for m in respuestas if m.get("feedback") is not None]
    utiles = sum(1 for m in calificadas if m["feedback"] == 1)
    latencias = [m["latencia"] for m in respuestas if m.get("latencia") is not None]

    with st.expander("📊 Evaluación de la sesión", expanded=ss.vista == VISTA_EVALUADOR):
        col1, col2 = st.columns(2)
        col1.metric("Respuestas", len(respuestas))
        col2.metric("Errores", len(errores))
        col1.metric("Latencia prom.", f"{sum(latencias) / len(latencias):.1f} s" if latencias else "—")
        col2.metric("Útiles 👍", f"{utiles}/{len(calificadas)}" if calificadas else "—")

        hay_datos = bool(respuestas or errores)
        st.download_button(
            "⬇️ Exportar CSV",
            data=exportar_csv(ss.messages),
            file_name=f"izipay_poc_{ss.session_id}.csv",
            mime="text/csv",
            disabled=not hay_datos,
            on_click="ignore",
            width="stretch",
        )
        st.download_button(
            "⬇️ Exportar JSON",
            data=exportar_json(ss.messages),
            file_name=f"izipay_poc_{ss.session_id}.json",
            mime="application/json",
            disabled=not hay_datos,
            on_click="ignore",
            width="stretch",
        )


# ============================================================================
# Página
# ============================================================================

st.set_page_config(
    page_title="Izi · Asistente Izipay",
    page_icon=str(AVATAR_PATH) if AVATAR_PATH.exists() else "💬",
    layout="centered",
    initial_sidebar_state="auto",  # abierta en escritorio, colapsada en celular
)
if LOGO_PATH.exists():
    st.logo(str(LOGO_PATH), size="large", icon_image=str(AVATAR_PATH) if AVATAR_PATH.exists() else None)

iniciar_estado()
render_sidebar()
vista = st.session_state.vista
aplicar_estilos(vista)

# La entrada se lee antes de pintar el historial para ocultar las sugerencias
# mientras se procesa una pregunta.
prompt = st.chat_input("Escribe tu consulta…", max_chars=WA_MAX_CARACTERES)
pendiente = st.session_state.pop("pendiente", None)
if prompt and prompt.strip():
    pendiente = {"pregunta": prompt.strip(), "nuevo": True}

mensajes = st.session_state.messages
tematica_actual = TEMATICAS[st.session_state.tematica]["nombre"]
mostrar_menu = not pendiente and mensajes[-1].get("tipo") in ("bienvenida", "cambio_tematica")

if vista == VISTA_WHATSAPP:
    st.caption(f"Simulación del canal WhatsApp · Temática: **{tematica_actual}**")
    with st.container(key="wa_telefono"):
        avatar_b64 = imagen_base64(str(AVATAR_PATH))
        img = f'<img src="data:image/png;base64,{avatar_b64}" alt="">' if avatar_b64 else ""
        st.markdown(
            f'<div class="wa-header">{img}<div><div class="wa-nombre">Izipay'
            f'<span class="wa-verificado" title="Cuenta de empresa verificada">✓</span></div>'
            f'<div class="wa-estado">Asistente virtual Izi · en línea</div></div></div>',
            unsafe_allow_html=True,
        )
        contenedor_chat = st.container(key="wa_chat")
else:
    st.subheader(f"Izi · {tematica_actual}")
    st.caption("Vista de evaluación: respuesta original del modelo y detalle técnico de cada turno.")
    contenedor_chat = st.container()

with contenedor_chat:
    for indice, mensaje in enumerate(mensajes):
        render_mensaje(mensaje, vista, es_ultimo=indice == len(mensajes) - 1)
    if mostrar_menu:
        mostrar_sugerencias(vista)

if pendiente:
    procesar_pregunta(pendiente, contenedor_chat, vista)
