import os

import pandas as pd
import pyarrow.parquet as pq
import streamlit as st

from utils import data_config, db_pia
from utils.data_loader import get_current_version, get_data_path, data_file_mtime
from utils.system_logging import log_exception


INDICADOR_GENERAL = "avance_general"
INDICADOR_DETALLE = "avance_por_materia_seccion_grupo"
INDICADOR_ALUMNO = "avance_por_alumno"

INDICADOR_GENERAL_DOCENTE = "avance_general_docente"
INDICADOR_DOCENTE_DETALLE = "avance_por_docente"

INDICADOR_GENERAL_PARES = "avance_general_pares"
INDICADOR_DETALLE_PARES = "avance_por_par_docente"
INDICADOR_CRITERIO_PARES = "resultado_pares_por_criterio"
INDICADOR_DIMENSION_PARES = "resultado_pares_por_dimension"

# Indicadores de RESULTADOS (puntajes 1..5) — sólo la EV1 (opinión del
# estudiante) los trae; ver "INDICADORES - RESULTADOS" en
# services/etl/encuestas_etl.py. Consolidación método A (promedio de
# promedios). Los % favorable/neutral/desfavorable y dist_1..5 son sobre el
# total plano de respuestas válidas, así que no "cuadran" con `promedio`.
INDICADOR_RESULTADO_GENERAL = "resultado_general"
INDICADOR_RESULTADO_DIMENSION = "resultado_por_dimension"
INDICADOR_RESULTADO_INDICADOR = "resultado_por_indicador"
INDICADOR_RESULTADO_CRITERIO = "resultado_por_criterio"
INDICADOR_RESULTADO_DOCENTE = "resultado_por_docente"
INDICADOR_RESPUESTAS_LIBRES = "respuestas_libres"

TIPO_ALUMNOS_DOCENTE = "ENCUESTA ALUMNOS A DOCENTES"
TIPO_AUTOEVALUACION_DOCENTE = "ENCUESTA AUTOEVALUACIÓN DOCENTE"
TIPO_EVALUACION_PARES = "ENCUESTA EVALUACIÓN DE PARES"

SEDE_ASUNCION = "Asunción"
SEDE_CIUDAD_DEL_ESTE = "Ciudad del Este"

# Lista fija: se muestran ambas sedes aunque todavía no haya datos cargados
# para alguna de ellas (por ahora sólo Ciudad del Este tiene encuestas).
SEDES = [SEDE_ASUNCION, SEDE_CIUDAD_DEL_ESTE]

# Traduce el código guardado en pia_encuesta_etl_config.tipo_encuesta (ver
# utils/db_pia.py) a la etiqueta usada acá y en modules/encuestas.py. Se
# mantiene esta capa para no tener que cambiar el resto del módulo (ni
# modules/encuestas.py, que importa estas constantes directamente).
_TIPO_CODE_TO_LABEL = {
    "ALUMNO_DOCENTE": TIPO_ALUMNOS_DOCENTE,
    "AUTOEVAL_DOCENTE": TIPO_AUTOEVALUACION_DOCENTE,
    "EVALUACION_PARES": TIPO_EVALUACION_PARES,
}

DATASETS_DIR = "assets/data/encuestas"


def _dataset_parquet_path(dataset_name):
    return f"{DATASETS_DIR}/{dataset_name}.parquet"


@st.cache_data(ttl=3600, show_spinner=False)
def _construir_registro_cached():
    """Construye y cachea el diccionario de configuración de encuestas y las rutas de parquets.
    El TTL de 1 hora evita reconectar a MySQL en cada rerun. Se invalida explícitamente
    al guardar cambios desde el panel de administración."""
    registro = {}
    rutas_global = {}
    rutas_v1 = {}
    rutas_v2 = {}

    for cfg in db_pia.get_encuesta_etl_configs():
        tipo_label = _TIPO_CODE_TO_LABEL.get(cfg["tipo_encuesta"])
        if tipo_label is None:
            continue

        dataset_name = cfg["dataset_name"]

        if cfg["scope_mode"] == "GLOBAL":
            dataset_path = _dataset_parquet_path(dataset_name)
            if not os.path.exists(dataset_path):
                continue
            rutas_global[dataset_name] = dataset_path
            scope = "global"
        else:
            path_v1 = _dataset_parquet_path(f"{dataset_name}_v1")
            path_v2 = _dataset_parquet_path(f"{dataset_name}_v2")
            if not os.path.exists(path_v1) and not os.path.exists(path_v2):
                continue
            if os.path.exists(path_v1):
                rutas_v1[dataset_name] = path_v1
            if os.path.exists(path_v2):
                rutas_v2[dataset_name] = path_v2
            scope = None

        nombre_encuesta = (
            f"EV1 - {tipo_label} {cfg['periodo']}"
            if tipo_label == TIPO_ALUMNOS_DOCENTE
            else f"EV2 - {tipo_label} {cfg['periodo']}"
            if tipo_label == TIPO_AUTOEVALUACION_DOCENTE
            else f"EV3 - {tipo_label} {cfg['periodo']}"
            if tipo_label == TIPO_EVALUACION_PARES
            else f"{tipo_label} {cfg['periodo']}"
        )
        (
            registro
            .setdefault(cfg["sede"], {})
            .setdefault(cfg["periodo"], {})
            .setdefault(cfg["carrera"], {})
        )[tipo_label] = {
            "dataset": dataset_name,
            "nombre": nombre_encuesta,
            "scope": scope,
        }
    return registro, rutas_global, rutas_v1, rutas_v2


