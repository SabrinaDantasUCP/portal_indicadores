"""
services/etl/asistencias_etl.py

Funciones puras de extracción/agregación del ETL de asistencias
(coord_aula/SysEduca + attendance/Biometría -> asistencia_unificada_v1/v2).
Sin código ejecutable a nivel de módulo -- seguro importar desde el admin
module o el cron runner (services/etl/asistencias_runner.py) sin disparar
consultas.

Dos fuentes, según el periodo (confirmado por el usuario):
  - SysEduca (MySQL, MYSQL_HOST_SYS): asistencias ANTES de 2025.2. La tabla
    ucp.coord_aula guarda un blob JSON (`presenca`) por aula/día con el
    estado de cada alumno -- hay que parsearlo fila por fila.
  - Biometría (Postgres, PG_HOST, esquema "attendance"): asistencias DESDE
    2025.2. Cada fila ya es un evento de presencia individual (la query
    filtra asistencia=1 -- Presente -- directamente en SQL).

Ninguna de las dos fuentes necesita VPN (confirmado: ambos hosts son
alcanzables directo, igual que MYSQL_HOST_SYS en el ETL de alumnos).

Para uso manual/notebook, ver scripts/etl_asistencias.py.

Patrón v1/v2 (igual a alumnos): los datos crudos (detalle por alumno) se
extraen UNA sola vez; v1 (todos los alumnos) y v2 (solo activos, según los
ids subidos en la pantalla de admin "Alumnos Activos" -- ver
services/etl/activos_ids.py) se calculan ambos a partir de esa misma
extracción, sin repetir las consultas a las fuentes.
"""

import json
import os

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from mysql.connector import Error
import mysql.connector
from sqlalchemy import create_engine

from services.etl.alumnos_etl import (
    CELDAS_AJUSTE_CONVALIDADOS,
    CELDAS_TRASLADO_ALUMNOS_V2,
    IDS_AJUSTE_PERIODO_CONVALIDADOS,
    MAPA_DISCIPLINAS,
)
from services.etl.ajustes_v2_fijos import (
    IDS_BAJAS_DEFINITIVAS_V2,
    REASIGNACIONES_NOMINALES_SECCIONES_V2,
)
from services.etl.secciones_periodo_v2 import (
    IDS_MOVER_2022_2_SEM8_B_A_C,
    RENOMBRAMIENTOS_SECCION_ASISTENCIAS_V2,
)
from services.etl.activos_criterios_etl import _extraer_dict_presencia
from services.etl.encuestas_etl import derivar_parametros_periodo
from utils.system_logging import get_logger

load_dotenv()

log = get_logger()


# ─────────────────────────────────────────────
# CONEXIONES
# ─────────────────────────────────────────────

def _obtener_conexion_mysql():
    return mysql.connector.connect(
        host=os.getenv("MYSQL_HOST_SYS"),
        user=os.getenv("MYSQL_USER_SYS"),
        password=os.getenv("MYSQL_PASSWORD_SYS"),
        database=os.getenv("MYSQL_DB_SYS"),
        port=os.getenv("MYSQL_PORT_SYS", "3306"),
        connection_timeout=300,
    )


def _obtener_engine_pg():
    return create_engine(
        f"postgresql+psycopg2://{os.getenv('PG_USER')}:{os.getenv('PG_PASSWORD')}"
        f"@{os.getenv('PG_HOST')}:{os.getenv('PG_PORT')}/{os.getenv('PG_DB')}"
    )


# ─────────────────────────────────────────────
# FETCH -- SYSEDUCA (por año)
# ─────────────────────────────────────────────

QUERY_ASISTENCIAS_SYSEDUCA_ANO = """
SELECT
    oferta_disciplina_id,
    id AS aula_id,
    data,
    presenca
FROM ucp.coord_aula
WHERE YEAR(data) = %s
  AND config_filial_id IN (1, 3)
  AND status = 1
"""

QUERY_MATRICULADOS = """
SELECT  m.oferta_disciplina_id,
        p.ano_id,
        a.nome AS ano,
        p.periodo_anual_id,
        p3.descricao AS periodo_anual,
        o.disciplinas_id,
        d.nome AS disciplina,
        o.semestre_id AS id_semestre_disciplina,
        s2.descricao AS semestre_disciplina,
        o.turma_id,
        t.nome AS turma,
        o.funcionario_id,
        CONCAT(f.nome, ' ', f.sobrenome) AS docente,
        o.sala_id,
        s.nome AS sala,
        s.p_local_id,
        p2.nome AS local,
        m2.usuarios_id,
        m2.status AS status_matricula_curso,
        s_al.descricao AS semestre_alumno,
        u.nome_sobrenome AS alumno,
        n_catraca.numero_catraca
FROM ucp.matricula_disciplina m
JOIN ucp.periodo_letivo p      ON m.periodo_letivo_id = p.id
JOIN ucp.matricula_curso m2    ON p.matricula_curso_id = m2.id
JOIN ucp.usuarios u            ON m2.usuarios_id = u.id
JOIN ucp.oferta_disciplina o   ON m.oferta_disciplina_id = o.id
JOIN ucp.funcionario f         ON o.funcionario_id = f.id
JOIN ucp.disciplinas d         ON o.disciplinas_id = d.id
JOIN ucp.turma t               ON o.turma_id = t.id
JOIN ucp.ano a                 ON p.ano_id = a.id
JOIN ucp.periodo_anual p3      ON p.periodo_anual_id = p3.id
JOIN ucp.semestre s2           ON o.semestre_id = s2.id
LEFT JOIN ucp.semestre s_al    ON p.semestre_id = s_al.id
LEFT JOIN ucp.sala s           ON o.sala_id = s.id
LEFT JOIN ucp.p_local p2       ON s.p_local_id = p2.id
LEFT JOIN (
    SELECT usuarios_id, MAX(numero_catraca) AS numero_catraca
    FROM ucp.numero_catraca
    WHERE usuarios_id IS NOT NULL
    GROUP BY usuarios_id
) n_catraca ON n_catraca.usuarios_id = m2.usuarios_id
WHERE m.status = 1
  AND p.status = 1
  AND p.config_filial_id IN (1, 3)
  AND o.status = 1
"""


def fetch_asistencias_syseduca_ano(ano):
    """PASO 1a (SysEduca, MySQL): trae las filas crudas de coord_aula (con el
    JSON de presencia sin parsear) para un único año."""
    conn = _obtener_conexion_mysql()
    try:
        return pd.read_sql(QUERY_ASISTENCIAS_SYSEDUCA_ANO, conn, params=(ano,))
    finally:
        conn.close()


def fetch_matriculados():
    """Metadata de oferta + matrícula (MySQL) -- compartida entre SysEduca y
    Biometría, sin filtro de periodo (igual que hacía el script original en
    ambos bloques)."""
    conn = _obtener_conexion_mysql()
    try:
        return pd.read_sql(QUERY_MATRICULADOS, conn)
    finally:
        conn.close()


def procesar_anos_syseduca(anos, on_progress=None, cancel_check=None, indice_inicial=0, total=None):
    """Ejecuta fetch_asistencias_syseduca_ano() para cada año en `anos`.
    on_progress(indice, total, etiqueta) e indice_inicial/total permiten que
    el runner combine el conteo de progreso con la fase de Biometría (un solo
    contador continuo para las dos fases). Devuelve (df_crudo, anos_con_error,
    cancelado); df_crudo puede ser un DataFrame vacío si ningún año trajo
    filas (no es un error -- simplemente no hubo clases ese año)."""
    total = total if total is not None else len(anos)
    lista = []
    errores = []
    cancelado = False

    for offset, ano in enumerate(anos, start=1):
        if cancel_check is not None and cancel_check():
            cancelado = True
            break
        if on_progress is not None:
            on_progress(indice_inicial + offset, total, f"SysEduca {ano}")
        try:
            df = fetch_asistencias_syseduca_ano(ano)
        except Exception as exc:
            log.warning("Fallo la consulta SysEduca para año %s: %s", ano, exc)
            errores.append(ano)
            continue
        if not df.empty:
            lista.append(df)

    df_crudo = pd.concat(lista, ignore_index=True) if lista else pd.DataFrame(
        columns=["oferta_disciplina_id", "aula_id", "data", "presenca"]
    )
    return df_crudo, errores, cancelado


