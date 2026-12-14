import streamlit as st
from datetime import datetime, timedelta
from html import escape
import base64
import importlib
import os
import pandas as pd
import io
import extra_streamlit_components as etc
from services.data.encuestas import get_encuesta_scope, get_encuestas_dataset
from services.data.permanencia import (
    VISTA_FECHA_CORTE,
    VISTA_VISION_GENERAL,
    get_permanencia_dataset,
)
from utils import db_pia
from utils.data_loader import data_file_mtime, get_current_version, set_current_version
from utils.menu_config import (
    ACCOUNT_PAGES,
    indicadores_para_version,
    ADMINISTRACION,
    ADMIN_ETL_GROUP,
    ADMIN_PAGES,
    CATEGORY_ICONS,
    INDICADORES_VERSION,
    INDICE_PERMANENCIA,
    INDICE_PERMANENCIA_PERMISSION,
    MI_CUENTA,
    PAGE_ICON_DEFAULT,
    PERMANENCIA_PAGES,
    VERSION_GROUPS,
    all_module_names,
    iter_page_configs,
    page_key,
    permission_key,
    slug_lookup,
    version_permission_key,
)
from utils.system_logging import log_exception

# -------------------------------
# CONFIGURAÇÃO INICIAL
# -------------------------------
st.set_page_config(
    page_title="Indicadores Académicos",
    page_icon="assets/logo-ucp-icon.png",
    layout="wide"
)
# -------------------------------   
# 1. SISTEMA DE IMPORTACIÓN SEGURA Y CARGA PEREZOSA (LAZY LOADING)
# -------------------------------
class ModulePlaceholder:
    def __init__(self, name):
        self.name = name
    
    def render(self):
        st.info("Este módulo está en desarrollo.")

def safe_import_module(module_name):
    """Intenta importar un módulo de forma segura. Si falla, retorna un ModulePlaceholder."""
    try:
        return importlib.import_module(f"modules.{module_name}")
    except ImportError as exc:
        log_exception(f"No se pudo importar el módulo {module_name}", exc)
        return ModulePlaceholder(module_name)

class LazyModulesDict(dict):
    """Diccionario con carga perezosa (lazy loading) para los módulos del sistema.
    Importa bajo demanda solo los módulos que el usuario realmente visita,
    reduciendo drásticamente el tiempo de inicio y navegación en el portal.
    """
    def __getitem__(self, module_name):
        if module_name not in self:
            self[module_name] = safe_import_module(module_name)
        return super().__getitem__(module_name)

    def get(self, module_name, default=None):
        try:
            return self[module_name]
        except Exception:
            return default

# Registro dinámico de módulos bajo demanda
MODULES = LazyModulesDict()

# -------------------------------
# 2. FUNÇÕES DE PÁGINA (WRAPPERS)
# -------------------------------

def render_page(module, **opciones):
    """Función genérica para renderizar un módulo o mostrar error."""
    if hasattr(module, 'render'):
        module.render(**opciones)
    else:
        # Se for um Placeholder, ele tem .render(), então cai no if acima.
        # Se for um módulo real mas sem função render, cai aqui.
        st.warning(f"El módulo '{module.__name__}' se cargó, pero no tiene la función 'render()'.")


@st.cache_data
def get_logo_base64():
    try:
        logo_path = os.path.join(os.path.dirname(__file__), "assets", "logo-ucp.png")
        with open(logo_path, "rb") as f:
            return base64.b64encode(f.read()).decode()
    except Exception as exc:
        log_exception("No se pudo cargar el logo", exc)
        return None


def page_home():
    user_name = "Usuario"
    if "user" in st.session_state and st.session_state.user:
        user_name = st.session_state.user.get('nombre', 'Usuario')
        
    st.markdown(
        f"""
        <div style="text-align: center; margin-top: 50px; margin-bottom: 30px;">
            <h1 style="color: #003366; font-size: 42px; margin-bottom: 10px; font-weight: 700;">
                ¡Bienvenido, {user_name}, al Portal de Indicadores Académicos!
            </h1>
        </div>
        """,
        unsafe_allow_html=True
    )


# -------------------------------
# 2.1 PÁGINA DE INICIO DE SESIÓN (ruta /login)
# -------------------------------
# Cookie manager para persistencia de sesión. Se instancia a nivel de módulo
# porque lo usan tanto el login como la barra lateral.
cookie_manager = etc.CookieManager()