def _construir_registro():
    """Arma sede -> periodo -> carrera -> tipo -> {dataset, nombre, scope} a
    partir de pia_encuesta_etl_config y sincroniza siempre utils.data_config.DATASETS
    en memoria incluso cuando el registro proviene de la caché de Streamlit."""
    registro, rutas_global, rutas_v1, rutas_v2 = _construir_registro_cached()
    for ds_name, ds_path in rutas_global.items():
        data_config.DATASETS.setdefault("global", {})[ds_name] = ds_path
    for ds_name, ds_path in rutas_v1.items():
        data_config.DATASETS.setdefault("indicadores_v1", {})[ds_name] = ds_path
    for ds_name, ds_path in rutas_v2.items():
        data_config.DATASETS.setdefault("indicadores_v2", {})[ds_name] = ds_path
    return registro


def invalidar_cache_encuestas():
    """Limpia la caché en memoria de configuración de encuestas para sincronizar cambios del admin."""
    _construir_registro_cached.clear()


COLUMNAS_DETALLE = [
    "materia",
    "seccion",
    "grupo",
    "docente",
    "docente_id",
    "alumnos_esperados",
    "alumnos_que_respondieron",
    "porcentaje_avance",
]

COLUMNAS_ALUMNO = [
    "materia",
    "seccion",
    "grupo",
    "docente",
    "docente_id",
    "system_id",
    "alumno",
    "planificacion_id",
    "respondio",
]

COLUMNAS_DOCENTE_DETALLE = [
    "materia",
    "seccion",
    "grupo",
    "docente",
    "docente_id",
    "planificacion_id",
    "respondio",
    "criterios_respondidos",
    "estado_ev2",
]

COLUMNAS_PARES_DETALLE = [
    "planificacion_id",
    "materia",
    "seccion",
    "grupo",
    "grupo_evaluador",
    "grupo_evaluado",
    "evaluador_id",
    "evaluador",
    "evaluado_id",
    "evaluado",
    "docente_id",
    "docente",
    "n_docentes_seccion",
    "pares_esperados_seccion",
    "respondio",
    "criterios_respondidos",
    "estado_ev3",
    "puntaje_promedio",
    "promedio_dim_1",
    "promedio_dim_2",
    "promedio_dim_3",
    "promedio_dim_4",
]

COLUMNAS_PARES_CRITERIO = [
    "materia",
    "seccion",
    "grupo",
    "evaluador_id",
    "evaluador",
    "evaluado_id",
    "evaluado",
    "docente_id",
    "docente",
    "id_dimension",
    "dimension_nombre",
    "orden_dimension",
    "id_criterio",
    "criterio_nombre",
    "orden",
    "puntaje",
    "nivel_respuesta",
]

COLUMNAS_PARES_DIMENSION = [
    "id_dimension",
    "dimension_nombre",
    "orden",
    "promedio",
    "pct_favorable",
    "pct_basico",
    "pct_insuficiente",
    "dist_1",
    "dist_2",
    "dist_3",
    "dist_4",
    "n_criterios",
    "n_respuestas",
    "descriptor",
    "delta_vs_general",
]

# Orden de columnas para las tablas de RESULTADOS. Los loaders intersectan
# con lo que realmente trae el parquet, así que sobrar/faltar una columna no
# rompe (p. ej. datasets viejos sin resultados). `orden` es el número al
# inicio del texto (criterio "1.".."16.", indicador "1.".."10.", dimensión
# "Dimensión 1:".."Dimensión 5:") y se usa para ordenar.
COLUMNAS_RESULTADO_DIMENSION = [
    "id_dimension",
    "dimension_nombre",
    "orden",
    "promedio",
    "pct_favorable",
    "pct_desfavorable",
    "n_indicadores",
    "n_respuestas",
    "delta_vs_general",
]