def parsear_detalle_syseduca(df_crudo):
    """Aplana el JSON de `presenca` (1 fila por aula/día) en una tabla larga:
    1 fila por (clase_id, oferta_disciplina_id, fecha, usuarios_id, presente).
    Se hace UNA sola vez -- el resultado se reutiliza tanto para v1 (todos)
    como para v2 (solo activos), sin volver a parsear el JSON."""
    registros = []
    for _, row in df_crudo.iterrows():
        # Normalmente es [{...}], pero en periodos viejos puede venir como
        # dict directo o lista anidada [[{...}]] -- mismo parsing defensivo
        # que el ETL de activos.
        data_json = _extraer_dict_presencia(row["presenca"])
        if data_json is None:
            continue
        oferta_id = int(row["oferta_disciplina_id"])
        clase_id = row["aula_id"]
        fecha = row["data"]
        for u_id, status in data_json.items():
            if u_id in ("aula_id", "oferta_disciplina_id"):
                continue
            try:
                usuarios_id = int(u_id)
            except (TypeError, ValueError):
                continue
            registros.append({
                "clase_id": clase_id,
                "oferta_disciplina_id": oferta_id,
                "fecha": fecha,
                "usuarios_id": usuarios_id,
                "presente": status == "P",
            })
    return pd.DataFrame(registros, columns=["clase_id", "oferta_disciplina_id", "fecha", "usuarios_id", "presente"])


COLUMNAS_SYSEDUCA_FINALES = [
    "fecha", "clase_id", "oferta_disciplina_id", "ano_id", "anho",
    "periodo_anual_id", "periodo_anual", "id_semestre_asignatura",
    "semestre_asignatura", "disciplinas_id", "asignatura", "turma_id",
    "seccion", "funcionario_id", "docente", "sala_id", "aula",
    "p_local_id", "sede", "matriculados", "presentes",
    "porc_presencia", "ausentes", "tipo_clase", "posee_practica",
]


def _info_oferta(df_matriculados):
    return df_matriculados.drop_duplicates("oferta_disciplina_id").rename(columns={
        "ano": "anho",
        "id_semestre_disciplina": "id_semestre_asignatura",
        "semestre_disciplina": "semestre_asignatura",
        "disciplina": "asignatura",
        "turma": "seccion",
        "sala": "aula",
        "local": "sede",
    })


def _periodo_siguiente(periodo):
    ano, sem = periodo.split(".")
    return f"{ano}.2" if sem == "1" else f"{int(ano) + 1}.1"


def _matriculados_pool(df_matriculados, ids_activos, pares_activos=None):
    """Matrículas (oferta x alumno) que cuentan para el cálculo.

    - ids_activos=None -> todas (v1).
    - pares_activos={(usuarios_id, "AAAA.S"): semestre} (ver
      services/etl/activos_ids.cargar_pares_activos) -> solo las matrículas
      del período en que ESE alumno está en la población de activos. Los
      convalidados con período corregido (IDS_AJUSTE_PERIODO_CONVALIDADOS)
      figuran en la población un período después del real, así que para
      ellos también se acepta el período siguiente.
    - solo ids_activos -> filtra por alumno, sin mirar el período
      (comportamiento anterior, cuando no hay pares)."""
    if ids_activos is None:
        return df_matriculados
    if not pares_activos:
        return df_matriculados[df_matriculados["usuarios_id"].isin(ids_activos)]

    df = df_matriculados.copy()
    df["_uid"] = pd.to_numeric(df["usuarios_id"], errors="coerce").astype("Int64")
    df["_periodo"] = (
        pd.to_numeric(df["ano"], errors="coerce").astype("Int64").astype(str)
        + "." + pd.to_numeric(df["periodo_anual"], errors="coerce").astype("Int64").astype(str)
    )
    claves = pd.DataFrame(list(pares_activos.keys()), columns=["_uid", "_periodo"]).astype({"_uid": "Int64"})
    claves["_en_poblacion"] = True

    mask = df.merge(claves, on=["_uid", "_periodo"], how="left")["_en_poblacion"].eq(True).to_numpy()

    convalidado = df["_uid"].isin(IDS_AJUSTE_PERIODO_CONVALIDADOS).to_numpy(dtype=bool)
    if convalidado.any():
        sub = df.loc[convalidado, ["_uid", "_periodo"]].copy()
        sub["_periodo"] = sub["_periodo"].map(lambda p: _periodo_siguiente(p) if "<NA>" not in p else p)
        mask[convalidado] |= sub.merge(claves, on=["_uid", "_periodo"], how="left")["_en_poblacion"].eq(True).to_numpy()

    return df_matriculados[mask]


