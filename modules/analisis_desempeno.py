"""Resumen y detalle por materia, grupo y estudiante de Análisis de Desempeño."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import pyodbc
import streamlit as st

from services.data.desempeno import (
    buscar_estudiantes,
    cargar_periodos,
    cargar_resultados_estudiante,
    cargar_resultados_por_alumno,
    cargar_resultados_por_materia,
)
from utils.menu_config import VERSION_1, permission_key, version_permission_key
from utils.system_logging import log_exception
from utils.ui import (
    COLOR_BUENO,
    COLOR_MALO,
    COLOR_TEXTO,
    boton_enlace,
    estilizar_figura,
    formatear_entero,
    formatear_porcentaje,
    render_cabecera_indicador,
    render_tarjetas_kpi,
    render_titulo_seccion,
    tabla_con_enlaces,
)


FILTROS_ACADEMICOS = (
    ("Sede", "Sede"),
    ("Carrera", "Carrera"),
    ("Semestre", "Semestre de la materia"),
)
FILTROS_EVALUACION = (
    ("Instancia", "Evaluación"),
    ("Seccion", "Sección"),
    ("Grupo", "Grupo"),
    ("Docente", "Docente"),
    ("Validacion", "Estado de validación"),
)
FILTROS_ESTUDIANTE = (
    *FILTROS_ACADEMICOS,
    ("Materia", "Materia"),
    ("Instancia", "Evaluación"),
    ("Resultado", "Resultado"),
)


def _orden(valor):
    texto = str(valor)
    return (0, int(texto)) if texto.isdecimal() else (1, texto.casefold())


def _seleccionar(
    contenedor, etiqueta, opciones, estado, campo, prefijo,
    *, predeterminado=None, formato=str, placeholder="Todos",
):
    clave = f"{prefijo}_{campo}"
    guardado = estado.get(campo, predeterminado)
    if clave not in st.session_state or st.session_state[clave] not in opciones:
        st.session_state[clave] = guardado if guardado in opciones else predeterminado

    elegido = contenedor.selectbox(
        etiqueta, opciones, index=None, key=clave, format_func=formato, placeholder=placeholder,
    )
    estado[campo] = elegido
    return elegido


def _aplicar_filtros(datos, filtros, estado, prefijo):
    for i in range(0, len(filtros), 3):
        for columna, (campo, etiqueta) in zip(st.columns(3), filtros[i:i + 3]):
            opciones = sorted(datos[campo].dropna().unique(), key=_orden)
            elegido = _seleccionar(
                columna, etiqueta, [None, *opciones], estado, campo, prefijo,
                formato=lambda valor: "Todos" if valor is None else str(valor),
            )
            if elegido is not None:
                datos = datos.loc[datos[campo].eq(elegido)]
    return datos


def _etiquetas_materia(datos):
    materias = datos[["IdCurso", "Materia"]].drop_duplicates("IdCurso").sort_values(["Materia", "IdCurso"])
    nombres = materias["Materia"]
    repetidas = nombres.duplicated(keep=False)
    etiquetas = nombres.where(~repetidas, nombres + " · ID " + materias["IdCurso"].astype(str))
    return dict(zip(materias["IdCurso"], etiquetas))


def _mostrar_resumen(datos):
    inscritos = datos["Inscritos"].sum()
    rindieron = datos["Rindieron"].sum()
    aprobados = datos["Aprobados"].sum()
    reprobados = datos["Reprobados"].sum()
    con_resultado = aprobados + reprobados
    render_tarjetas_kpi(
        [
            {"etiqueta": "Inscripciones", "valor": formatear_entero(inscritos),
             "detalle": "Según los listados de evaluación"},
            {"etiqueta": "Rindieron", "valor": formatear_entero(rindieron),
             "detalle": f"{formatear_entero(datos['Ausentes'].sum())} ausentes"},
            {"etiqueta": "Aprobación", "color": COLOR_BUENO,
             "valor": formatear_porcentaje(100 * aprobados / con_resultado) if con_resultado else "—",
             "detalle": f"{formatear_entero(aprobados)} de {formatear_entero(con_resultado)} con resultado"},
            {"etiqueta": "Reprobación", "color": COLOR_MALO,
             "valor": formatear_porcentaje(100 * reprobados / con_resultado) if con_resultado else "—",
             "detalle": f"{formatear_entero(reprobados)} de {formatear_entero(con_resultado)} con resultado"},
        ]
    )
    provisionales = int(datos["Validacion"].eq("Provisional").sum())
    if provisionales:
        st.caption(f"El alcance incluye {formatear_entero(provisionales)} lote(s) con resultados provisionales.")


def _mostrar_grafico(datos):
    resumen = datos.groupby(["IdCurso", "Carrera", "Materia"], as_index=False)[["Aprobados", "Reprobados"]].sum()
    resumen["ConResultado"] = resumen["Aprobados"] + resumen["Reprobados"]
    render_titulo_seccion("Aprobación y reprobación por materia")
    resumen = resumen.loc[resumen["ConResultado"].gt(0)].copy()
    if resumen.empty:
        st.caption("El gráfico se mostrará cuando haya presentes con notas válidas en el alcance.")
        return

    resumen["TasaReprobacion"] = 100 * resumen["Reprobados"] / resumen["ConResultado"]
    resumen = resumen.sort_values(["TasaReprobacion", "Materia"], ascending=[False, True])
    etiquetas = resumen["IdCurso"].map(_etiquetas_materia(datos))
    if resumen["Carrera"].nunique() > 1:
        etiquetas = etiquetas + " · " + resumen["Carrera"]

    figura = go.Figure()
    for resultado, color in (("Aprobados", COLOR_BUENO), ("Reprobados", COLOR_MALO)):
        tasas = 100 * resumen[resultado] / resumen["ConResultado"]
        figura.add_bar(
            name=resultado,
            x=tasas,
            y=etiquetas,
            orientation="h",
            marker_color=color,
            text=tasas.map(formatear_porcentaje),
            textposition=["outside" if tasa == 0 else "auto" for tasa in tasas],
            outsidetextfont=dict(color=COLOR_TEXTO),
            cliponaxis=False,
            customdata=resumen[[resultado, "ConResultado"]].to_numpy(),
            hovertemplate=(
                "%{y}<br>%{fullData.name}: %{text}"
                " · %{customdata[0]} de %{customdata[1]}<extra></extra>"
            ),
        )

    altura = max(270, min(780, 150 + 54 * len(resumen)))
    estilizar_figura(figura, titulo_x="Porcentaje de resultados", altura=altura)
    figura.update_layout(barmode="group", bargap=0.34, bargroupgap=0.12)
    figura.update_xaxes(range=[0, 100], ticksuffix="%")
    figura.update_yaxes(
        autorange="reversed", categoryorder="array", categoryarray=etiquetas.tolist(),
        showgrid=False, tickformat=None, automargin=True,
    )
    st.plotly_chart(figura, use_container_width=True, config={"displayModeBar": False})


def _mostrar_detalle(datos, *, enlazar_materia=False):
    detalle = datos.copy()
    con_resultado = detalle["Aprobados"] + detalle["Reprobados"]
    detalle["PctAprobados"] = 100 * detalle["Aprobados"].div(con_resultado.where(con_resultado.gt(0)))
    detalle["PctReprobados"] = 100 * detalle["Reprobados"].div(con_resultado.where(con_resultado.gt(0)))
    sin_escala = detalle["PuntajeMaximo"].isna()
    detalle.loc[sin_escala, ["Aprobados", "Reprobados"]] = pd.NA
    columnas = [
        "Materia", "Instancia", "Seccion", "Grupo", "Docente", "Validacion",
        "Inscritos", "Rindieron", "Ausentes", "PresentesSinNota", "Aprobados", "PctAprobados",
        "Reprobados", "PctReprobados", "SinClasificar", "PuntajeMaximo", "Sede", "Carrera", "Semestre",
        "EstadoLote", "IdLote",
    ]
    render_titulo_seccion("Resultados por sección y grupo")
    titulos = {
        "Instancia": "Evaluación",
        "Seccion": "Sección",
        "Validacion": "Validación",
        "PresentesSinNota": "Presentes sin nota",
        "PctAprobados": "% aprobados",
        "PctReprobados": "% reprobados",
        "SinClasificar": "Sin clasificar",
        "PuntajeMaximo": "Puntaje máximo",
        "Semestre": "Semestre de la materia",
        "EstadoLote": "Estado en ERP",
        "IdLote": "ID lote",
    }
    if enlazar_materia:
        st.caption("Hacé clic en la materia para abrir el detalle de esa fila.")
        lote = tabla_con_enlaces(
            detalle[columnas], titulos, columna_enlace="Materia", id_fila="IdLote",
            formatos={"PctAprobados": "porcentaje", "PctReprobados": "porcentaje", "PuntajeMaximo": "decimal"},
            key="desempeno_asignatura_tabla_con_enlaces", etiqueta_tabla="Resultados por sección y grupo",
        )
        return lote if type(lote) is int and datos["IdLote"].eq(lote).any() else None

    st.dataframe(
        detalle[columnas],
        hide_index=True,
        width="stretch",
        column_config={
            **titulos,
            "Materia": st.column_config.TextColumn("Materia", pinned=True),
            "PctAprobados": st.column_config.NumberColumn(titulos["PctAprobados"], format="%.1f%%"),
            "PctReprobados": st.column_config.NumberColumn(titulos["PctReprobados"], format="%.1f%%"),
            "PuntajeMaximo": st.column_config.NumberColumn(titulos["PuntajeMaximo"], format="%.2f"),
        },
    )
    return None


def _actualizar_datos():
    cargar_periodos.clear()
    cargar_resultados_por_materia.clear()


def _elegir_periodo(estado, prefijo):
    periodo_col, actualizar_col = st.columns([3, 1], vertical_alignment="bottom")
    actualizar_col.button(
        "Actualizar datos", icon=":material/refresh:", width="stretch", on_click=_actualizar_datos,
    )

    try:
        periodos = cargar_periodos()
    except (pyodbc.Error, ValueError) as exc:
        log_exception("No se pudieron cargar los periodos de ERP.TEST", exc)
        st.error("No se pudieron consultar los periodos. Revisa la conexión a ERP.TEST e intenta actualizar.")
        return None
    if not periodos:
        st.info("ERP.TEST no tiene periodos académicos disponibles.")
        return None

    hoy = datetime.now(ZoneInfo("America/Asuncion"))
    periodo_actual = (str(hoy.year), "1" if hoy.month <= 6 else "2")
    return _seleccionar(
        periodo_col, "Periodo", periodos, estado, "periodo", prefijo, formato="-".join,
        predeterminado=periodo_actual if periodo_actual in periodos else periodos[0],
    )


def _cargar_datos(estado, prefijo):
    periodo = _elegir_periodo(estado, prefijo)
    if periodo is None:
        return None

    try:
        with st.spinner("Consultando resultados en ERP.TEST…"):
            datos, consultado = cargar_resultados_por_materia(*periodo)
    except (pyodbc.Error, ValueError) as exc:
        log_exception("No se pudieron cargar resultados por materia de ERP.TEST", exc)
        st.error("No se pudieron consultar los resultados. Revisa la conexión a ERP.TEST e intenta actualizar.")
        return None

    st.caption(f"ERP.TEST · Consultado el {consultado:%d/%m/%Y a las %H:%M}")
    if datos.empty:
        st.info("Todavía no hay resultados de evaluación para este periodo.")
        return None

    return _agregar_instancia(datos)


def _agregar_instancia(datos):
    mismo_tipo = datos["Evaluacion"].str.casefold().eq(datos["TipoEvaluacion"].str.casefold())
    datos["Instancia"] = datos["Evaluacion"].where(mismo_tipo, datos["Evaluacion"] + " · " + datos["TipoEvaluacion"])
    return datos


def _mostrar_materias(datos, filtros, pagina_asignatura):
    render_titulo_seccion("Resultados por materia")
    resumen = datos.groupby(
        ["IdCurso", "Materia", "Carrera"], as_index=False,
    )[["Inscritos", "Rindieron", "Aprobados", "Reprobados"]].sum()
    etiquetas = _etiquetas_materia(datos)
    varias_carreras = resumen["Carrera"].nunique() > 1
    anchos = [3, 1, 1, 1.25, 1.25]

    with st.container(key="desempeno_tabla_materias", border=True, gap="small"):
        for columna, titulo in zip(st.columns(anchos), ("Asignatura", "Inscritos", "Rindieron", "Aprobados", "Reprobados")):
            columna.markdown(f"**{titulo}**")

        for fila in resumen.sort_values(["Materia", "Carrera", "IdCurso"]).itertuples(index=False):
            materia, inscritos, rindieron, aprobados, reprobados = st.columns(anchos, vertical_alignment="center")
            etiqueta = etiquetas[fila.IdCurso]
            if varias_carreras:
                etiqueta = f"{etiqueta} · {fila.Carrera}"
            if boton_enlace(
                etiqueta, key=f"desempeno_materia_{fila.IdCurso}_{fila.Carrera}", contenedor=materia,
                width="stretch", disabled=pagina_asignatura is None,
            ):
                st.session_state.desempeno_abrir_asignatura = dict(
                    filtros, IdCurso=fila.IdCurso, Carrera=fila.Carrera, desde_resumen=True,
                )
                st.switch_page(pagina_asignatura)

            inscritos.write(formatear_entero(fila.Inscritos))
            rindieron.write(formatear_entero(fila.Rindieron))
            total = fila.Aprobados + fila.Reprobados
            for columna, cantidad in ((aprobados, fila.Aprobados), (reprobados, fila.Reprobados)):
                valor = formatear_entero(cantidad)
                if total:
                    valor += f" ({formatear_porcentaje(100 * cantidad / total)})"
                columna.write(valor)


def _criterios_calculo():
    with st.expander("Criterios de cálculo"):
        st.markdown(
            "- Inscritos corresponde al listado de cada evaluación. En el total, un alumno puede figurar "
            "en varias evaluaciones.\n"
            "- Rindieron corresponde a quienes figuran como presentes. Se aprueba desde el 60 % "
            "del puntaje máximo, inclusive.\n"
            "- Las tasas se calculan sobre presentes con nota válida. Las notas pendientes y "
            "los casos sin clasificación se muestran aparte.\n"
            "- Ante una nota repetida para el mismo alumno y evaluación en la misma sección, grupo "
            "y modalidad, se prioriza el lote validado. Los lotes rechazados quedan fuera del cálculo."
        )


def render(pagina_vinculada=None):
    render_cabecera_indicador("Resumen de desempeño", "Análisis de Desempeño")
    prefijo = "desempeno_v1"
    estado = st.session_state.setdefault(f"{prefijo}_filtros", {})
    datos = _cargar_datos(estado, prefijo)
    if datos is None:
        return

    with st.expander("Filtros", expanded=True):
        filtros = (*FILTROS_ACADEMICOS, ("Materia", "Materia"), *FILTROS_EVALUACION)
        datos = _aplicar_filtros(datos, filtros, estado, prefijo)

    if datos.empty:
        st.info("No hay resultados para los filtros seleccionados.")
        return

    render_titulo_seccion("Resumen de resultados")
    _mostrar_resumen(datos)
    _mostrar_grafico(datos)
    _mostrar_materias(datos, estado, pagina_vinculada)
    _criterios_calculo()


def _etiquetas_alumno(datos):
    personas = datos[["IdAlumno", "Alumno"]].dropna(subset=["IdAlumno"]).drop_duplicates("IdAlumno")
    nombres = personas["Alumno"]
    repetidos = nombres.str.casefold().duplicated(keep=False)
    etiquetas = nombres.where(~repetidos, nombres + " · ID " + personas["IdAlumno"].astype(int).astype(str))
    return dict(zip(personas["IdAlumno"].astype(int), etiquetas))


def _mostrar_alumnos(datos, estado, prefijo, pagina_estudiante):
    lotes = {
        fila.IdLote: f"{fila.Instancia} · Sección {fila.Seccion} · {fila.Grupo} · {fila.Sede} · Lote {fila.IdLote}"
        for fila in datos.itertuples(index=False)
    }
    lote = _seleccionar(
        st, "Evaluación, sección y grupo", list(lotes), estado, "IdLote", prefijo,
        predeterminado=next(iter(lotes)) if len(lotes) == 1 else None,
        placeholder="Seleccioná un grupo de evaluación", formato=lotes.__getitem__,
    )
    if lote is None:
        return

    datos_lote = datos.loc[datos["IdLote"].eq(lote)]
    fila = datos_lote.iloc[0]
    st.caption(f"{fila.Instancia} · Sección {fila.Seccion} · {fila.Grupo} · {fila.Docente}")
    _mostrar_resumen(datos_lote)

    try:
        with st.spinner("Consultando los resultados por alumno…"):
            alumnos = cargar_resultados_por_alumno(*estado["periodo"], int(lote))
    except (pyodbc.Error, ValueError) as exc:
        log_exception("No se pudieron cargar los resultados por alumno de ERP.TEST", exc)
        st.error("No se pudo consultar el listado de alumnos. Intenta nuevamente.")
        return

    if alumnos.empty:
        st.info("El grupo seleccionado no tiene registros de alumnos.")
        return

    render_titulo_seccion("Alumnos")
    if pagina_estudiante is not None:
        etiquetas = _etiquetas_alumno(alumnos)
        lista = alumnos.assign(Alumno=alumnos["IdAlumno"].map(etiquetas).fillna(alumnos["Alumno"]))
        st.caption("Hacé clic en el nombre para abrir la ficha del estudiante.")
        alumno = tabla_con_enlaces(
            lista, {"PuntajeMaximo": "Puntaje máximo"}, columna_enlace="Alumno", id_fila="IdAlumno",
            formatos={"Puntaje": "decimal", "PuntajeMaximo": "decimal"},
            key=f"{prefijo}_alumnos_{lote}", etiqueta_tabla="Alumnos del grupo", ocultar_id=True,
        )
        if type(alumno) is int and alumno in etiquetas:
            st.session_state.desempeno_abrir_estudiante = {
                "IdAlumno": alumno, "Alumno": etiquetas[alumno], "periodo": estado["periodo"],
                "IdLoteOrigen": int(lote), "desde_grupo": True,
            }
            st.switch_page(pagina_estudiante)
        return

    st.dataframe(
        alumnos.drop(columns="IdAlumno"), hide_index=True, width="stretch",
        column_config={
            "Alumno": st.column_config.TextColumn("Alumno", pinned=True),
            "Puntaje": st.column_config.NumberColumn("Puntaje", format="%.2f"),
            "PuntajeMaximo": st.column_config.NumberColumn("Puntaje máximo", format="%.2f"),
        },
    )


def _filtros_vista(prefijo, entrada):
    contexto = st.session_state.pop(entrada, None)
    if contexto is not None:
        for campo in contexto:
            st.session_state.pop(f"{prefijo}_{campo}", None)
        st.session_state[f"{prefijo}_filtros"] = contexto
    return st.session_state.setdefault(f"{prefijo}_filtros", {})


def _cargar_asignatura(estado, prefijo):
    datos = _cargar_datos(estado, prefijo)
    if datos is None:
        return None

    with st.expander("Filtros", expanded=True):
        datos = _aplicar_filtros(datos, FILTROS_ACADEMICOS, estado, prefijo)
        etiquetas = _etiquetas_materia(datos)
        materia = _seleccionar(
            st, "Materia", list(etiquetas), estado, "IdCurso", prefijo,
            formato=etiquetas.__getitem__, placeholder="Seleccioná una materia",
        )
        if materia is not None:
            datos = _aplicar_filtros(
                datos.loc[datos["IdCurso"].eq(materia)], FILTROS_EVALUACION, estado, prefijo,
            )

    if materia is None:
        st.info("Seleccioná una materia para consultar sus resultados.")
        return None

    return datos, etiquetas[materia]


def _puede_ver_alumnos():
    permisos = set(st.session_state.get("permisos") or [])
    return st.session_state.get("rol") == "ADMIN" or bool(
        permisos.intersection({version_permission_key(VERSION_1), permission_key(VERSION_1, "listado_alumnos")})
    )


def render_asignatura(pagina_vinculada=None, pagina_detalle=None):
    prefijo = "desempeno_asignatura"
    estado = _filtros_vista(prefijo, "desempeno_abrir_asignatura")
    if pagina_vinculada is not None and estado.get("desde_resumen"):
        if boton_enlace("Volver al resumen", key="desempeno_volver_resumen", volver=True):
            st.switch_page(pagina_vinculada)

    render_cabecera_indicador("Asignatura", "Análisis de Desempeño")
    asignatura = _cargar_asignatura(estado, prefijo)
    if asignatura is None:
        return

    datos, etiqueta = asignatura
    render_titulo_seccion(etiqueta)
    _mostrar_resumen(datos)

    puede_abrir = pagina_detalle is not None and _puede_ver_alumnos()
    lote = _mostrar_detalle(datos, enlazar_materia=puede_abrir)
    if lote is not None:
        fila = datos.loc[datos["IdLote"].eq(lote)].iloc[0]
        campos = ("IdCurso", "IdLote", *(campo for campo, _ in (*FILTROS_ACADEMICOS, *FILTROS_EVALUACION)))
        contexto = dict(estado, desde_asignatura=True)
        contexto.update(fila[list(campos)].to_dict())
        st.session_state.desempeno_abrir_detalle_grupo = contexto
        st.switch_page(pagina_detalle)

    _criterios_calculo()


def render_detalle_grupo(pagina_asignatura=None, pagina_estudiante=None):
    if not _puede_ver_alumnos():
        st.warning("El detalle por alumno requiere acceso a Listado de Alumnos en Indicadores Versión 1.")
        return

    prefijo = "desempeno_detalle_grupo"
    estado = _filtros_vista(prefijo, "desempeno_abrir_detalle_grupo")
    if pagina_asignatura is not None and estado.get("desde_asignatura"):
        if boton_enlace("Volver a Asignatura", key="desempeno_volver_asignatura", volver=True):
            st.switch_page(pagina_asignatura)

    render_cabecera_indicador("Detalle por sección y grupo", "Análisis de Desempeño")
    asignatura = _cargar_asignatura(estado, prefijo)
    if asignatura is None:
        return

    datos, etiqueta = asignatura
    render_titulo_seccion(etiqueta)
    _mostrar_alumnos(datos, estado, prefijo, pagina_estudiante)
    _criterios_calculo()


def _buscar_estudiante(estado, prefijo):
    with st.form(f"{prefijo}_buscar", border=False):
        texto_col, boton_col = st.columns([3, 1], vertical_alignment="bottom")
        texto = texto_col.text_input("Buscar estudiante por nombre o apellido", max_chars=120)
        buscar = boton_col.form_submit_button("Buscar", icon=":material/search:", width="stretch")

    if buscar:
        estado.pop("coincidencias", None)
        estado.pop("IdAlumnoBusqueda", None)
        st.session_state.pop(f"{prefijo}_IdAlumnoBusqueda", None)

        if len("".join(texto.split())) < 2:
            st.info("Escribí al menos dos caracteres para buscar.")
            return None

        try:
            with st.spinner("Buscando estudiantes en ERP.TEST…"):
                estado["coincidencias"] = _etiquetas_alumno(buscar_estudiantes(texto))
        except (pyodbc.Error, ValueError) as exc:
            log_exception("No se pudo buscar estudiantes en ERP.TEST", exc)
            st.error("No se pudo completar la búsqueda. Revisa la conexión a ERP.TEST e intenta nuevamente.")
            return None

    coincidencias = estado.get("coincidencias")
    if coincidencias is None:
        return None
    if not coincidencias:
        st.info("No se encontraron estudiantes con evaluaciones para esa búsqueda.")
        return None
    if len(coincidencias) == 1:
        return next(iter(coincidencias.items()))
    if len(coincidencias) > 25:
        st.caption("Se muestran las primeras 25 coincidencias. Podés agregar otro nombre o apellido para acotar la búsqueda.")

    alumno = _seleccionar(
        st, "Estudiantes encontrados", list(coincidencias)[:25], estado, "IdAlumnoBusqueda", prefijo,
        formato=coincidencias.__getitem__, placeholder="Seleccioná un estudiante",
    )
    return (alumno, coincidencias[alumno]) if alumno is not None else None


def _mostrar_historial_estudiante(datos):
    aprobadas = datos["Resultado"].eq("Aprobado")
    reprobadas = datos["Resultado"].eq("Reprobado")
    render_tarjetas_kpi([
        {"etiqueta": "Materias", "valor": formatear_entero(datos["IdCurso"].nunique())},
        {"etiqueta": "Evaluaciones en el listado", "valor": formatear_entero(len(datos))},
        {"etiqueta": "Evaluaciones aprobadas", "valor": formatear_entero(aprobadas.sum()), "color": COLOR_BUENO},
        {"etiqueta": "Evaluaciones reprobadas", "valor": formatear_entero(reprobadas.sum()), "color": COLOR_MALO},
    ])

    detalle = datos.copy()
    con_nota_valida = aprobadas | reprobadas
    detalle["PctPuntaje"] = 100 * detalle["Puntaje"].where(con_nota_valida).div(
        detalle["PuntajeMaximo"].where(con_nota_valida),
    )
    columnas = [
        "Materia", "PeriodoLectivo", "Instancia", "Seccion", "Grupo", "Presencia", "Puntaje", "PuntajeMaximo",
        "PctPuntaje", "Resultado", "Validacion", "Docente", "Sede", "Carrera", "Semestre",
    ]
    render_titulo_seccion("Resultados por evaluación")
    st.dataframe(
        detalle[columnas], hide_index=True, width="stretch",
        column_config={
            "Materia": st.column_config.TextColumn("Materia", pinned=True),
            "PeriodoLectivo": "Periodo",
            "Instancia": "Evaluación",
            "Seccion": "Sección",
            **{
                campo: st.column_config.NumberColumn(titulo, format=formato) | {"alignment": "left"}
                for campo, titulo, formato in (
                    ("Puntaje", "Puntaje", "%.2f"),
                    ("PuntajeMaximo", "Puntaje máximo", "%.2f"),
                    ("PctPuntaje", "% obtenido", "%.1f%%"),
                )
            },
            "Validacion": "Validación",
            "Semestre": "Semestre de la materia",
        },
    )


def render_estudiante(pagina_grupo=None):
    if not _puede_ver_alumnos():
        st.warning("El detalle por alumno requiere acceso a Listado de Alumnos en Indicadores Versión 1.")
        return

    prefijo = "desempeno_estudiante"
    estado = _filtros_vista(prefijo, "desempeno_abrir_estudiante")
    if pagina_grupo is not None and estado.get("desde_grupo"):
        if boton_enlace("Volver al grupo", key="desempeno_volver_grupo", volver=True):
            st.switch_page(pagina_grupo)

    render_cabecera_indicador("Estudiante", "Análisis de Desempeño")
    seleccionado = _buscar_estudiante(estado, prefijo)
    if seleccionado is None and "coincidencias" in estado:
        return
    if seleccionado is not None and seleccionado[0] != estado.get("IdAlumno"):
        estado["IdAlumno"], estado["Alumno"] = seleccionado
        estado.pop("IdLoteOrigen", None)
        estado.pop("evaluaciones", None)
        for campo in ("periodo", *(campo for campo, _ in FILTROS_ESTUDIANTE)):
            estado.pop(campo, None)
            st.session_state.pop(f"{prefijo}_{campo}", None)

    alumno = estado.get("IdAlumno")
    if alumno is None:
        return

    render_titulo_seccion(estado["Alumno"])
    periodo_col, actualizar_col = st.columns([3, 1], vertical_alignment="bottom")
    if actualizar_col.button("Actualizar", icon=":material/refresh:", width="stretch"):
        estado.pop("evaluaciones", None)

    # Solo se mantiene el historial de la ficha activa, en la sesión del operador.
    if "evaluaciones" not in estado:
        try:
            with st.spinner("Consultando las evaluaciones del estudiante…"):
                estado["evaluaciones"] = cargar_resultados_estudiante(int(alumno))
        except (pyodbc.Error, ValueError) as exc:
            log_exception("No se pudieron consultar las evaluaciones del estudiante de ERP.TEST", exc)
            st.error("No se pudieron consultar las evaluaciones. Revisa la conexión a ERP.TEST e intenta actualizar.")
            return

    datos = estado["evaluaciones"]
    if datos.empty:
        st.info("El estudiante seleccionado no tiene evaluaciones disponibles.")
        return

    periodos = list(datos[["Periodo", "SubPeriodo"]].drop_duplicates().itertuples(index=False, name=None))
    periodos.sort(key=lambda par: (_orden(par[0]), _orden(par[1])), reverse=True)
    periodo = _seleccionar(
        periodo_col, "Periodo", [(), *periodos], estado, "periodo", prefijo,
        formato=lambda par: "-".join(par) if par else "Todos los periodos",
        predeterminado=periodos[0] if len(periodos) == 1 else (),
    )
    if periodo:
        datos = datos.loc[datos["Periodo"].eq(periodo[0]) & datos["SubPeriodo"].eq(periodo[1])]

    origen = estado.get("IdLoteOrigen")
    if origen is not None:
        datos = datos.sort_values("IdLote", key=lambda lotes: lotes.ne(origen), kind="stable")

    datos = _agregar_instancia(datos.assign(PeriodoLectivo=datos["Periodo"] + "-" + datos["SubPeriodo"]))
    with st.expander("Filtros", expanded=True):
        datos = _aplicar_filtros(datos, FILTROS_ESTUDIANTE, estado, prefijo)
    if datos.empty:
        st.info("No hay evaluaciones para los filtros seleccionados.")
        return

    _mostrar_historial_estudiante(datos)
    _criterios_calculo()