COLUMNAS_RESULTADO_INDICADOR = [
    "id_dimension",
    "dimension_nombre",
    "id_indicador",
    "indicador_nombre",
    "orden",
    "promedio",
    "pct_favorable",
    "pct_desfavorable",
    "descriptor",
    "n_criterios",
    "n_respuestas",
]

COLUMNAS_RESULTADO_CRITERIO = [
    "id_dimension",
    "dimension_nombre",
    "id_indicador",
    "indicador_nombre",
    "id_criterio",
    "criterio_nombre",
    "orden",
    "promedio",
    "pct_favorable",
    "pct_neutral",
    "pct_desfavorable",
    "dist_1",
    "dist_2",
    "dist_3",
    "dist_4",
    "dist_5",
    "n_respuestas",
]

COLUMNAS_RESULTADO_DOCENTE = [
    "docente",
    "docente_id",
    "promedio",
    "descriptor",
    "promedio_dim_1",
    "promedio_dim_2",
    "promedio_dim_3",
    "promedio_dim_4",
    "promedio_dim_5",
    "n_evaluaciones_recibidas",
    "n_respuestas_validas",
]

COLUMNAS_RESPUESTAS_LIBRES = [
    "materia",
    "docente",
    "docente_id",
    "seccion",
    "grupo",
    "pregunta",
    "respuesta",
]


def listar_sedes_encuestas():
    return SEDES


def listar_periodos_encuestas(sede):
    return sorted(_construir_registro().get(sede, {}).keys())


def listar_carreras_encuesta(sede, periodo):
    return sorted(_construir_registro().get(sede, {}).get(periodo, {}).keys())


def listar_tipos_encuesta(sede, periodo, carrera):
    """Devuelve [(tipo, label), ...] disponibles para sede/periodo/carrera."""
    tipos = _construir_registro().get(sede, {}).get(periodo, {}).get(carrera, {})
    resultado = []
    for tipo, info in tipos.items():
        vigencia, _ = load_encuestas_metadata(sede, periodo, carrera, tipo)
        label = f"{info['nombre']} ({vigencia})" if vigencia else info["nombre"]
        resultado.append((tipo, label))
    return resultado


def _get_encuesta_info(sede, periodo, carrera, tipo):
    try:
        return _construir_registro()[sede][periodo][carrera][tipo]
    except KeyError as exc:
        raise KeyError(
            f"Encuesta no configurada para sede={sede} / periodo={periodo} "
            f"/ carrera={carrera} / tipo={tipo}"
        ) from exc


def get_encuesta_nombre(sede, periodo, carrera, tipo):
    return _get_encuesta_info(sede, periodo, carrera, tipo)["nombre"]


def get_encuestas_dataset(sede, periodo, carrera, tipo):
    return _get_encuesta_info(sede, periodo, carrera, tipo)["dataset"]


def get_encuesta_scope(sede, periodo, carrera, tipo):
    """Scope bajo el que vive el dataset en utils/data_config.py: "global"
    si la config tiene scope_mode=GLOBAL, o si no, la versión activa en ese
    momento (indicadores_v1/v2)."""
    info = _get_encuesta_info(sede, periodo, carrera, tipo)
    return info.get("scope") or get_current_version()


@st.cache_data(show_spinner=False)
def _read_encuestas_parquet(dataset_name, version, mtime):
    try:
        return pd.read_parquet(get_data_path(dataset_name, version))
    except Exception as exc:
        log_exception(f"No se pudieron cargar datos de encuestas: {dataset_name} ({version})", exc)
        return pd.DataFrame()


def load_encuestas_raw(sede, periodo, carrera, tipo):
    dataset_name = get_encuestas_dataset(sede, periodo, carrera, tipo)
    # El scope (versión activa o "global") se pasa explícito como parte de la
    # clave de caché de _read_encuestas_parquet: sin esto, cambiar de V1 a V2
    # con la misma sede/periodo/carrera/tipo devolvería datos cacheados de la
    # otra versión. El mtime del archivo también entra en la clave: sin esto,
    # el cron regenerando el parquet mientras el proceso de Streamlit sigue
    # corriendo dejaría el dashboard mostrando datos viejos hasta reiniciar.
    scope = get_encuesta_scope(sede, periodo, carrera, tipo)
    mtime = data_file_mtime(dataset_name, scope)
    return _read_encuestas_parquet(dataset_name, scope, mtime)