def _aplicar_ajustes_pool_v2(pool_base, pares_activos=None):
    """Aplica sobre el pool V2 los criterios oficiales de población V2:
    1. Exclusión de cursos eliminados (`status_matricula_curso == 5`).
    2. Desplazamiento estricto de convalidados solo en las 6 celdas de
       `CELDAS_AJUSTE_CONVALIDADOS` (alineado con `alumnos_etl.py`).
    3. Bajas definitivas históricas RUES (`IDS_BAJAS_DEFINITIVAS_V2`).
    4. Reasignaciones nominales de sección/oferta (`REASIGNACIONES_NOMINALES_SECCIONES_V2`).

    Retorna una copia ajustada del pool con los `oferta_disciplina_id` y `turma`
    actualizados para recalcular `matriculados` por oferta en V2.
    """
    if pool_base.empty:
        return pool_base

    pool_ajustado = pool_base.copy()
    # Conservar la oferta original previa a reasignaciones nominales para cruzar presencias individuales
    pool_ajustado["_oferta_origen"] = pool_ajustado["oferta_disciplina_id"]

    # 1. Excluir matrículas de curso con estado Eliminado (status = 5)
    if "status_matricula_curso" in pool_ajustado.columns:
        st_mc = pd.to_numeric(pool_ajustado["status_matricula_curso"], errors="coerce")
        n_prev = len(pool_ajustado)
        pool_ajustado = pool_ajustado[st_mc.ne(5)].copy()
        n_elim_st = n_prev - len(pool_ajustado)
        if n_elim_st:
            log.info("Asistencias V2: %d matrícula(s) excluidas por status_matricula_curso=5.", n_elim_st)

    # 2. Alinear convalidados estrictamente con CELDAS_AJUSTE_CONVALIDADOS
    if pares_activos and "semestre_alumno" in pool_ajustado.columns and not pool_ajustado.empty:
        uids = pd.to_numeric(pool_ajustado["usuarios_id"], errors="coerce").astype("Int64")
        es_conv = uids.isin(IDS_AJUSTE_PERIODO_CONVALIDADOS)
        if es_conv.any():
            periodo_eff = (
                pd.to_numeric(pool_ajustado["ano"], errors="coerce").astype("Int64").astype(str)
                + "."
                + pd.to_numeric(pool_ajustado["periodo_anual"], errors="coerce").astype("Int64").astype(str)
            )
            sem_al = pd.to_numeric(pool_ajustado["semestre_alumno"], errors="coerce")
            ano_eff = pd.to_numeric(pool_ajustado["ano"], errors="coerce")
            per_eff_num = pd.to_numeric(pool_ajustado["periodo_anual"], errors="coerce")
            for p_orig, sem_celda, p_dest in CELDAS_AJUSTE_CONVALIDADOS:
                m_celda = es_conv & (periodo_eff == p_orig) & (sem_al == sem_celda)
                if m_celda.any():
                    ano_dest, per_dest = p_dest.split(".")
                    periodo_eff = periodo_eff.mask(m_celda, p_dest)
                    ano_eff = ano_eff.mask(m_celda, int(ano_dest))
                    per_eff_num = per_eff_num.mask(m_celda, int(per_dest))

            # Reflejar el periodo oficial desplazado en pool_ajustado (alineado con alumnos_etl.py)
            pool_ajustado["ano"] = ano_eff
            pool_ajustado["periodo_anual"] = per_eff_num

            claves_validas = set(pares_activos.keys())
            mantener = [
                (not c) or (pd.notna(u) and (int(u), p) in claves_validas)
                for c, u, p in zip(es_conv.to_numpy(), uids, periodo_eff)
            ]
            n_prev = len(pool_ajustado)
            pool_ajustado = pool_ajustado[mantener].copy()
            n_elim_conv = n_prev - len(pool_ajustado)
            if n_elim_conv:
                log.info("Asistencias V2: %d matrícula(s) ajustadas por CELDAS_AJUSTE_CONVALIDADOS.", n_elim_conv)

            # Alinear semestre_alumno con pares_activos (consistente con generar_alumnos_v2)
            if not pool_ajustado.empty:
                uids_kept = pd.to_numeric(pool_ajustado["usuarios_id"], errors="coerce").astype("Int64")
                per_kept = (
                    pd.to_numeric(pool_ajustado["ano"], errors="coerce").astype("Int64").astype(str)
                    + "."
                    + pd.to_numeric(pool_ajustado["periodo_anual"], errors="coerce").astype("Int64").astype(str)
                )
                pool_ajustado["semestre_alumno"] = [
                    pares_activos.get((int(u), p), s) if pd.notna(u) else s
                    for u, p, s in zip(uids_kept, per_kept, pool_ajustado["semestre_alumno"])
                ]

            # 2b. Segundo traslado oficial de convalidados (PR #6) después del corte de población
            if CELDAS_TRASLADO_ALUMNOS_V2 and not pool_ajustado.empty:
                uids_post = pd.to_numeric(pool_ajustado["usuarios_id"], errors="coerce").astype("Int64")
                es_conv_post = uids_post.isin(IDS_AJUSTE_PERIODO_CONVALIDADOS)
                if es_conv_post.any():
                    periodo_post = (
                        pd.to_numeric(pool_ajustado["ano"], errors="coerce").astype("Int64").astype(str)
                        + "."
                        + pd.to_numeric(pool_ajustado["periodo_anual"], errors="coerce").astype("Int64").astype(str)
                    )
                    sem_post = pd.to_numeric(pool_ajustado["semestre_alumno"], errors="coerce")
                    ano_post = pd.to_numeric(pool_ajustado["ano"], errors="coerce")
                    per_post = pd.to_numeric(pool_ajustado["periodo_anual"], errors="coerce")
                    traslados_info = []
                    for p_orig_2, sem_2, p_dest_2 in CELDAS_TRASLADO_ALUMNOS_V2:
                        m_celda_2 = es_conv_post & (periodo_post == p_orig_2) & (sem_post == sem_2)
                        if m_celda_2.any():
                            ano_dest_2, per_dest_2 = p_dest_2.split(".")
                            ano_post = ano_post.mask(m_celda_2, int(ano_dest_2))
                            per_post = per_post.mask(m_celda_2, int(per_dest_2))
                            traslados_info.append(
                                (set(uids_post[m_celda_2].dropna().astype(int).unique()), sem_2, p_dest_2)
                            )
                    pool_ajustado["ano"] = ano_post
                    pool_ajustado["periodo_anual"] = per_post
                    if traslados_info:
                        periodos_dest_post = (
                            pd.to_numeric(pool_ajustado["ano"], errors="coerce").astype("Int64").astype(str)
                            + "."
                            + pd.to_numeric(pool_ajustado["periodo_anual"], errors="coerce").astype("Int64").astype(str)
                        )
                        for alumnos_tr, sem_tr, p_dest_tr in traslados_info:
                            m_unif = uids_post.isin(alumnos_tr) & periodos_dest_post.eq(p_dest_tr)
                            pool_ajustado.loc[m_unif, "semestre_alumno"] = sem_tr
                        log.info(
                            "Asistencias V2: segundo traslado oficial aplicado en %d celda(s) de convalidados.",
                            len(traslados_info),
                        )

    # 3. Excluir bajas definitivas históricas RUES
    if IDS_BAJAS_DEFINITIVAS_V2 and not pool_ajustado.empty:
        uids = pd.to_numeric(pool_ajustado["usuarios_id"], errors="coerce")
        n_prev = len(pool_ajustado)
        pool_ajustado = pool_ajustado[~uids.isin(IDS_BAJAS_DEFINITIVAS_V2)].copy()
        n_elim = n_prev - len(pool_ajustado)
        if n_elim:
            log.info("Asistencias V2: %d matrícula(s) excluidas por bajas definitivas RUES.", n_elim)

    # 4. Aplicar reasignaciones nominales de sección/oferta
    if REASIGNACIONES_NOMINALES_SECCIONES_V2 and not pool_ajustado.empty:
        anho_arr = pd.to_numeric(pool_ajustado["ano"], errors="coerce").fillna(0).astype(int)
        per_arr = pd.to_numeric(pool_ajustado["periodo_anual"], errors="coerce").fillna(0).astype(int)
        uid_arr = pd.to_numeric(pool_ajustado["usuarios_id"], errors="coerce").fillna(0).astype(int)
        disc_mapeada = (
            pool_ajustado["disciplinas_id"]
            .map(MAPA_DISCIPLINAS)
            .fillna(pool_ajustado["disciplina"])
        )
        disc_arr = [d if pd.notna(d) else None for d in disc_mapeada]

        ofertas_vals = pool_ajustado["oferta_disciplina_id"].to_numpy(copy=True)
        turmas_vals = pool_ajustado["turma"].to_numpy(copy=True)
        n_reasig = 0

        for idx, clave in enumerate(zip(anho_arr, per_arr, uid_arr, disc_arr)):
            if clave in REASIGNACIONES_NOMINALES_SECCIONES_V2:
                _t_ant, t_nueva, of_nueva, _doc_nuevo = REASIGNACIONES_NOMINALES_SECCIONES_V2[clave]
                if of_nueva is not None:
                    ofertas_vals[idx] = of_nueva
                if t_nueva is not None:
                    turmas_vals[idx] = t_nueva
                n_reasig += 1

        pool_ajustado["oferta_disciplina_id"] = ofertas_vals
        pool_ajustado["turma"] = turmas_vals
        if n_reasig:
            log.info("Asistencias V2: %d matrícula(s) reasignadas de oferta/sección.", n_reasig)

    # 5. Reasignar los 3 alumnos de 2022/2 Semestre 8 de Sección B -> Sección C
    if IDS_MOVER_2022_2_SEM8_B_A_C and not pool_ajustado.empty:
        anho_arr = pd.to_numeric(pool_ajustado["ano"], errors="coerce").fillna(0).astype(int)
        per_arr = pd.to_numeric(pool_ajustado["periodo_anual"], errors="coerce").fillna(0).astype(int)
        sem_d_arr = pd.to_numeric(pool_ajustado["semestre_disciplina"], errors="coerce").fillna(0).astype(int)
        turma_c = pool_ajustado["turma"].fillna("").astype(str).str.strip()
        uid_arr = pd.to_numeric(pool_ajustado["usuarios_id"], errors="coerce").fillna(0).astype(int)

        # Mapa disciplina -> oferta_disciplina_id destino en 2022/2 Sem 8 Sección C
        mask_dest_c = (anho_arr == 2022) & (per_arr == 2) & (sem_d_arr == 8) & (turma_c == "C")
        mapa_disc_a_of_c = (
            pool_ajustado.loc[mask_dest_c, ["disciplinas_id", "oferta_disciplina_id"]]
            .drop_duplicates("disciplinas_id")
            .set_index("disciplinas_id")["oferta_disciplina_id"]
            .to_dict()
        )
        mask_src_b = (
            (anho_arr == 2022)
            & (per_arr == 2)
            & (sem_d_arr == 8)
            & (turma_c == "B")
            & (uid_arr.isin(IDS_MOVER_2022_2_SEM8_B_A_C))
        )
        if mask_src_b.any() and mapa_disc_a_of_c:
            n_mov_bc = 0
            for idx_row in pool_ajustado.index[mask_src_b]:
                disc_id = pool_ajustado.at[idx_row, "disciplinas_id"]
                if disc_id in mapa_disc_a_of_c:
                    pool_ajustado.at[idx_row, "oferta_disciplina_id"] = mapa_disc_a_of_c[disc_id]
                    pool_ajustado.at[idx_row, "turma"] = "C"
                    n_mov_bc += 1
            if n_mov_bc:
                log.info("Asistencias V2: %d matrícula(s) movidas de 2022/2 Sem 8 B -> C.", n_mov_bc)

    return pool_ajustado