def page_login():
    """Pantalla de inicio de sesión.

    Es una página real de `st.navigation` (ruta /login) para que la URL refleje
    el estado de la sesión y se pueda enlazar directamente. Mientras no haya
    sesión, el router de `main()` redirige cualquier otra ruta hacia acá.
    """
    # Oculta completamente la barra lateral vacía en la pantalla de inicio de sesión
    st.markdown(
        """
        <style>
        [data-testid="stSidebar"],
        [data-testid="collapsedControl"] {
            display: none !important;
        }
        .block-container,
        [data-testid="stMainBlockContainer"],
        [data-testid="block-container"] {
            max-width: 100% !important;
            padding-top: 3.5rem !important;
            padding-left: 1rem !important;
            padding-right: 1rem !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # Encabezado con logo institucional
    logo_data = get_logo_base64()
    logo_html = (
        f'<img src="data:image/png;base64,{logo_data}" width="220" style="margin-bottom: 20px;">'
        if logo_data else ""
    )
    login_container = st.empty()
    with login_container.container():
        st.markdown(
            f"""
            <div style="text-align: center; margin-top: 30px; margin-bottom: 30px;">
                {logo_html}
                <h1 style="color: #003366; font-size: 42px; margin-bottom: 10px; font-weight: 700;">
                    Portal de Indicadores Académicos
                </h1>
            </div>
            """, unsafe_allow_html=True
        )
        col1, col2, col3 = st.columns([1.2, 1.4, 1.2])
        with col2:
            with st.form("login_form"):
                email = st.text_input("Correo Electrónico")
                password = st.text_input("Contraseña", type="password")
                submitted = st.form_submit_button("Entrar", use_container_width=True)
                if submitted:
                    user_data = db_pia.authenticate_user(email, password)
                    if user_data:
                        db_pia.log_audit_event(
                            "login_success",
                            target_usuario_id=user_data["id"],
                            actor_usuario_id=user_data["id"],
                            detalle={"email": email},
                        )
                        st.session_state.user = user_data
                        st.session_state.rol = user_data['rol']
                        st.session_state.user_id = user_data['id']
                        st.session_state.permisos = db_pia.get_user_permissions(user_data['id'])

                        # Guardar cookie tanto en JavaScript nativo como en el gestor de cookies (duración 3 horas)
                        st.components.v1.html(
                            f"""
                            <script>
                            document.cookie = "pia_uid={user_data['id']}; path=/; max-age=10800; SameSite=Lax";
                            </script>
                            """,
                            height=0,
                            width=0,
                        )
                        try:
                            cookie_manager.set(
                                "pia_uid",
                                str(user_data['id']),
                                key="set_cookie_login",
                                path="/",
                                same_site="lax",
                                expires_at=datetime.now() + timedelta(hours=3),
                            )
                        except Exception as exc:
                            log_exception("No se pudo guardar la cookie de login", exc)

                        login_container.empty()
                        st.switch_page(p_home)
                    else:
                        db_pia.log_audit_event(
                            "login_failed",
                            detalle={"email": email},
                            actor_usuario_id=None,
                        )
                        st.error("Credenciales incorrectas o cuenta inactiva.")


# -------------------------------
# 3. DEFINIÇÃO DAS PÁGINAS (st.Page)
# -------------------------------

# Início
p_home = st.Page(page_home, title="Inicio", url_path="inicio", default=True)

# Inicio de sesión: página real con su propia ruta (/login).
p_login = st.Page(page_login, title="Iniciar sesión", url_path="login")

# Dicionário Geral de Páginas para NAVEGAÇÃO
# Chave = "Categoria:Botão" -> Valor = st.Page(...)
ALL_PAGES = {}

# Función auxiliar para crear y registrar páginas con carga diferida
def create_page(module_name, title, url_slug, category, custom_render_name=None, page_links=None):
    # Crea una función que importa el módulo únicamente al renderizar la página
    def page_func():
        module_obj = MODULES[module_name]
        opciones = {
            argumento: ALL_PAGES[page_key(category, titulo)]
            for argumento, titulo in (page_links or {}).items()
        }
        if custom_render_name:
            custom_render = getattr(module_obj, custom_render_name, None)
            if custom_render:
                custom_render(**opciones)
            else:
                st.warning(f"El módulo '{module_name}' no tiene la función '{custom_render_name}()'.")
        else:
            render_page(module_obj, **opciones)
    
    # Crea la página
    page = st.Page(page_func, title=title, url_path=url_slug)
    
    # Registra en el diccionario global usando la clave compuesta
    key = page_key(category, title)
    ALL_PAGES[key] = page
    return page

def register_page_from_config(category, page_config):
    return create_page(
        page_config["module"],
        page_config["title"],
        page_config["slug"],
        category,
        custom_render_name=page_config.get("custom_render"),
        page_links=page_config.get("page_links"),
    )


# --- REGISTRO DAS PÁGINAS ---
for category, page_config in iter_page_configs():
    register_page_from_config(category, page_config)

# slug -> (categoría, título) de la página activa, y el conjunto de
# categorías que corresponden a un indicador (para saber, dado el slug
# actual, qué rama del árbol de la barra lateral abrir por defecto).
SLUG_LOOKUP = slug_lookup()
PAGE_CONFIG_BY_SLUG = {page["slug"]: page for _, page in iter_page_configs()}
INDICATORS_BY_CATEGORY = {indicator["target_category"]: indicator for indicator in INDICADORES_VERSION}

# -------------------------------
# 4. NAVEGAÇÃO "OCULTA" (st.navigation)
# -------------------------------
# Lista plana de todas as páginas para o st.navigation.
# p_login también se registra para que exista la ruta /login.
all_pages_list = [p_home, p_login] + list(ALL_PAGES.values())

pg = st.navigation(all_pages_list, position="hidden")

# -------------------------------
# 6. EXECUÇÃO DA PÁGINA E UI
# -------------------------------
def main():
    # Inicializar Base de Datos (Seguro llamarlo siempre)
    db_pia.init_db()

    # El CookieManager se instancia a nivel de módulo (lo comparten el login y el menú).

    if "user" not in st.session_state:
        st.session_state.user = None
    if "permisos" not in st.session_state:
        st.session_state.permisos = []
    if "rol" not in st.session_state:
        st.session_state.rol = None
    if "user_id" not in st.session_state:
        st.session_state.user_id = None

    # --- Lógica de Auto-Login por Cookies (Inmediata y Componente) ---
    if st.session_state.user is None:
        try:
            # 1. Intentar lectura inmediata desde los encabezados HTTP (evita parpadeos o falsos cierres de sesión)
            saved_user_id = None
            if hasattr(st, "context") and hasattr(st.context, "cookies"):
                saved_user_id = st.context.cookies.get("pia_uid")
            
            # 2. Si no está en context, verificar con el componente de cookies
            if not saved_user_id:
                saved_user_id = cookie_manager.get(cookie="pia_uid")

            if saved_user_id:
                user_data = db_pia.get_user_by_id(saved_user_id)
                if user_data:
                    st.session_state.user = user_data
                    st.session_state.rol = user_data['rol']
                    st.session_state.user_id = user_data['id']
                    st.session_state.permisos = db_pia.get_user_permissions(user_data['id'])
        except Exception as exc:
            log_exception("Error durante auto-login por cookie", exc)

    # --- Control de rutas según la sesión ---
    if st.session_state.user is None:
        # Sin sesión activa: se muestra exclusivamente la pantalla de login (sin duplicados)
        page_login()
        st.stop()

    # Con sesión activa, si el usuario navega a /login se le redirige al inicio
    ruta_actual = getattr(pg, "url_path", "")
    if ruta_actual == "login":
        st.switch_page(p_home)
        st.stop()

    # -------------------------------
    # BARRA LATERAL (MENU) PARA USUARIO LOGUEADO
    # -------------------------------
    current_slug = getattr(pg, "url_path", "")
    active_category, active_title = SLUG_LOOKUP.get(current_slug, (None, None))
    user_perms = set(st.session_state.get("permisos") or [])

    def has_indicator_permission(version, indicator):
        if st.session_state.rol != 'LEITURA':
            return True
        return (
            version_permission_key(version) in user_perms
            or permission_key(version, indicator) in user_perms
        )

    def has_page_permission(version, page_config):
        required_indicator = page_config.get("requires_indicator")
        return not required_indicator or has_indicator_permission(version, required_indicator)

    active_indicator = INDICATORS_BY_CATEGORY.get(active_category)
    if active_indicator and "versions" in active_indicator:
        allowed_versions = [
            version_permission_key(version)
            for version in active_indicator["versions"]
            if has_indicator_permission(version, active_indicator)
            and has_page_permission(version, PAGE_CONFIG_BY_SLUG[current_slug])
        ]
        if not allowed_versions:
            st.warning("Tu cuenta no tiene permiso para ver este indicador.")
            st.page_link(p_home, label="Volver a Inicio")
            st.stop()
        if get_current_version() not in allowed_versions:
            set_current_version(allowed_versions[0])

    with st.sidebar:
        st.markdown(
            """
            <style>
            /* Sin franja superior vacía: el encabezado de Streamlit se reduce a 0
               y el contenido principal arranca casi desde el borde superior. */
            header[data-testid="stHeader"] {
                height: 0 !important;
                min-height: 0 !important;
                padding: 0 !important;
                background: transparent !important;
                overflow: visible !important;
            }
            .block-container,
            [data-testid="stMainBlockContainer"],
            [data-testid="block-container"] {
                padding-top: 1rem !important;
                padding-bottom: 2.5rem !important;
            }
            /* El encabezado interno de la barra lateral tampoco reserva altura;
               así el logo sube hasta el borde superior del menú. */
            [data-testid="stSidebarHeader"] {
                height: 0 !important;
                min-height: 0 !important;
                padding: 0 !important;
            }
            [data-testid="stLogoSpacer"] { display: none !important; }
            [data-testid="stSidebarUserContent"] { padding-top: 0.35rem !important; }
            /* Botón para ocultar el menú: dentro de la barra lateral, arriba a la derecha. */
            [data-testid="stSidebarCollapseButton"] {
                position: absolute !important;
                top: 6px !important;
                right: 4px !important;
                left: auto !important;
                z-index: 10 !important;
            }
            /* Botón para volver a mostrar el menú cuando está oculto. */
            [data-testid="stExpandSidebarButton"] {
                position: fixed !important;
                top: 8px !important;
                left: 8px !important;
                z-index: 1000000 !important;
                background-color: #F5F7FA !important;
                border-radius: 8px !important;
            }
            [data-testid="stExpandSidebarButton"]:hover {
                background-color: #ffffff !important;
            }
            /* Con el menú oculto se deja aire arriba para que el botón de abrir
               no se superponga con el primer elemento de la página. */
            section[data-testid="stSidebar"][aria-expanded="false"] ~ div [data-testid="stMain"] .block-container {
                padding-top: 3.2rem !important;
            }
            section[data-testid="stSidebar"] { background-color: #F5F7FA; }
            section[data-testid="stSidebar"] p,
            section[data-testid="stSidebar"] span,
            section[data-testid="stSidebar"] label { color: #1e293b; }
            section[data-testid="stSidebar"] hr { border-color: rgba(0,0,0,0.10); }
            section[data-testid="stSidebar"] div[data-testid="stButton"] button {
                background-color: transparent;
                border: none;
                justify-content: flex-start;
                color: #334155;
                font-weight: 500;
                font-size: 14px;
                padding: 7px 10px;
                border-radius: 8px;
                width: 100%;
            }
            section[data-testid="stSidebar"] div[data-testid="stButton"] button:hover {
                background-color: rgba(0,64,128,0.08);
                color: #004080;
            }
            section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="primary"] {
                background-color: #004080;
                color: #ffffff;
            }
            section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="primary"] p,
            section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="primary"] span {
                color: #ffffff;
            }
            section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="primary"]:hover {
                background-color: #0059b3;
            }

            .st-key-sidebar_navigation {
                --navigation-indent: 1.125rem;
                --navigation-guide: #8ba7c2;
                margin-inline: -0.375rem;
                width: calc(100% + 0.75rem);
            }
            .st-key-sidebar_navigation > [data-testid="stLayoutWrapper"] {
                border-block-start: 1px solid #dce4ed;
                padding-block: 0.15rem;
            }
            [data-testid="stSidebar"] .st-key-sidebar_navigation [data-testid="stButton"] button {
                min-height: 2.35rem;
                padding: 0.35rem 0.5rem;
                text-align: start;
                gap: 0;
            }
            .st-key-sidebar_navigation button [data-testid="stMarkdownContainer"] {
                min-width: 0;
            }
            .st-key-sidebar_navigation button [data-testid="stMarkdownContainer"] p {
                font-size: 0.875rem;
                line-height: 1.25;
                font-weight: inherit;
                text-align: start;
                overflow-wrap: anywhere;
            }
            [data-testid="stSidebar"] .st-key-sidebar_navigation > [data-testid="stElementContainer"] button,
            [data-testid="stSidebar"] .st-key-sidebar_navigation > [data-testid="stLayoutWrapper"]
                > [data-testid="stVerticalBlock"] > :first-child button,
            [data-testid="stSidebar"] .st-key-sidebar_navigation button[kind="primary"] {
                font-weight: 600;
            }
            [data-testid="stSidebar"] .st-key-sidebar_navigation
                [class*="st-key-sidebar_page_branch_"]:has(button[kind="primary"])
                > [data-testid="stElementContainer"]:first-child button[kind="secondary"] {
                background-color: #e9f0f9;
                font-weight: 600;
            }
            .st-key-sidebar_navigation [class*="st-key-sidebar_children_"] {
                padding-inline-start: var(--navigation-indent);
            }
            .st-key-sidebar_navigation [class*="st-key-sidebar_children_"] > :not(:last-child),
            .st-key-sidebar_navigation [class*="st-key-sidebar_children_"] [data-testid="stButton"] {
                position: relative;
            }
            /* La guía continúa entre filas y el codo termina a media altura del botón. */
            .st-key-sidebar_navigation [class*="st-key-sidebar_children_"] > :not(:last-child)::before,
            .st-key-sidebar_navigation [class*="st-key-sidebar_children_"] [data-testid="stButton"]::before {
                content: "";
                position: absolute;
                inset-block-start: 0;
                inset-inline-start: calc(var(--navigation-indent) / -2);
                border-inline-start: 1px solid var(--navigation-guide);
                pointer-events: none;
            }
            .st-key-sidebar_navigation [class*="st-key-sidebar_children_"] > :not(:last-child)::before {
                inset-block-end: 0;
            }
            .st-key-sidebar_navigation [class*="st-key-sidebar_children_"] [data-testid="stButton"]::before {
                height: 50%;
                width: calc(var(--navigation-indent) / 2);
                border-block-end: 1px solid var(--navigation-guide);
            }
            [data-testid="stSidebar"] .st-key-sidebar_navigation [class*="st-key-sidebar_toggle_"] button {
                position: relative;
                padding-inline-end: 1.25rem;
            }
            .st-key-sidebar_navigation [class*="st-key-sidebar_toggle_"] button::after {
                content: "";
                position: absolute;
                inset-inline-end: 0.7rem;
                inset-block-start: 50%;
                width: 0.4rem;
                height: 0.4rem;
                border-block-start: 1.5px solid #406184;
                border-inline-end: 1.5px solid #406184;
                transform: translateY(-50%) rotate(45deg);
                pointer-events: none;
            }
            .st-key-sidebar_navigation [class*="st-key-sidebar_toggle_open_"] button::after {
                transform: translateY(-70%) rotate(135deg);
            }
            [data-testid="stSidebar"] .st-key-sidebar_navigation
                [class*="st-key-sidebar_toggle_"][class*="_active_"] button {
                background-color: #dbe8f7;
                font-weight: 600;
            }
            section[data-testid="stSidebar"] div[data-testid="stPopover"] button {
                background-color: #ffffff;
                border: 1px solid rgba(0,0,0,0.15);
                color: #1e293b;
                border-radius: 8px;
            }
            section[data-testid="stSidebar"] div[data-testid="stPopover"] button:hover {
                background-color: rgba(0,64,128,0.06);
                border-color: rgba(0,64,128,0.35);
            }
            </style>
            """,
            unsafe_allow_html=True,
        )

        # --- LOGO ---
        data = get_logo_base64()
        if data:
            st.markdown(
                f"""<div style="display: flex; justify-content: center; margin-bottom: 18px;"><img src="data:image/png;base64,{data}" width="170"></div>""",
                unsafe_allow_html=True
            )

        # --- PERFIL DEL USUARIO ---
        user_data = st.session_state.user or {}
        full_name = " ".join(
            part for part in [user_data.get("nombre", ""), user_data.get("apellido", "")] if part
        ).strip() or "Usuario"
        email = user_data.get("email", "")

        st.markdown(
            f"""
            <div style="display:flex; flex-direction:column; align-items:center; text-align:center; margin-bottom:10px;">
                <div style="width:60px; height:60px; border-radius:50%; background:#dbe4f0;
                            display:flex; align-items:center; justify-content:center; margin-bottom:8px;">
                    <svg width="30" height="30" viewBox="0 0 24 24" fill="#5b7ba8">
                        <path d="M12 12c2.7 0 4.9-2.2 4.9-4.9S14.7 2.2 12 2.2 7.1 4.4 7.1 7.1 9.3 12 12 12zm0 2.5c-3.3 0-9.8 1.6-9.8 4.9v2.4h19.6v-2.4c0-3.3-6.5-4.9-9.8-4.9z"/>
                    </svg>
                </div>
                <div style="font-weight:700; font-size:14px; color:#1e293b;">{escape(full_name)}</div>
                <div style="font-size:12px; color:#64748b;">{escape(email)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.popover("Cuenta", use_container_width=True):
            cambiar_pw_key = page_key(MI_CUENTA, "Cambiar Contraseña")
            if st.button("Cambiar Contraseña", key="btn_cambiar_pw", icon=":material/lock_reset:", use_container_width=True):
                if cambiar_pw_key in ALL_PAGES:
                    st.switch_page(ALL_PAGES[cambiar_pw_key])
            if st.button("Cerrar", key="btn_logout_sidebar", icon=":material/logout:", use_container_width=True):
                logout_user_id = st.session_state.get("user_id")
                if logout_user_id:
                    db_pia.log_audit_event(
                        "logout",
                        target_usuario_id=logout_user_id,
                        actor_usuario_id=logout_user_id,
                    )
                st.components.v1.html(
                    """
                    <script>
                    document.cookie = "pia_uid=; path=/; expires=Thu, 01 Jan 1970 00:00:00 UTC; SameSite=Lax";
                    </script>
                    """,
                    height=0,
                    width=0,
                )
                try:
                    cookie_manager.delete("pia_uid", key="delete_cookie_logout")
                except Exception as exc:
                    log_exception("No se pudo eliminar la cookie de logout", exc)
                st.session_state.clear()
                st.rerun()

        st.markdown("<hr style='margin: 14px 0;'>", unsafe_allow_html=True)

        # --- Árbol de navegación ---
        if "nav_open_sections" not in st.session_state:
            st.session_state.nav_open_sections = set()
        opened = st.session_state.nav_open_sections
        current_version = get_current_version()
        location = (current_slug, current_version)
        is_active_etl = active_category == ADMINISTRACION and any(
            page["title"] == active_title for page in ADMIN_ETL_GROUP["pages"]
        )

        if st.session_state.get("nav_location") != location:
            st.session_state.nav_location = location
            if active_indicator:
                for version in VERSION_GROUPS:
                    if version_permission_key(version) == current_version:
                        opened.add(f"version::{version}")
                        opened.add(f"indicator::{version}::{active_category}")
            elif active_category == INDICE_PERMANENCIA:
                opened.add("permanencia")
            elif active_category == ADMINISTRACION:
                opened.add("admin")
                if is_active_etl:
                    opened.add("admin_etl_group")

        def _render_toggle(title, icon, section_id, *, active=False):
            is_open = section_id in opened
            state = "open" if is_open else "closed"
            emphasis = "active" if active else "normal"
            with st.container(key=f"sidebar_toggle_{state}_{emphasis}_{section_id}", gap=None):
                clicked = st.button(
                    title,
                    key=f"toggle_{section_id}",
                    icon=f":material/{icon}:",
                    width="stretch",
                )
            if clicked:
                if is_open:
                    opened.discard(section_id)
                else:
                    opened.add(section_id)
                st.rerun()
            return is_open

        def _render_leaf(target_page, title, icon, key, *, active=False, version=None):
            clicked = st.button(
                title,
                key=key,
                icon=f":material/{icon}:",
                width="stretch",
                type="primary" if active else "secondary",
            )
            if clicked:
                if target_page is None:
                    st.error(f"No se encontró la página «{title}».")
                    return
                if version is not None:
                    set_current_version(version)
                st.switch_page(target_page)

        def _render_indicator_pages(indicator, pages, version, active_version):
            version_key = version_permission_key(version)
            for page_config in pages:
                if not has_page_permission(version, page_config):
                    continue
                title = page_config["title"]
                slug = page_config["slug"]
                children = [
                    child for child in page_config.get("children", ())
                    if has_page_permission(version, child)
                ]
                branch_key = f"sidebar_page_branch_{version_key}_{slug}" if children else None
                with st.container(key=branch_key, gap=None):
                    _render_leaf(
                        ALL_PAGES.get(page_key(indicator["target_category"], title)),
                        title, page_config.get("icon", PAGE_ICON_DEFAULT),
                        f"leaf_{version}_{indicator['name']}_{title}",
                        active=active_version and current_slug == slug,
                        version=version_key,
                    )
                    if children:
                        with st.container(key=f"sidebar_children_{version_key}_{slug}", gap=None):
                            _render_indicator_pages(indicator, children, version, active_version)

        def has_category_permission(category):
            if st.session_state.rol != 'LEITURA' or category == MI_CUENTA:
                return True
            if category == INDICE_PERMANENCIA:
                return INDICE_PERMANENCIA_PERMISSION in user_perms
            return False

        with st.container(key="sidebar_navigation", gap=None):
            _render_leaf(p_home, "Inicio", "home", "nav_home", active=(current_slug == "inicio"))

            for version in VERSION_GROUPS:
                version_key = version_permission_key(version)
                visible_indicators = [
                    indicator for indicator in indicadores_para_version(version)
                    if has_indicator_permission(version, indicator)
                ]
                if not visible_indicators:
                    continue

                active_version = active_indicator is not None and current_version == version_key
                with st.container(gap=None):
                    version_open = _render_toggle(
                        version, CATEGORY_ICONS.get(version, "dataset"), f"version::{version}",
                        active=active_version,
                    )
                    if not version_open:
                        continue
                    with st.container(key=f"sidebar_children_{version_key}", gap=None):
                        for indicator in visible_indicators:
                            ind_section = f"indicator::{version}::{indicator['name']}"
                            with st.container(gap=None):
                                ind_open = _render_toggle(
                                    indicator["name"], indicator.get("icon", "folder"), ind_section,
                                    active=active_version and active_category == indicator["target_category"],
                                )
                                if not ind_open:
                                    continue
                                with st.container(key=f"sidebar_children_{ind_section}", gap=None):
                                    _render_indicator_pages(indicator, indicator["pages"], version, active_version)

            if has_category_permission(INDICE_PERMANENCIA):
                with st.container(gap=None):
                    perm_open = _render_toggle(
                        INDICE_PERMANENCIA, CATEGORY_ICONS.get(INDICE_PERMANENCIA, "timeline"), "permanencia",
                        active=active_category == INDICE_PERMANENCIA,
                    )
                    if perm_open:
                        with st.container(key="sidebar_children_permanencia", gap=None):
                            for page_config in PERMANENCIA_PAGES:
                                lookup_key = page_key(INDICE_PERMANENCIA, page_config["title"])
                                _render_leaf(
                                    ALL_PAGES.get(lookup_key), page_config["title"],
                                    page_config.get("icon", PAGE_ICON_DEFAULT), f"leaf_perm_{page_config['title']}",
                                    active=(current_slug == page_config["slug"]),
                                )

            if st.session_state.rol == 'ADMIN':
                with st.container(gap=None):
                    admin_open = _render_toggle(
                        ADMINISTRACION, CATEGORY_ICONS.get(ADMINISTRACION, "admin_panel_settings"), "admin",
                        active=active_category == ADMINISTRACION,
                    )
                    if admin_open:
                        with st.container(key="sidebar_children_admin", gap=None):
                            for page_config in ADMIN_PAGES:
                                lookup_key = page_key(ADMINISTRACION, page_config["title"])
                                _render_leaf(
                                    ALL_PAGES.get(lookup_key), page_config["title"],
                                    page_config.get("icon", PAGE_ICON_DEFAULT), f"leaf_admin_{page_config['title']}",
                                    active=(current_slug == page_config["slug"]),
                                )

                            with st.container(gap=None):
                                etl_group_open = _render_toggle(
                                    ADMIN_ETL_GROUP["title"], ADMIN_ETL_GROUP.get("icon", "folder"), "admin_etl_group",
                                    active=is_active_etl,
                                )
                                if etl_group_open:
                                    with st.container(key="sidebar_children_admin_etl", gap=None):
                                        for page_config in ADMIN_ETL_GROUP["pages"]:
                                            lookup_key = page_key(ADMINISTRACION, page_config["title"])
                                            _render_leaf(
                                                ALL_PAGES.get(lookup_key), page_config["title"],
                                                page_config.get("icon", PAGE_ICON_DEFAULT),
                                                f"leaf_admin_etl_{page_config['title']}",
                                                active=(current_slug == page_config["slug"]),
                                            )

    # Execução da Página (st.navigation)
    pg.run()

    # -------------------------------
    # RODAPÉ
    # -------------------------------
    st.markdown("---")
    if active_indicator and active_indicator.get("fuente"):
        st.caption(f"Datos académicos internos de la institución | Fuente: {active_indicator['fuente']}")
        return

    # Obtener fecha de última actualización
    try:
        base_dir = os.path.dirname(__file__)
        
        # Mapeo inteligente de página actual -> archivo de datos fuente
        MAP_SOURCES = {
            "matriculas": [(None, "matriculas")],
            "notas": [(None, "notas")]
        }

        # Las páginas de permanencia dependen del periodo elegido en la propia página.
        IP_PAGES = {
            "ip_actual": ("actual", VISTA_VISION_GENERAL),
            "ip_corte": ("corte", VISTA_FECHA_CORTE),
        }

        # pg es el objeto retornado por st.navigation
        current_slug = pg.url_path if hasattr(pg, "url_path") else ""
        if current_slug in IP_PAGES:
            ip_suffix, ip_vista = IP_PAGES[current_slug]
            # Mientras no se elija un indicador no hay archivo fuente que mostrar.
            ip_periodo = st.session_state.get(f"ip_periodo_{ip_suffix}")
            targets = [("global", get_permanencia_dataset(ip_periodo, ip_vista))] if ip_periodo else []
        elif current_slug == "encuestas_avance":
            # La encuesta depende de la que se elija en la propia página.
            enc_sede = st.session_state.get("encuestas_sede")
            enc_periodo = st.session_state.get("encuestas_periodo")
            enc_carrera = st.session_state.get("encuestas_carrera")
            enc_tipo = st.session_state.get("encuestas_tipo")
            targets = (
                [(
                    get_encuesta_scope(enc_sede, enc_periodo, enc_carrera, enc_tipo),
                    get_encuestas_dataset(enc_sede, enc_periodo, enc_carrera, enc_tipo),
                )]
                if enc_sede and enc_periodo and enc_carrera and enc_tipo
                else []
            )
        else:
            targets = MAP_SOURCES.get(current_slug, [(None, "alumnos")])
        
        fechas_list = []
        for scope, dataset_name in targets:
            mtime = data_file_mtime(dataset_name, scope)
            if mtime:
                fechas_list.append(datetime.fromtimestamp(mtime).strftime("%d/%m/%Y %H:%M"))
        
        # Eliminar duplicados manteniendo el orden
        unique_fechas = []
        for f in fechas_list:
            if f not in unique_fechas:
                unique_fechas.append(f)
                
        if unique_fechas:
            fecha_actualizacion = " | ".join(unique_fechas)
        else:
            fecha_actualizacion = datetime.now().strftime("%d/%m/%Y %H:%M")
    except Exception as exc:
        log_exception("No se pudo calcular la última actualización de datos", exc)
        fecha_actualizacion = datetime.now().strftime("%d/%m/%Y %H:%M")

    try:
        icon_path = os.path.join(base_dir, "assets", "logo-ucp-icon.png")
        if os.path.exists(icon_path):
            with open(icon_path, "rb") as f:
                data_icon = base64.b64encode(f.read()).decode()
            st.markdown(
                f"""
                <div style="display: flex; align-items: center; justify-content: flex-start; margin-bottom: 25px; gap: 10px;">
                    <img src="data:image/png;base64,{data_icon}" alt="Logo UCP" width="35">
                    <span style="font-size: 14px; color: #555555;">
                        Datos académicos internos de la institución | Última actualización: {fecha_actualizacion}
                    </span>
                </div>
                """, unsafe_allow_html=True
            )
        else:
            st.caption(f"Datos académicos internos de la institución | Última actualización: {fecha_actualizacion}")
    except Exception as exc:
        log_exception("No se pudo renderizar el icono del pie de página", exc)
        st.caption(f"Datos académicos internos de la institución | Última actualización: {fecha_actualizacion}")

if __name__ == "__main__":
    main()