@st.cache_data(show_spinner=False)
def _read_encuestas_metadata_fast(dataset_name, scope, mtime):
    """Lee únicamente la fila inicial de metadatos (vigencia, semestres_habilitados) usando pyarrow.
    Acelera drásticamente la carga de selectores de encuestas al no cargar millones de registros a pandas."""
    try:
        path = get_data_path(dataset_name, scope)
        if not os.path.exists(path):
            return None, None
        pf = pq.ParquetFile(path)
        schema_names = set(pf.schema.names)
        cols = [c for c in ["vigencia", "semestres_habilitados"] if c in schema_names]
        if not cols:
            return None, None
        tbl = pf.read_row_group(0, columns=cols)
        if tbl.num_rows == 0:
            return None, None
        df_row = tbl.slice(0, 1).to_pandas()
        fila = df_row.iloc[0]
        vigencia = fila.get("vigencia")
        semestres_habilitados = fila.get("semestres_habilitados")
        return (
            vigencia if _valor_valido_metadata(vigencia) else None,
            semestres_habilitados if _valor_valido_metadata(semestres_habilitados) else None,
        )
    except Exception as exc:
        log_exception(f"No se pudieron leer metadatos de forma rápida para {dataset_name}", exc)
        return None, None


def load_encuestas_metadata(sede, periodo, carrera, tipo):
    """(vigencia, semestres_habilitados) tal como vienen en el parquet de
    origen (columnas "vigencia" y "semestres_habilitados"), con lectura columnar optimizada."""
    try:
        dataset_name = get_encuestas_dataset(sede, periodo, carrera, tipo)
        scope = get_encuesta_scope(sede, periodo, carrera, tipo)
    except KeyError:
        return None, None
    mtime = data_file_mtime(dataset_name, scope)
    vigencia, semestres = _read_encuestas_metadata_fast(dataset_name, scope, mtime)
    if vigencia is not None or semestres is not None:
        return vigencia, semestres

    # Fallback de respaldo usando carga regular
    df = load_encuestas_raw(sede, periodo, carrera, tipo)
    if df.empty:
        return None, None
    fila = df.iloc[0]
    vigencia = fila.get("vigencia")
    semestres_habilitados = fila.get("semestres_habilitados")
    return (
        vigencia if _valor_valido_metadata(vigencia) else None,
        semestres_habilitados if _valor_valido_metadata(semestres_habilitados) else None,
    )


def _valor_valido_metadata(valor):
    try:
        return valor is not None and not pd.isna(valor)
    except TypeError:
        return valor is not None


def _compute_general_from_alumnos(df_alu):
    """Calcula el resumen general a partir del detalle por alumno, asegurando
    que tanto v1 como v2 (alumnos activos) tengan sus cifras exactas y consistentes."""
    if df_alu.empty:
        return None

    # Pares únicos alumno x planificación (materias que debe responder)
    if "system_id" in df_alu.columns and "planificacion_id" in df_alu.columns:
        pares = df_alu.drop_duplicates(subset=["system_id", "planificacion_id"])
    else:
        pares = df_alu

    id_col = "system_id" if "system_id" in pares.columns else "alumno"
    esperados = int(pares[id_col].nunique())
    if esperados == 0:
        return None

    respondieron_al_menos_una = int(pares.loc[pares["respondio"] == True, id_col].nunique())
    respondieron_todas = int(pares.groupby(id_col)["respondio"].all().sum())

    encuestas_esp = len(pares)
    encuestas_resp = int(pares["respondio"].sum())
    encuestas_pend = max(encuestas_esp - encuestas_resp, 0)
    pct_enc = round(encuestas_resp / encuestas_esp * 100, 2) if encuestas_esp > 0 else 0.0

    return {
        "alumnos_unicos_esperados": esperados,
        "alumnos_unicos_que_respondieron_al_menos_una": respondieron_al_menos_una,
        "porcentaje_avance_alumnos": round(respondieron_al_menos_una / esperados * 100, 2),
        "alumnos_unicos_que_respondieron_todas": respondieron_todas,
        "porcentaje_avance_alumnos_todas": round(respondieron_todas / esperados * 100, 2),
        "encuestas_esperadas": encuestas_esp,
        "encuestas_respondidas": encuestas_resp,
        "encuestas_pendientes": encuestas_pend,
        "porcentaje_avance_encuestas": pct_enc,
    }