def _cargar_techos_seccion_oficial_v2(ruta_alumnos_v2=None):
    """Carga el total oficial de alumnos por `(anho, periodo, semestre, seccion_periodo)`
    desde `alumnos_v2.parquet` para aplicar el techo máximo de Variante B1 en asistencias V2.
    Si el archivo no existe, retorna un diccionario vacío.
    """
    ruta = ruta_alumnos_v2 or os.path.join("assets", "data", "v2", "alumnos_v2.parquet")
    if not os.path.exists(ruta):
        return {}
    try:
        df_al = pd.read_parquet(
            ruta,
            columns=[
                "ano_periodo_letivo",
                "periodo_anual_periodo_letivo",
                "semestre_alumno",
                "seccion_periodo",
                "usuarios_id",
            ],
        )
    except Exception as exc:
        log.warning("No se pudo leer alumnos_v2 para techos oficiales de sección (%s): %s", ruta, exc)
        return {}

    if df_al.empty:
        return {}

    df_tmp = df_al.copy()
    df_tmp["_anho"] = pd.to_numeric(df_tmp["ano_periodo_letivo"], errors="coerce")
    df_tmp["_per"] = pd.to_numeric(df_tmp["periodo_anual_periodo_letivo"], errors="coerce")
    df_tmp["_sem"] = pd.to_numeric(
        df_tmp["semestre_alumno"].astype(str).str.extract(r"(\d+)")[0],
        errors="coerce",
    )
    df_tmp["_sec"] = df_tmp["seccion_periodo"].fillna("").astype(str).str.strip()
    df_tmp = df_tmp.dropna(subset=["_anho", "_per", "_sem", "usuarios_id"])
    df_tmp = df_tmp[df_tmp["_sec"] != ""]
    if df_tmp.empty:
        return {}

    conteos = df_tmp.groupby(["_anho", "_per", "_sem", "_sec"])["usuarios_id"].nunique()
    return {
        (int(an), int(pe), int(sm), str(sc)): int(cnt)
        for (an, pe, sm, sc), cnt in conteos.items()
    }


def _aplicar_metricas_v2_preservando_porcentaje(df_final, pool_base, pares_activos=None, techos_seccion_oficial=None):
    """Alinea `matriculados` de V2 con bajas, reasignaciones de sección, renombramientos
    y techo máximo oficial de su `(anho, periodo, semestre, seccion_periodo)` (Variante B1),
    preservando el porcentaje de asistencia (`porc_presencia`) previo al ajuste
    y garantizando que el porcentaje nunca exceda el 100%.
    """
    if df_final.empty:
        return df_final

    if techos_seccion_oficial is None:
        techos_seccion_oficial = _cargar_techos_seccion_oficial_v2()

    # Porcentaje base previo a los ajustes V2 (limitado a [0, 1])
    porc_base = (
        df_final["presentes"] / df_final["matriculados"].replace(0, np.nan)
    ).clip(lower=0.0, upper=1.0).fillna(0.0)

    pool_ajustado = _aplicar_ajustes_pool_v2(pool_base, pares_activos=pares_activos)

    # Calcular matriculados por (oferta_disciplina_id, ano, periodo_anual) para no mezclar
    # alumnos de distintos periodos que apuntan a la misma oferta_disciplina_id.
    pool_tmp = pool_ajustado.copy()
    pool_tmp["_ano_p"] = pd.to_numeric(pool_tmp["ano"], errors="coerce").fillna(0).astype(int)
    pool_tmp["_per_p"] = pd.to_numeric(pool_tmp["periodo_anual"], errors="coerce").fillna(0).astype(int)
    mat_por_of_per = (
        pool_tmp.groupby(["oferta_disciplina_id", "_ano_p", "_per_p"], as_index=False)["usuarios_id"]
        .nunique()
        .rename(columns={"usuarios_id": "_mat_exacto"})
    )
    mapa_of_per = {
        (int(of_id), int(an), int(pe)): int(cnt)
        for of_id, an, pe, cnt in mat_por_of_per.itertuples(index=False, name=None)
    }
    # Periodo oficial dominante por oferta (cubre ofertas completas de convalidados desplazados)
    dom_of = (
        mat_por_of_per.sort_values("_mat_exacto", ascending=False)
        .drop_duplicates("oferta_disciplina_id")
    )
    mapa_dom_of = {
        int(of_id): (int(an), int(pe), int(cnt))
        for of_id, an, pe, cnt in dom_of.itertuples(index=False, name=None)
    }

    df_out = df_final.copy()
    anho_orig = pd.to_numeric(df_out["anho"], errors="coerce").fillna(0).astype(int).to_numpy()
    per_orig = pd.to_numeric(df_out["periodo_anual"], errors="coerce").fillna(0).astype(int).to_numpy()
    of_arr = pd.to_numeric(df_out["oferta_disciplina_id"], errors="coerce").fillna(0).astype(int).to_numpy()

    nuevos_anho = anho_orig.copy()
    nuevos_per = per_orig.copy()
    nuevos_mat = np.zeros(len(df_out), dtype=int)
    n_ofertas_desplazadas = 0

    for idx_i, (of_id, an, pe) in enumerate(zip(of_arr, anho_orig, per_orig)):
        cnt_mismo = mapa_of_per.get((int(of_id), int(an), int(pe)), 0)
        if cnt_mismo > 0:
            nuevos_mat[idx_i] = cnt_mismo
        elif int(of_id) in mapa_dom_of:
            an_dom, pe_dom, cnt_dom = mapa_dom_of[int(of_id)]
            nuevos_anho[idx_i] = an_dom
            nuevos_per[idx_i] = pe_dom
            nuevos_mat[idx_i] = cnt_dom
            n_ofertas_desplazadas += 1

    if n_ofertas_desplazadas:
        log.info(
            "Asistencias V2: %d fila(s) alineadas al periodo oficial de convalidados (sin perder clases ni porcentajes).",
            n_ofertas_desplazadas,
        )

    df_out["anho"] = nuevos_anho
    df_out["periodo_anual"] = nuevos_per

    # Aplicar renombramientos fijos de sección V2 en una sola pasada simultánea ANTES del techo oficial
    if RENOMBRAMIENTOS_SECCION_ASISTENCIAS_V2 and "seccion" in df_out.columns:
        s_arr = (
            pd.to_numeric(
                df_out["semestre_asignatura"].astype(str).str.extract(r"(\d+)")[0],
                errors="coerce",
            )
            .fillna(0)
            .astype(int)
        )
        sec_arr = df_out["seccion"].fillna("").astype(str).str.strip()
        df_out["seccion"] = [
            RENOMBRAMIENTOS_SECCION_ASISTENCIAS_V2.get((int(a), int(p), int(s), sec), sec)
            for a, p, s, sec in zip(nuevos_anho, nuevos_per, s_arr, sec_arr)
        ]

    # Variante B1: limitar `matriculados` al techo oficial de su sección (solo recorta excesos)
    n_recortes_techo = 0
    if techos_seccion_oficial and "seccion" in df_out.columns and "semestre_asignatura" in df_out.columns:
        sem_num_arr = (
            pd.to_numeric(
                df_out["semestre_asignatura"].astype(str).str.extract(r"(\d+)")[0],
                errors="coerce",
            )
            .fillna(0)
            .astype(int)
            .to_numpy()
        )
        sec_limpia_arr = df_out["seccion"].fillna("").astype(str).str.strip().to_numpy()
        for idx_i, (an, pe, sm, sc) in enumerate(zip(nuevos_anho, nuevos_per, sem_num_arr, sec_limpia_arr)):
            techo = techos_seccion_oficial.get((int(an), int(pe), int(sm), str(sc)))
            if techo and techo > 0 and nuevos_mat[idx_i] > techo:
                nuevos_mat[idx_i] = techo
                n_recortes_techo += 1
        if n_recortes_techo:
            log.info(
                "Asistencias V2 (Variante B1): %d fila(s) limitadas al techo oficial de su sección preservando %% presentes.",
                n_recortes_techo,
            )

    df_out["_matriculados_ajustado"] = nuevos_mat

    cambia = df_out["_matriculados_ajustado"] != df_out["matriculados"]
    df_out["matriculados"] = df_out["_matriculados_ajustado"]

    # En las filas donde cambió matriculados, reescalar presentes preservando porc_base
    presentes_reescalados = np.round(df_out["matriculados"] * porc_base).astype(int)
    presentes_cap = np.minimum(df_out["presentes"].fillna(0).astype(int), df_out["matriculados"])
    df_out["presentes"] = np.where(cambia, np.minimum(presentes_reescalados, df_out["matriculados"]), presentes_cap)
    df_out["ausentes"] = (df_out["matriculados"] - df_out["presentes"]).clip(lower=0)
    df_out["porc_presencia"] = np.where(
        df_out["matriculados"] > 0,
        (porc_base * 100.0).round(2),
        0.0,
    )

    return df_out.drop(columns=["_matriculados_ajustado"])