def load_encuestas_general(sede, periodo, carrera, tipo):
    """Fila única con los totales generales de avance de la encuesta.
    Para versión 2 (alumnos activos), calcula los totales dinámicamente desde el detalle
    filtrado de alumnos para reflejar fielmente la cantidad de alumnos activos."""
    df = load_encuestas_raw(sede, periodo, carrera, tipo)
    if df.empty:
        return None

    scope = get_encuesta_scope(sede, periodo, carrera, tipo)
    df_alu = df[df["indicador"] == INDICADOR_ALUMNO]

    # En versión 2 (alumnos activos según corte) recalculamos para que las cifras
    # coincidan exactamente con la cantidad de alumnos activos del dataset v2
    if scope == "indicadores_v2" and not df_alu.empty:
        computed = _compute_general_from_alumnos(df_alu)
        if computed is not None:
            df_gen = df[df["indicador"] == INDICADOR_GENERAL]
            if not df_gen.empty:
                fila = df_gen.iloc[0].copy()
                for k, v in computed.items():
                    fila[k] = v
                return fila
            return pd.Series(computed)

    df_gen = df[df["indicador"] == INDICADOR_GENERAL]
    if not df_gen.empty:
        return df_gen.iloc[0]
    return _compute_general_from_alumnos(df_alu)


def load_encuestas_detalle(sede, periodo, carrera, tipo):
    """Detalle de avance por materia/sección/grupo/docente."""
    df = load_encuestas_raw(sede, periodo, carrera, tipo)
    if df.empty:
        return pd.DataFrame(columns=COLUMNAS_DETALLE)
    df_det = df[df["indicador"] == INDICADOR_DETALLE]
    cols = [c for c in COLUMNAS_DETALLE if c in df_det.columns]
    return df_det[cols].reset_index(drop=True)


def load_encuestas_alumnos(sede, periodo, carrera, tipo):
    """Detalle a nivel de alumno (1 fila por alumno x materia/sección/grupo),
    usado para calcular avances por distinct real en vez de sumar conteos
    ya agregados por docente."""
    df = load_encuestas_raw(sede, periodo, carrera, tipo)
    if df.empty:
        return pd.DataFrame(columns=COLUMNAS_ALUMNO)
    df_alu = df[df["indicador"] == INDICADOR_ALUMNO]
    cols = [c for c in COLUMNAS_ALUMNO if c in df_alu.columns]
    return df_alu[cols].reset_index(drop=True)


def _cargar_parquet_directo_ev2(sede, periodo, carrera, tipo) -> pd.DataFrame:
    """Lee directamente el archivo parquet de EV2 en assets/data/encuestas/ si el cargador
    general devolvió un conjunto vacío o desactualizado."""
    try:
        info = _get_encuesta_info(sede, periodo, carrera, tipo)
        ds_name = info.get("dataset")
        if ds_name:
            ruta = _dataset_parquet_path(ds_name)
            if os.path.exists(ruta):
                return pd.read_parquet(ruta)
    except Exception:
        pass
    ruta_def = _dataset_parquet_path("encuestas_docente_autoeval_20261")
    if os.path.exists(ruta_def):
        try:
            return pd.read_parquet(ruta_def)
        except Exception:
            pass
    return pd.DataFrame()


def load_autoeval_docente_general(sede, periodo, carrera, tipo):
    """Fila única con los totales generales de avance de la autoevaluación
    docente (docentes únicos esperados / que respondieron), o None."""
    df = load_encuestas_raw(sede, periodo, carrera, tipo)
    df_det_test = df[df["indicador"] == INDICADOR_DOCENTE_DETALLE] if not df.empty and "indicador" in df.columns else pd.DataFrame()
    if df.empty or (not df_det_test.empty and "respondio" in df_det_test.columns and not df_det_test["respondio"].any()):
        df_dir = _cargar_parquet_directo_ev2(sede, periodo, carrera, tipo)
        if not df_dir.empty:
            df = df_dir
    if df.empty:
        return None
    df_gen = df[df["indicador"] == INDICADOR_GENERAL_DOCENTE]
    return df_gen.iloc[0] if not df_gen.empty else None


def load_autoeval_docente_detalle(sede, periodo, carrera, tipo):
    """Detalle de autoevaluación docente: 1 fila por docente x materia/
    sección/grupo que dicta, con si respondió o no su autoevaluación para
    ese grupo."""
    df = load_encuestas_raw(sede, periodo, carrera, tipo)
    df_det = df[df["indicador"] == INDICADOR_DOCENTE_DETALLE] if not df.empty and "indicador" in df.columns else pd.DataFrame()
    if df_det.empty or ("respondio" in df_det.columns and not df_det["respondio"].any()):
        df_dir = _cargar_parquet_directo_ev2(sede, periodo, carrera, tipo)
        if not df_dir.empty and "indicador" in df_dir.columns:
            df_det = df_dir[df_dir["indicador"] == INDICADOR_DOCENTE_DETALLE]
    if df_det.empty:
        return pd.DataFrame(columns=COLUMNAS_DOCENTE_DETALLE)
    cols = [c for c in COLUMNAS_DOCENTE_DETALLE if c in df_det.columns]
    return df_det[cols].reset_index(drop=True)