def agregar_syseduca(df_detalle, df_matriculados, ids_activos=None, df_disciplinas_practica=None,
                     pares_activos=None):
    """ids_activos=None -> todos los alumnos (v1). ids_activos=<set> -> solo
    esos alumnos (v2); con pares_activos, además solo en los períodos en que
    cada uno está en la población (ver _matriculados_pool). Devuelve el DataFrame en el shape final de SysEduca
    (COLUMNAS_SYSEDUCA_FINALES), listo para unificar_asistencias().

    df_disciplinas_practica (ver calcular_disciplinas_practica) agrega la
    columna "posee_practica" (SI/NO por disciplina, según los grupos de
    planificación que tuvo en Biometría) -- se aplica también a las clases
    de SysEduca de esa misma disciplina, aunque el dato salga de Biometría."""
    if df_detalle.empty:
        return pd.DataFrame(columns=COLUMNAS_SYSEDUCA_FINALES)

    df_info_oferta = _info_oferta(df_matriculados)
    pool = _matriculados_pool(df_matriculados, ids_activos, pares_activos)

    total_matriculados = (
        pool.groupby("oferta_disciplina_id")["usuarios_id"].nunique().reset_index(name="matriculados")
    )

    detalle_validos = df_detalle.merge(
        pool[["oferta_disciplina_id", "usuarios_id"]].drop_duplicates(),
        on=["oferta_disciplina_id", "usuarios_id"],
        how="inner",
    )
    df_contagem_presenca = (
        detalle_validos[detalle_validos["presente"]]
        .groupby(["clase_id", "oferta_disciplina_id", "fecha"])
        .size()
        .reset_index(name="presentes")
    )

    df_final = df_contagem_presenca.merge(df_info_oferta, on="oferta_disciplina_id", how="left")
    df_final = df_final.merge(total_matriculados, on="oferta_disciplina_id", how="left")

    if ids_activos is not None:
        df_final = _aplicar_metricas_v2_preservando_porcentaje(df_final, pool, pares_activos=pares_activos)
    else:
        df_final["ausentes"] = (df_final["matriculados"] - df_final["presentes"]).clip(lower=0)
        df_final["porc_presencia"] = (
            df_final["presentes"] / df_final["matriculados"].replace(0, np.nan) * 100
        ).clip(lower=0, upper=100).round(2)
    df_final["tipo_clase"] = "Teórica"

    df_final["docente"] = df_final["docente"].str.strip().str.replace(r"\s+", " ", regex=True).str.title()
    df_final["asignatura"] = df_final["disciplinas_id"].map(MAPA_DISCIPLINAS)
    df_final["fecha"] = pd.to_datetime(df_final["fecha"]).dt.strftime("%d/%m/%Y")
    df_final = df_final.dropna(subset=["ano_id"])

    if df_disciplinas_practica is not None and not df_disciplinas_practica.empty:
        df_final = df_final.merge(df_disciplinas_practica, on="disciplinas_id", how="left")
    else:
        df_final["posee_practica"] = np.nan

    return df_final[COLUMNAS_SYSEDUCA_FINALES].copy()


# ─────────────────────────────────────────────
# FETCH -- BIOMETRÍA (por periodo, ej. "2025.2")
# ─────────────────────────────────────────────

QUERY_ASISTENCIAS_BIOMETRIA_PERIODO = """
SELECT
    paa.fecha,
    paa.attendee_id,
    a2.system_id,
    a2."name" AS alumno,
    pa.oferta,
    paa.planificacion_horario_id,
    paa.asistencia AS status_id,
    CASE
        WHEN paa.asistencia = 1  THEN 'Presente'
        WHEN paa.asistencia = 2  THEN 'Ausente'
        WHEN paa.asistencia = 3  THEN 'Ausente Justificado'
        WHEN paa.asistencia = 99 THEN 'Clase Cancelada'
        ELSE 'Desconocido'
    END AS status,
    ph.planificacion_id,
    ph.grupo_id,
    CASE
        WHEN ph.grupo_id = 4 THEN 'Teórica'
        ELSE 'Práctica'
    END AS tipo_clase,
    ph.teacher_id,
    a."name"  AS teacher,
    p.anho,
    p.semestre_id,
    p.course_id,
    c."name"  AS course,
    p.seccion_id,
    s."name"  AS seccion,
    p.subsede_id,
    s2."name" AS subsede
FROM attendance.planilla_asistencia_alumnos paa
JOIN attendance.planificacionhorario ph  ON paa.planificacion_horario_id = ph.id
JOIN attendance.planificacion p          ON ph.planificacion_id = p.id
JOIN attendance.planificacion_attendee pa
     ON p.id = pa.planificacion_id AND paa.attendee_id = pa.attendee_id
JOIN attendance.attendee a               ON ph.teacher_id = a.id
JOIN attendance.course c                 ON p.course_id = c.id
JOIN attendance.seccion s                ON p.seccion_id = s.id
JOIN attendance.subsede s2               ON p.subsede_id = s2.id
JOIN attendance.attendee a2              ON paa.attendee_id = a2.id
WHERE p.anho = %(anho)s
  AND p.semestre_id = %(semestre_id)s
  AND paa.asistencia = 1
"""


QUERY_GRUPOS_BIOMETRIA = """
SELECT DISTINCT pa.oferta AS oferta_disciplina_id, ph.grupo_id
FROM attendance.planificacionhorario ph
JOIN attendance.planificacion p ON ph.planificacion_id = p.id
JOIN attendance.planificacion_attendee pa ON p.id = pa.planificacion_id
WHERE pa.oferta IS NOT NULL
"""


def fetch_grupos_biometria():
    """Grupos de planificación (Postgres, TODO el histórico de Biometría, sin
    filtrar por periodo) por oferta_disciplina_id -- usado por
    calcular_disciplinas_practica() para clasificar cada disciplina."""
    engine = _obtener_engine_pg()
    with engine.connect() as conn:
        return pd.read_sql(QUERY_GRUPOS_BIOMETRIA, conn)


def calcular_disciplinas_practica(df_matriculados, df_grupos=None):
    """Clasifica cada disciplina (agrupando TODAS sus ofertas/turmas/periodos)
    en "posee_practica" SI/NO, según los grupos de planificación que tuvo
    alguna vez en Biometría: si el ÚNICO grupo_id visto es 4 (Teórica) ->
    'NO'; si aparece cualquier otro grupo_id (con o sin el 4 también) ->
    'SI'. Disciplinas sin ningún dato en Biometría (nunca planificadas ahí,
    ej. periodos anteriores a 2025.2) quedan fuera del resultado -- el
    merge en agregar_syseduca/agregar_biometria las deja en NaN, no se
    asume 'NO' por falta de datos.

    df_grupos, si se pasa, evita una consulta repetida a Postgres (ver
    services/etl/asistencias_runner.py, que la calcula una sola vez y la
    reusa para v1 y v2)."""
    if df_grupos is None:
        df_grupos = fetch_grupos_biometria()
    if df_grupos.empty:
        return pd.DataFrame(columns=["disciplinas_id", "posee_practica"])

    df = df_grupos.merge(
        df_matriculados[["oferta_disciplina_id", "disciplinas_id"]].drop_duplicates(),
        on="oferta_disciplina_id", how="inner",
    )
    if df.empty:
        return pd.DataFrame(columns=["disciplinas_id", "posee_practica"])

    tiene_no_teorica = (
        df.groupby("disciplinas_id")["grupo_id"]
        .apply(lambda grupos: bool((grupos != 4).any()))
        .reset_index(name="tiene_no_teorica")
    )
    tiene_no_teorica["posee_practica"] = np.where(tiene_no_teorica["tiene_no_teorica"], "SI", "NO")
    return tiene_no_teorica[["disciplinas_id", "posee_practica"]]