def _cargar_parquet_directo_ev3(sede, periodo, carrera, tipo) -> pd.DataFrame:
    """Lee directamente el archivo parquet de EV3 (Coevaluación de Pares) en assets/data/encuestas/
    si el cargador general devolvió un conjunto vacío o desactualizado."""
    try:
        info = _get_encuesta_info(sede, periodo, carrera, tipo)
        ds_name = info.get("dataset")
        if ds_name:
            ruta = _dataset_parquet_path(ds_name)
            if os.path.exists(ruta):
                return pd.read_parquet(ruta)
    except Exception:
        pass
    ruta_def = _dataset_parquet_path("encuestas_evaluacion_pares_20261")
    if os.path.exists(ruta_def):
        try:
            return pd.read_parquet(ruta_def)
        except Exception:
            pass
    return pd.DataFrame()


def load_evaluacion_pares_general(sede, periodo, carrera, tipo):
    """Fila única con los totales generales de avance de Coevaluación entre Docentes Pares (EV3)."""
    df = load_encuestas_raw(sede, periodo, carrera, tipo)
    df_det_test = df[df["indicador"] == INDICADOR_DETALLE_PARES] if not df.empty and "indicador" in df.columns else pd.DataFrame()
    if df.empty or (not df_det_test.empty and "respondio" in df_det_test.columns and not df_det_test["respondio"].any()):
        df_dir = _cargar_parquet_directo_ev3(sede, periodo, carrera, tipo)
        if not df_dir.empty:
            df = df_dir
    if df.empty:
        return None
    df_gen = df[df["indicador"] == INDICADOR_GENERAL_PARES]
    return df_gen.iloc[0] if not df_gen.empty else None


def load_evaluacion_pares_detalle(sede, periodo, carrera, tipo):
    """Detalle de Coevaluación entre Docentes Pares (EV3): 1 fila por par docente
    (evaluador -> evaluado en materia + sección), con estado_ev3, criterios_respondidos,
    puntaje_promedio y promedios por dimensión."""
    df = load_encuestas_raw(sede, periodo, carrera, tipo)
    df_det = df[df["indicador"] == INDICADOR_DETALLE_PARES] if not df.empty and "indicador" in df.columns else pd.DataFrame()
    if df_det.empty or ("respondio" in df_det.columns and not df_det["respondio"].any()):
        df_dir = _cargar_parquet_directo_ev3(sede, periodo, carrera, tipo)
        if not df_dir.empty and "indicador" in df_dir.columns:
            df_det = df_dir[df_dir["indicador"] == INDICADOR_DETALLE_PARES]
    if df_det.empty:
        return pd.DataFrame(columns=COLUMNAS_PARES_DETALLE)
    cols = [c for c in COLUMNAS_PARES_DETALLE if c in df_det.columns]
    return df_det[cols].reset_index(drop=True)


def load_evaluacion_pares_criterios(sede, periodo, carrera, tipo):
    """Resultados de Coevaluación entre Docentes Pares (EV3) desglosados por par evaluado y criterio (1..4)."""
    df = load_encuestas_raw(sede, periodo, carrera, tipo)
    df_crit = df[df["indicador"] == INDICADOR_CRITERIO_PARES] if not df.empty and "indicador" in df.columns else pd.DataFrame()
    if df_crit.empty:
        df_dir = _cargar_parquet_directo_ev3(sede, periodo, carrera, tipo)
        if not df_dir.empty and "indicador" in df_dir.columns:
            df_crit = df_dir[df_dir["indicador"] == INDICADOR_CRITERIO_PARES]
    if df_crit.empty:
        return pd.DataFrame(columns=COLUMNAS_PARES_CRITERIO)
    cols = [c for c in COLUMNAS_PARES_CRITERIO if c in df_crit.columns]
    return df_crit[cols].reset_index(drop=True)