def fetch_asistencias_biometria_periodo(anho, semestre_id):
    """PASO 1b (Biometría, Postgres): trae los eventos de presencia (ya
    filtrados a asistencia=1) para un único periodo. anho/semestre_id se
    derivan de un "periodo" tipo "2025.2" vía derivar_parametros_periodo
    (mismo esquema que usa el ETL de encuestas: semestre_bio = subperiodo+1)."""
    engine = _obtener_engine_pg()
    with engine.connect() as conn:
        return pd.read_sql(QUERY_ASISTENCIAS_BIOMETRIA_PERIODO, conn, params={"anho": anho, "semestre_id": semestre_id})


def procesar_periodos_biometria(periodos, on_progress=None, cancel_check=None, indice_inicial=0, total=None):
    """Análogo a procesar_anos_syseduca, pero por periodo (ej. "2025.2").
    Devuelve (df_crudo, periodos_con_error, cancelado). df_crudo ya viene en
    shape "detalle" (1 fila = 1 evento de presencia), no necesita parseo
    extra como SysEduca."""
    total = total if total is not None else len(periodos)
    lista = []
    errores = []
    cancelado = False

    for offset, periodo in enumerate(periodos, start=1):
        if cancel_check is not None and cancel_check():
            cancelado = True
            break
        if on_progress is not None:
            on_progress(indice_inicial + offset, total, f"Biometría {periodo}")
        try:
            parametros = derivar_parametros_periodo(periodo)
            df = fetch_asistencias_biometria_periodo(parametros["anho"], parametros["semestre_bio"])
        except Exception as exc:
            log.warning("Fallo la consulta Biometría para periodo %s: %s", periodo, exc)
            errores.append(periodo)
            continue
        if not df.empty:
            lista.append(df)

    df_crudo = pd.concat(lista, ignore_index=True) if lista else pd.DataFrame(
        columns=["fecha", "system_id", "oferta", "planificacion_horario_id", "tipo_clase"]
    )
    return df_crudo, errores, cancelado


COLUMNAS_BIOMETRIA_FINALES = [
    "fecha", "planificacion_horario_id", "oferta_disciplina_id", "ano_id", "anho",
    "periodo_anual_id", "periodo_anual", "id_semestre_asignatura",
    "semestre_asignatura", "disciplinas_id", "asignatura", "turma_id",
    "seccion", "funcionario_id", "docente", "sala_id", "aula",
    "p_local_id", "sede", "matriculados", "presentes",
    "porc_presencia", "ausentes", "tipo_clase", "posee_practica",
]


def agregar_biometria(df_detalle, df_matriculados, ids_activos=None, df_disciplinas_practica=None,
                      pares_activos=None):
    """ids_activos=None -> todos (v1, sin filtrar por system_id).
    ids_activos=<set> -> solo esos alumnos (v2, igual al script original).
    Con pares_activos, matriculados y presentes se restringen a las
    matrículas (oferta x alumno) del período en que cada alumno está en la
    población (ver _matriculados_pool).

    df_disciplinas_practica: ver agregar_syseduca -- misma columna
    "posee_practica" agregada acá también."""
    if df_detalle.empty:
        return pd.DataFrame(columns=COLUMNAS_BIOMETRIA_FINALES)

    df_info_oferta = _info_oferta(df_matriculados)
    pool = _matriculados_pool(df_matriculados, ids_activos, pares_activos)
    total_matriculados = (
        pool.groupby("oferta_disciplina_id")["usuarios_id"].nunique().reset_index(name="matriculados")
    )

    if ids_activos is None:
        detalle = df_detalle
    elif pares_activos:
        claves_pool = pool[["oferta_disciplina_id", "usuarios_id"]].drop_duplicates().rename(
            columns={"oferta_disciplina_id": "oferta", "usuarios_id": "system_id"}
        )
        detalle = df_detalle.merge(claves_pool, on=["oferta", "system_id"], how="inner")
    else:
        detalle = df_detalle[df_detalle["system_id"].isin(ids_activos)]

    # Contar alumnos únicos por clase/horario para evitar duplicados de Biometría
    df_contagem_presenca = (
        detalle.groupby(["fecha", "oferta", "planificacion_horario_id", "tipo_clase"])["system_id"]
        .nunique()
        .reset_index(name="presentes")
        .rename(columns={"oferta": "oferta_disciplina_id"})
    )

    df_final = df_contagem_presenca.merge(df_info_oferta, on="oferta_disciplina_id", how="left")
    df_final = df_final.merge(total_matriculados, on="oferta_disciplina_id", how="left")

    df_final["presentes"] = df_final["presentes"].fillna(0)
    if ids_activos is not None:
        df_final = _aplicar_metricas_v2_preservando_porcentaje(df_final, pool, pares_activos=pares_activos)
    else:
        df_final["ausentes"] = (df_final["matriculados"] - df_final["presentes"]).clip(lower=0)
        df_final["porc_presencia"] = (
            df_final["presentes"] / df_final["matriculados"].replace(0, np.nan) * 100
        ).clip(lower=0, upper=100).round(2)

    df_final["docente"] = df_final["docente"].str.strip().str.replace(r"\s+", " ", regex=True).str.title()
    df_final["fecha"] = pd.to_datetime(df_final["fecha"]).dt.strftime("%d/%m/%Y")
    df_final = df_final.dropna(subset=["ano_id"])

    if df_disciplinas_practica is not None and not df_disciplinas_practica.empty:
        df_final = df_final.merge(df_disciplinas_practica, on="disciplinas_id", how="left")
    else:
        df_final["posee_practica"] = np.nan

    columnas_validas = [c for c in COLUMNAS_BIOMETRIA_FINALES if c in df_final.columns]
    return df_final[columnas_validas].copy()


# ─────────────────────────────────────────────
# UNIFICACIÓN (SysEduca + Biometría)
# ─────────────────────────────────────────────

COLUMNAS_UNIFICADAS_FINALES = [
    "fuente", "fecha", "clase_id", "planificacion_horario_id", "oferta_disciplina_id",
    "ano_id", "anho", "periodo_anual_id", "periodo_anual", "id_semestre_asignatura",
    "semestre_asignatura", "disciplinas_id", "asignatura", "turma_id", "seccion",
    "funcionario_id", "docente", "sala_id", "aula", "p_local_id", "sede",
    "matriculados", "presentes", "ausentes", "porc_presencia", "tipo_clase",
    "posee_practica",
]


def unificar_asistencias(df_syseduca, df_biometria):
    """Junta SysEduca + Biometría, alinea columnas de ID y filtra registros
    sin turma real (matriculados <= 1) -- igual que el script original."""
    df_sys = df_syseduca.copy()
    df_sys["fuente"] = "syseduca"
    df_sys["planificacion_horario_id"] = np.nan

    df_bio = df_biometria.copy()
    df_bio["fuente"] = "biometria"
    df_bio["clase_id"] = np.nan

    df_unificado = pd.concat([df_sys, df_bio], ignore_index=True, sort=False)

    columnas_validas = [c for c in COLUMNAS_UNIFICADAS_FINALES if c in df_unificado.columns]
    df_final = df_unificado[columnas_validas].copy()

    mask_validos = df_final["matriculados"].notna() & (df_final["matriculados"] > 1)
    return df_final[mask_validos].reset_index(drop=True)


# ─────────────────────────────────────────────
# DETALLE DE ASISTENCIA POR ALUMNO (V1 y V2)
# ─────────────────────────────────────────────

COLUMNAS_ALUMNO_FINALES = [
    "fuente", "anho", "periodo_anual", "semestre_asignatura", "asignatura",
    "seccion", "docente", "tipo_clase", "oferta_disciplina_id",
    "usuarios_id", "numero_catraca", "alumno", "aulas",
    "presentes", "ausentes", "porc_presencia",
]