def load_evaluacion_pares_dimensiones(sede, periodo, carrera, tipo):
    """Resultados consolidados de Coevaluación entre Docentes Pares (EV3) por las 4 dimensiones pedagógicas."""
    df = load_encuestas_raw(sede, periodo, carrera, tipo)
    df_dim = df[df["indicador"] == INDICADOR_DIMENSION_PARES] if not df.empty and "indicador" in df.columns else pd.DataFrame()
    if df_dim.empty:
        df_dir = _cargar_parquet_directo_ev3(sede, periodo, carrera, tipo)
        if not df_dir.empty and "indicador" in df_dir.columns:
            df_dim = df_dir[df_dir["indicador"] == INDICADOR_DIMENSION_PARES]
    if df_dim.empty:
        return pd.DataFrame(columns=COLUMNAS_PARES_DIMENSION)
    cols = [c for c in COLUMNAS_PARES_DIMENSION if c in df_dim.columns]
    out = df_dim[cols].reset_index(drop=True)
    if "orden" in out.columns:
        out = out.sort_values("orden").reset_index(drop=True)
    return out


# --------------------------------------------------------------------------
# RESULTADOS (puntajes 1..5) — sólo EV1 (opinión del estudiante)
# --------------------------------------------------------------------------

def resultados_disponibles(sede, periodo, carrera, tipo):
    """True si el dataset trae los indicadores de resultados (la fila
    `resultado_general` alcanza como testigo). Sirve para decidir si
    mostrar la pestaña 'Resultados generales' en el dashboard."""
    df = load_encuestas_raw(sede, periodo, carrera, tipo)
    return not df.empty and (df["indicador"] == INDICADOR_RESULTADO_GENERAL).any()


def load_resultado_general(sede, periodo, carrera, tipo):
    """Fila única con los resultados consolidados de la EV1: promedio
    general (media de las dimensiones — método A), % favorable/neutral/
    desfavorable y dist_1..5 sobre el total plano de respuestas válidas,
    dimensión mejor / con más oportunidad y conteos. None si el dataset no
    trae resultados."""
    df = load_encuestas_raw(sede, periodo, carrera, tipo)
    if df.empty:
        return None
    df_gen = df[df["indicador"] == INDICADOR_RESULTADO_GENERAL]
    return df_gen.iloc[0] if not df_gen.empty else None


def _load_resultado_detalle(sede, periodo, carrera, tipo, indicador, columnas):
    """Base común de los loaders de detalle de resultados: filtra por
    `indicador`, recorta a `columnas` (las que existan) y ordena por `orden`
    si está. Devuelve DataFrame vacío con `columnas` si no hay datos."""
    df = load_encuestas_raw(sede, periodo, carrera, tipo)
    if df.empty:
        return pd.DataFrame(columns=columnas)
    sub = df[df["indicador"] == indicador]
    cols = [c for c in columnas if c in sub.columns]
    out = sub[cols].reset_index(drop=True)
    if "orden" in out.columns:
        out = out.sort_values("orden").reset_index(drop=True)
    return out


def load_resultado_dimensiones(sede, periodo, carrera, tipo):
    """1 fila por dimensión (5): promedio (media de sus indicadores),
    % favorable/desfavorable, n_indicadores, n_respuestas y delta_vs_general."""
    return _load_resultado_detalle(
        sede, periodo, carrera, tipo,
        INDICADOR_RESULTADO_DIMENSION, COLUMNAS_RESULTADO_DIMENSION,
    )


def load_resultado_indicadores(sede, periodo, carrera, tipo):
    """1 fila por indicador (10): promedio (media de sus criterios),
    % favorable/desfavorable, descriptor, n_criterios y n_respuestas."""
    return _load_resultado_detalle(
        sede, periodo, carrera, tipo,
        INDICADOR_RESULTADO_INDICADOR, COLUMNAS_RESULTADO_INDICADOR,
    )


def load_resultado_criterios(sede, periodo, carrera, tipo):
    """1 fila por criterio/pregunta (16): promedio plano, % favorable/
    neutral/desfavorable y distribución completa dist_1..dist_5."""
    return _load_resultado_detalle(
        sede, periodo, carrera, tipo,
        INDICADOR_RESULTADO_CRITERIO, COLUMNAS_RESULTADO_CRITERIO,
    )


def load_resultado_docentes(sede, periodo, carrera, tipo):
    """1 fila por docente evaluado: promedio consolidado (método A acotado a
    ese docente), promedio por dimensión (promedio_dim_1..5), descriptor,
    n_evaluaciones_recibidas y n_respuestas_validas. Ordenado por nombre."""
    return _load_resultado_detalle(
        sede, periodo, carrera, tipo,
        INDICADOR_RESULTADO_DOCENTE, COLUMNAS_RESULTADO_DOCENTE,
    )


def load_respuestas_libres(sede, periodo, carrera, tipo):
    """Carga las respuestas libres consignadas por los estudiantes.
    Devuelve DataFrame con columnas: materia, docente, docente_id, grupo, pregunta, respuesta."""
    df_libres = _load_resultado_detalle(
        sede, periodo, carrera, tipo,
        INDICADOR_RESPUESTAS_LIBRES, COLUMNAS_RESPUESTAS_LIBRES,
    )
    if not df_libres.empty:
        return df_libres

    # Soporte alternativo resiliente si estuviera en archivo separado de respuestas libres
    try:
        info = _get_encuesta_info(sede, periodo, carrera, tipo)
        dataset_name = info.get("dataset")
        if dataset_name:
            for ext in [".parquet", ".csv"]:
                alt_path = os.path.join(DATASETS_DIR, f"respuestas_libres_{dataset_name}{ext}")
                if os.path.exists(alt_path):
                    df_alt = pd.read_parquet(alt_path) if ext == ".parquet" else pd.read_csv(alt_path)
                    cols = [c for c in COLUMNAS_RESPUESTAS_LIBRES if c in df_alt.columns]
                    return df_alt[cols].reset_index(drop=True)
    except Exception:
        pass

    return pd.DataFrame(columns=COLUMNAS_RESPUESTAS_LIBRES)


@st.cache_data(show_spinner=False, ttl=600)
def load_datos_ev1_para_ev2(sede, periodo, carrera):
    """Carga de forma resiliente los datos de EV1 (Opinión del Estudiante) correspondientes
    a la misma sede, periodo y carrera para permitir el cruce comparativo EV1 vs. EV2."""
    df_det_ev1 = pd.DataFrame(columns=COLUMNAS_DETALLE)
    df_doc_ev1 = pd.DataFrame(columns=COLUMNAS_RESULTADO_DOCENTE)
    fila_gen_ev1 = None
    df_dim_ev1 = pd.DataFrame(columns=COLUMNAS_RESULTADO_DIMENSION)

    try:
        df_det_ev1 = load_encuestas_detalle(sede, periodo, carrera, TIPO_ALUMNOS_DOCENTE)
        df_doc_ev1 = load_resultado_docentes(sede, periodo, carrera, TIPO_ALUMNOS_DOCENTE)
        fila_gen_ev1 = load_resultado_general(sede, periodo, carrera, TIPO_ALUMNOS_DOCENTE)
        df_dim_ev1 = load_resultado_dimensiones(sede, periodo, carrera, TIPO_ALUMNOS_DOCENTE)
    except Exception:
        pass

    # Respaldo directo desde assets/data/encuestas/ si el dataset en caché era el antiguo sin resultados
    if df_doc_ev1.empty or df_det_ev1.empty:
        ver_actual = get_current_version()
        sufijo = "_v2" if ver_actual == "indicadores_v2" else "_v1"
        for candidato in [
            _dataset_parquet_path(f"encuestas_alumnos_al_docente_20261{sufijo}"),
            _dataset_parquet_path("encuestas_alumnos_al_docente_20261_v1"),
        ]:
            if os.path.exists(candidato):
                try:
                    df_raw = pd.read_parquet(candidato)
                    if df_det_ev1.empty and "indicador" in df_raw.columns:
                        sub_det = df_raw[df_raw["indicador"] == INDICADOR_DETALLE]
                        cols_d = [c for c in COLUMNAS_DETALLE if c in sub_det.columns]
                        df_det_ev1 = sub_det[cols_d].reset_index(drop=True)
                    if df_doc_ev1.empty and "indicador" in df_raw.columns:
                        sub_doc = df_raw[df_raw["indicador"] == INDICADOR_RESULTADO_DOCENTE]
                        cols_r = [c for c in COLUMNAS_RESULTADO_DOCENTE if c in sub_doc.columns]
                        df_doc_ev1 = sub_doc[cols_r].reset_index(drop=True)
                    if fila_gen_ev1 is None and "indicador" in df_raw.columns:
                        sub_gen = df_raw[df_raw["indicador"] == INDICADOR_RESULTADO_GENERAL]
                        if not sub_gen.empty:
                            fila_gen_ev1 = sub_gen.iloc[0]
                    if not df_doc_ev1.empty and not df_det_ev1.empty:
                        break
                except Exception:
                    pass

    return {
        "df_detalle_ev1": df_det_ev1,
        "df_docentes_ev1": df_doc_ev1,
        "fila_general_ev1": fila_gen_ev1,
        "df_dimensiones_ev1": df_dim_ev1,
    }