def _cargar_metadatos_alumnos(df_matriculados, ruta_alumnos_v2=None):
    """Extrae `(usuarios_id, numero_catraca, alumno)` desde `df_matriculados`
    y completa faltantes desde `alumnos_v2.parquet` si está disponible.
    """
    partes = []
    if df_matriculados is not None and not df_matriculados.empty and "usuarios_id" in df_matriculados.columns:
        cols_m = ["usuarios_id"]
        if "numero_catraca" in df_matriculados.columns:
            cols_m.append("numero_catraca")
        if "alumno" in df_matriculados.columns:
            cols_m.append("alumno")
        df_m = df_matriculados[cols_m].drop_duplicates("usuarios_id").copy()
        partes.append(df_m)

    ruta = ruta_alumnos_v2 or os.path.join("assets", "data", "v2", "alumnos_v2.parquet")
    necesita_respaldo = (
        not partes
        or "alumno" not in partes[0].columns
        or "numero_catraca" not in partes[0].columns
    )
    if necesita_respaldo and os.path.exists(ruta):
        try:
            df_parq = pd.read_parquet(
                ruta,
                columns=["usuarios_id", "numero_catraca", "nome_sobrenome"],
            ).drop_duplicates("usuarios_id").rename(columns={"nome_sobrenome": "alumno"})
            partes.append(df_parq)
        except Exception as exc:
            log.warning("No se pudieron leer metadatos nominales desde alumnos_v2 (%s): %s", ruta, exc)

    if not partes:
        return pd.DataFrame(columns=["usuarios_id", "numero_catraca", "alumno"])

    for p in partes:
        p["usuarios_id"] = pd.to_numeric(p["usuarios_id"], errors="coerce")
    partes = [p.dropna(subset=["usuarios_id"]).copy() for p in partes]
    for p in partes:
        p["usuarios_id"] = p["usuarios_id"].astype(int)

    base = partes[0].copy()
    if len(partes) > 1:
        respaldo = partes[1]
        base = base.merge(respaldo, on="usuarios_id", how="outer", suffixes=("", "_resp"))
        if "alumno_resp" in base.columns:
            base["alumno"] = base.get("alumno").fillna(base["alumno_resp"]) if "alumno" in base.columns else base["alumno_resp"]
            base.drop(columns=["alumno_resp"], inplace=True)
        if "numero_catraca_resp" in base.columns:
            base["numero_catraca"] = (
                base.get("numero_catraca").fillna(base["numero_catraca_resp"])
                if "numero_catraca" in base.columns
                else base["numero_catraca_resp"]
            )
            base.drop(columns=["numero_catraca_resp"], inplace=True)

    if "numero_catraca" not in base.columns:
        base["numero_catraca"] = pd.NA
    if "alumno" not in base.columns:
        base["alumno"] = pd.NA

    base["usuarios_id"] = pd.to_numeric(base["usuarios_id"], errors="coerce")
    base = base.dropna(subset=["usuarios_id"]).copy()
    base["usuarios_id"] = base["usuarios_id"].astype(int)
    base["numero_catraca"] = pd.to_numeric(base["numero_catraca"], errors="coerce").astype("Int64")
    base["alumno"] = (
        base["alumno"]
        .fillna("Sin Nombre")
        .astype(str)
        .str.strip()
        .str.replace(r"\s+", " ", regex=True)
        .str.title()
    )
    return base[["usuarios_id", "numero_catraca", "alumno"]].drop_duplicates("usuarios_id")


def _agregar_asistencia_alumnos_fuente(pool_uniq, aulas_df, pres_df, aulas_origen_df, cols_clave_of, fuente):
    """Calcula aulas, presentes, ausentes y % de presencia por alumno y oferta
    para una fuente específica (`syseduca` o `biometria`), preservando la presencia
    proporcional cuando un alumno fue reasignado de oferta en V2.
    """
    if pool_uniq.empty or aulas_df.empty:
        return pd.DataFrame()

    cols_clave_origen = ["_oferta_origen"] + [c for c in cols_clave_of if c != "oferta_disciplina_id"]
    df_res = pool_uniq.merge(aulas_df, on="oferta_disciplina_id", how="inner")
    if df_res.empty:
        return pd.DataFrame()

    df_res = df_res.merge(pres_df, on=cols_clave_origen + ["usuarios_id"], how="left")
    df_res = df_res.merge(aulas_origen_df, on=cols_clave_origen, how="left")

    df_res["aulas"] = pd.to_numeric(df_res["aulas"], errors="coerce").fillna(0).astype(int)
    pres_raw = pd.to_numeric(df_res["presentes"], errors="coerce").fillna(0.0)
    aulas_orig = pd.to_numeric(df_res["_aulas_origen"], errors="coerce").fillna(0).astype(int)
    cambia_oferta = (df_res["_oferta_origen"] != df_res["oferta_disciplina_id"]) & (aulas_orig > 0)

    pres_calc = np.where(
        cambia_oferta,
        np.round((pres_raw / aulas_orig.replace(0, np.nan)) * df_res["aulas"]).fillna(0.0),
        pres_raw,
    )
    df_res["presentes"] = np.minimum(pd.Series(pres_calc, index=df_res.index).fillna(0).astype(int), df_res["aulas"]).clip(lower=0)
    df_res["ausentes"] = (df_res["aulas"] - df_res["presentes"]).clip(lower=0).astype(int)
    df_res["porc_presencia"] = np.where(
        df_res["aulas"] > 0,
        (df_res["presentes"] / df_res["aulas"] * 100.0).clip(0.0, 100.0).round(2),
        0.0,
    )
    df_res["fuente"] = fuente
    return df_res


def generar_asistencia_por_alumno(
    detalle_sys,
    df_crudo_bio,
    df_matriculados,
    ids_activos=None,
    pares_activos=None,
    df_unificado_ref=None,
):
    """Genera el detalle consolidado de asistencia por alumno y oferta/tipo de clase
    para V1 (`ids_activos=None`) o V2 (`ids_activos` definido), reutilizando la
    extracción ya obtenida de SysEduca y Biometría.
    """
    if df_matriculados is None or df_matriculados.empty:
        return pd.DataFrame(columns=COLUMNAS_ALUMNO_FINALES)

    es_v2 = ids_activos is not None
    if es_v2:
        pool_base = _matriculados_pool(df_matriculados, ids_activos, pares_activos)
        pool = _aplicar_ajustes_pool_v2(pool_base, pares_activos=pares_activos)
    else:
        pool = df_matriculados.copy()
        pool["_oferta_origen"] = pool["oferta_disciplina_id"]

    if pool.empty:
        return pd.DataFrame(columns=COLUMNAS_ALUMNO_FINALES)

    pool = pool.copy()
    pool["usuarios_id"] = pd.to_numeric(pool["usuarios_id"], errors="coerce")
    pool["oferta_disciplina_id"] = pd.to_numeric(pool["oferta_disciplina_id"], errors="coerce")
    pool["_oferta_origen"] = pd.to_numeric(pool["_oferta_origen"], errors="coerce").fillna(pool["oferta_disciplina_id"])
    pool["_ano_pool"] = pd.to_numeric(pool["ano"], errors="coerce").fillna(0).astype(int)
    pool["_per_pool"] = pd.to_numeric(pool["periodo_anual"], errors="coerce").fillna(0).astype(int)
    pool = pool.dropna(subset=["usuarios_id", "oferta_disciplina_id"]).copy()
    if pool.empty:
        return pd.DataFrame(columns=COLUMNAS_ALUMNO_FINALES)

    pool["usuarios_id"] = pool["usuarios_id"].astype(int)
    pool["oferta_disciplina_id"] = pool["oferta_disciplina_id"].astype(int)
    pool["_oferta_origen"] = pool["_oferta_origen"].astype(int)

    subset_dedup = ["oferta_disciplina_id", "_ano_pool", "_per_pool", "usuarios_id"] if es_v2 else ["oferta_disciplina_id", "usuarios_id"]
    pool_uniq = pool[["oferta_disciplina_id", "_oferta_origen", "_ano_pool", "_per_pool", "usuarios_id"]].drop_duplicates(
        subset=subset_dedup
    )

    partes = []

    # 1. Fuente SysEduca (Teórica)
    if detalle_sys is not None and not detalle_sys.empty:
        det_s = detalle_sys.copy()
        det_s["oferta_disciplina_id"] = pd.to_numeric(det_s["oferta_disciplina_id"], errors="coerce")
        det_s["usuarios_id"] = pd.to_numeric(det_s["usuarios_id"], errors="coerce")
        det_s = det_s.dropna(subset=["oferta_disciplina_id", "usuarios_id"]).copy()
        if not det_s.empty:
            det_s["oferta_disciplina_id"] = det_s["oferta_disciplina_id"].astype(int)
            det_s["usuarios_id"] = det_s["usuarios_id"].astype(int)
            aulas_sys = (
                det_s.groupby("oferta_disciplina_id")["clase_id"]
                .nunique()
                .reset_index(name="aulas")
            )
            aulas_origen_sys = aulas_sys.rename(columns={"oferta_disciplina_id": "_oferta_origen", "aulas": "_aulas_origen"})
            pres_sys = (
                det_s[det_s["presente"] == True]
                .groupby(["oferta_disciplina_id", "usuarios_id"])["clase_id"]
                .nunique()
                .reset_index(name="presentes")
                .rename(columns={"oferta_disciplina_id": "_oferta_origen"})
            )
            res_sys = _agregar_asistencia_alumnos_fuente(
                pool_uniq, aulas_sys, pres_sys, aulas_origen_sys, ["oferta_disciplina_id"], "syseduca"
            )
            if not res_sys.empty:
                res_sys["tipo_clase"] = "Teórica"
                partes.append(res_sys)

    # 2. Fuente Biometría (Teórica / Práctica)
    if df_crudo_bio is not None and not df_crudo_bio.empty:
        det_b = df_crudo_bio.copy()
        det_b["oferta_disciplina_id"] = pd.to_numeric(det_b["oferta"], errors="coerce")
        det_b["usuarios_id"] = pd.to_numeric(det_b["system_id"], errors="coerce")
        det_b = det_b.dropna(subset=["oferta_disciplina_id", "usuarios_id"]).copy()
        if not det_b.empty:
            det_b["oferta_disciplina_id"] = det_b["oferta_disciplina_id"].astype(int)
            det_b["usuarios_id"] = det_b["usuarios_id"].astype(int)
            det_b["_clave_clase"] = (
                det_b["fecha"].astype(str) + "|" + det_b["planificacion_horario_id"].astype(str)
            )
            aulas_bio = (
                det_b.groupby(["oferta_disciplina_id", "tipo_clase"])["_clave_clase"]
                .nunique()
                .reset_index(name="aulas")
            )
            aulas_origen_bio = aulas_bio.rename(
                columns={"oferta_disciplina_id": "_oferta_origen", "aulas": "_aulas_origen"}
            )
            pres_bio = (
                det_b.groupby(["oferta_disciplina_id", "tipo_clase", "usuarios_id"])["_clave_clase"]
                .nunique()
                .reset_index(name="presentes")
                .rename(columns={"oferta_disciplina_id": "_oferta_origen"})
            )
            res_bio = _agregar_asistencia_alumnos_fuente(
                pool_uniq,
                aulas_bio,
                pres_bio,
                aulas_origen_bio,
                ["oferta_disciplina_id", "tipo_clase"],
                "biometria",
            )
            if not res_bio.empty:
                partes.append(res_bio)

    if not partes:
        return pd.DataFrame(columns=COLUMNAS_ALUMNO_FINALES)

    df_out = pd.concat(partes, ignore_index=True)

    # 3. Enlazar metadatos de oferta (priorizando el dataset unificado de referencia)
    if df_unificado_ref is not None and not df_unificado_ref.empty:
        ref = df_unificado_ref.copy()
        ref["oferta_disciplina_id"] = pd.to_numeric(ref["oferta_disciplina_id"], errors="coerce")
        ref["anho"] = pd.to_numeric(ref["anho"], errors="coerce")
        ref["periodo_anual"] = pd.to_numeric(ref["periodo_anual"], errors="coerce")
        ref = ref.dropna(subset=["oferta_disciplina_id", "anho", "periodo_anual"]).copy()
        ref["oferta_disciplina_id"] = ref["oferta_disciplina_id"].astype(int)
        ref["anho"] = ref["anho"].astype(int)
        ref["periodo_anual"] = ref["periodo_anual"].astype(int)

        cols_meta = ["fuente", "oferta_disciplina_id", "tipo_clase", "anho", "periodo_anual", "semestre_asignatura", "asignatura", "seccion", "docente"]
        if es_v2:
            df_out = df_out.rename(columns={"_ano_pool": "anho", "_per_pool": "periodo_anual"})
            clave_ref = ["fuente", "oferta_disciplina_id", "tipo_clase", "anho", "periodo_anual"]
            ref_u = ref[cols_meta].drop_duplicates(subset=clave_ref)
            df_out = df_out.merge(ref_u, on=clave_ref, how="inner")
        else:
            clave_ref = ["fuente", "oferta_disciplina_id", "tipo_clase"]
            ref_u = ref[cols_meta].drop_duplicates(subset=clave_ref)
            df_out = df_out.merge(ref_u, on=clave_ref, how="inner")
    else:
        info_of = _info_oferta(df_matriculados).copy()
        info_of["oferta_disciplina_id"] = pd.to_numeric(info_of["oferta_disciplina_id"], errors="coerce")
        info_of = info_of.dropna(subset=["oferta_disciplina_id"]).copy()
        info_of["oferta_disciplina_id"] = info_of["oferta_disciplina_id"].astype(int)
        info_of["asignatura"] = info_of["disciplinas_id"].map(MAPA_DISCIPLINAS).fillna(info_of["asignatura"])
        info_of["docente"] = (
            info_of["docente"]
            .fillna("Sin Docente")
            .astype(str)
            .str.strip()
            .str.replace(r"\s+", " ", regex=True)
            .str.title()
        )
        cols_of = ["oferta_disciplina_id", "semestre_asignatura", "asignatura", "seccion", "docente"]
        if es_v2:
            df_out = df_out.rename(columns={"_ano_pool": "anho", "_per_pool": "periodo_anual"})
            df_out = df_out.merge(info_of[cols_of], on="oferta_disciplina_id", how="left")
            if RENOMBRAMIENTOS_SECCION_ASISTENCIAS_V2 and "seccion" in df_out.columns:
                a_arr = pd.to_numeric(df_out["anho"], errors="coerce").fillna(0).astype(int)
                p_arr = pd.to_numeric(df_out["periodo_anual"], errors="coerce").fillna(0).astype(int)
                s_arr = (
                    pd.to_numeric(
                        df_out["semestre_asignatura"].astype(str).str.extract(r"(\d+)")[0],
                        errors="coerce",
                    )
                    .fillna(0)
                    .astype(int)
                )
                sec_arr = df_out["seccion"].fillna("").astype(str).str.strip()
                df_out["seccion"] = [
                    RENOMBRAMIENTOS_SECCION_ASISTENCIAS_V2.get((int(a), int(p), int(s), sec), sec)
                    for a, p, s, sec in zip(a_arr, p_arr, s_arr, sec_arr)
                ]
        else:
            cols_of_v1 = ["oferta_disciplina_id", "anho", "periodo_anual", "semestre_asignatura", "asignatura", "seccion", "docente"]
            df_out = df_out.merge(info_of[cols_of_v1], on="oferta_disciplina_id", how="left")

    if df_out.empty:
        return pd.DataFrame(columns=COLUMNAS_ALUMNO_FINALES)

    # 4. Metadatos nominales del alumno (catraca y nombre)
    meta_alumnos = _cargar_metadatos_alumnos(df_matriculados)
    df_out = df_out.merge(meta_alumnos, on="usuarios_id", how="left")
    if "numero_catraca" not in df_out.columns:
        df_out["numero_catraca"] = pd.NA
    if "alumno" not in df_out.columns:
        df_out["alumno"] = "Sin Nombre"
    df_out["alumno"] = df_out["alumno"].fillna("Sin Nombre")

    df_out = df_out.drop_duplicates(
        subset=["fuente", "anho", "periodo_anual", "oferta_disciplina_id", "tipo_clase", "usuarios_id"]
    )
    return df_out[COLUMNAS_ALUMNO_FINALES].reset_index(drop=True)
