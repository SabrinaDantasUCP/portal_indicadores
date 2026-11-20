"""
services/etl/encuestas_etl.py

Funciones puras de extracción/cálculo del ETL de encuestas — sin ningún
código ejecutable a nivel de módulo, así que es seguro hacer
`from services.etl.encuestas_etl import ...` desde el admin module o desde
el cron runner (services/etl/encuesta_runner.py) sin disparar consultas.

Para uso manual/notebook (con las mismas celdas de siempre), ver
scripts/etl_encuestas.py, que ahora es solo un wrapper fino sobre este
módulo.

Gera os indicadores de avance de encuestas docentes (2026-2) e exporta
CSVs prontos para serem consumidos pelo dashboard em Streamlit.

Gera:
  1. avance_por_materia_seccion_grupo -> % de avance quebrado por
     materia + sección + grupo (já dá pra derivar "por materia" ou
     "por sección" agrupando esse CSV no dashboard).
  2. avance_general -> resumo único: total de alumnos que TINHAM que
     responder x quantos JÁ responderam pelo menos uma (todas
     materias/secciones juntas) x quantos JÁ responderam TODAS as suas
     encuestas pendentes.
  3. avance_por_alumno -> grano de alumno individual: 1 línea por
     (alumno x materia/sección/grupo), com o booleano `respondio`. É a
     base que permite fazer um distinct real de alumnos em qualquer
     nível de agregación (materia, sección, grupo) no dashboard, em vez
     de depender de somas de conteos já agregados por docente.

Fontes de dados:
  1. Banco "bio" (Postgres)      -> query de planificación (o que era ESPERADO)
  2. Banco "Academico" (SQL Sv)  -> RespuestaUsuario (o que já foi RESPONDIDO)
  3. Banco "Academico" (SQL Sv)  -> QUERY_CONTACTO (quem REALMENTE deveria
     responder: alumnos com matrícula ativa no periodo/subperiodo/semestre
     configurados ali)

IMPORTANTE - confirmar antes de rodar em produção:
  - JOIN_KEY: qual campo liga os dois bancos.
      "planificacion_id" -> RespuestaUsuario.PlanificacionId = PlanificacionDetalle.planificacion_id (mais seguro, recomendado)
      "system_id"        -> RespuestaUsuario.IdAlumnoExterno = PlanificacionDetalle.system_id (fallback, menos preciso)
  - Se os nomes de materia/sección/grupo batem 100% em texto entre os dois bancos.
  - "respondio" é calculado por par (PlanificacionId, IdAlumnoExterno), sem
    considerar o docente. Se um grupo/sección tem mais de um docente
    (mais de uma linha em RespuestaUsuario para o mesmo PlanificacionId),
    o aluno é marcado como "respondio" assim que responder a QUALQUER um
    dos docentes daquele grupo — não necessariamente todos. Isso é uma
    limitação conhecida do pipeline atual, não introduzida agora.
  - O universo de "quem deveria responder" (alumnos_esperados) é
    restringido pela QUERY_CONTACTO: df_plan (planificación/bio) mantém
    as materias/secciones/grupos, mas só entram no cálculo os alumnos
    cujo system_id também aparece em QUERY_CONTACTO (id_syseduca =
    system_id). Isso é aplicado ANTES de calcular qualquer indicador
    (avance_por_materia_seccion_grupo, avance_general, avance_por_alumno)
    e é o que gera o primeiro CSV combinado.
    O filtro por ids ativos (ver services/etl/activos_ids.py) continua
    existindo, mas como uma restrição ADICIONAL em cima dessa (só afeta o
    segundo CSV, avance_por_alumno_activos — ver
    exportar_avance_por_alumno_activos).

Como usar (VPNs separadas — bio e SQL Server não estão acessíveis ao mesmo tempo):

  0. Crie um .env (ou exporte no shell) com as variáveis abaixo:

       # SQL Server - ERP / Academico
       SQLSRV_ERP_USER=usuario
       SQLSRV_ERP_PASSWORD=senha
       SQLSRV_ERP_HOST=56.124.105.133
       SQLSRV_ERP_PORT=1433
       SQLSRV_ERP_DB=ERP.PRE

       # PostgreSQL - biometria (planificación)
       PG_USER=usuario
       PG_PASSWORD=senha
       PG_HOST=10.20.8.81
       PG_PORT=5432
       PG_DB=attendance

     pip install pandas sqlalchemy psycopg2-binary pyodbc python-dotenv

  1. Conecte na VPN da bio/Postgres e rode SÓ isso (gera planificacion_raw.csv):

       from generar_indicadores_encuestas import exportar_planificacion
       exportar_planificacion(anho=2026, semestre=2, output_dir="./output")

  2. Desconecte, conecte na VPN do SQL Server/ERP e rode SÓ isso
     (gera respuestas_raw.csv, contacto_raw.csv e encuesta_raw.csv):

       from generar_indicadores_encuestas import exportar_respuestas
       exportar_respuestas(id_encuesta=3, anho=2026, subperiodo=1, output_dir="./output")

  3. Sem precisar de nenhuma VPN, junte os CSVs e gere os indicadores:

       from generar_indicadores_encuestas import generar_indicadores
       exports = generar_indicadores(
           id_encuesta=3, anho=2026, semestre=2, subperiodo=1,
           offline_plan_csv="./output/planificacion_raw.csv",
           offline_resp_csv="./output/respuestas_raw.csv",
           offline_contacto_csv="./output/contacto_raw.csv",
           output_dir="./output",
       )

  Alternativa via terminal, se tiver as duas VPNs ativas ao mesmo tempo:
       python generar_indicadores_encuestas.py --id-encuesta 3 --anho 2026 --semestre 2 --subperiodo 1

  Nota: "subperiodo" (1 o 2) es el valor "de negocio" usado en QUERY_CONTACTO
  (ver derivar_parametros_periodo); "semestre" es el semestre_id que espera
  bio, con un offset fijo de +1 respecto al subperiodo.
"""

import os
import re
import sys
import argparse
import logging
import unicodedata
from datetime import datetime

import pandas as pd
from sqlalchemy import create_engine, text

try:
    from dotenv import load_dotenv

    load_dotenv()  # carrega o .env se existir, na pasta atual
except ImportError:
    pass

# --------------------------------------------------------------------------
# CONFIG - ajustar aqui ou via variáveis de ambiente
# --------------------------------------------------------------------------

def _build_pg_conn_string() -> str:
    user = os.getenv("PG_USER")
    password = os.getenv("PG_PASSWORD")
    host = os.getenv("PG_HOST")
    port = os.getenv("PG_PORT", "5432")
    db = os.getenv("PG_DB")
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"


def _build_mssql_conn_string() -> str:
    user = os.getenv("SQLSRV_ERP_USER")
    password = os.getenv("SQLSRV_ERP_PASSWORD")
    host = os.getenv("SQLSRV_ERP_HOST")
    port = os.getenv("SQLSRV_ERP_PORT", "1433")
    db = os.getenv("SQLSRV_ERP_DB")
    driver = os.getenv("SQLSRV_ODBC_DRIVER", "ODBC Driver 17 for SQL Server")
    driver_q = driver.replace(" ", "+")
    return (
        f"mssql+pyodbc://{user}:{password}@{host}:{port}/{db}"
        f"?driver={driver_q}"
    )


CONFIG = {
    # Postgres - sistema "bio" / biometria (planificación)
    # Monta a partir de: PG_USER, PG_PASSWORD, PG_HOST, PG_PORT, PG_DB
    "PG_CONN_STRING": os.getenv("PG_CONN_STRING") or _build_pg_conn_string(),
    # SQL Server - sistema ERP / Academico (encuestas)
    # Monta a partir de: SQLSRV_ERP_USER, SQLSRV_ERP_PASSWORD, SQLSRV_ERP_HOST,
    # SQLSRV_ERP_PORT, SQLSRV_ERP_DB
    "MSSQL_CONN_STRING": os.getenv("MSSQL_CONN_STRING") or _build_mssql_conn_string(),
    # Pasta de saída dos CSVs
    "OUTPUT_DIR": os.getenv("OUTPUT_DIR", "./output"),
    # Qual chave usar para juntar planificación (bio) com respuestas (encuestas)
    #   "planificacion_id"  -> recomendado, mais seguro (junta por ID)
    #   "system_id"         -> junta por IdAlumnoExterno = system_id
    "JOIN_KEY": os.getenv("JOIN_KEY", "planificacion_id"),
    # "carrera" é o único metadado que NÃO existe em nenhum dos dois bancos.
    # sede / nombre_encuesta / vigencia vêm de Academico.Encuesta +
    # Parametrizacion.Sede (ver fetch_encuesta_metadata). periodo já vem
    # da planificación (bio).
    "CARRERA": os.getenv("CARRERA", "Medicina"),
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
log = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# QUERIES
# --------------------------------------------------------------------------

QUERY_PLANIFICACION = """
SELECT DISTINCT
    p.attendee_id,
    a3.system_id,
    concat(a3.first_name, ' ', a3.last_name) AS alumno,
    p.grupo_id,
    g."name" AS grupo,
    concat(a2.first_name, ' ', a2.last_name) AS docente,
    p2.teacher_id AS docente_id,
    p3.anho,
    s2."name" AS periodo,
    c."name" AS asignatura,
    p3.course_id,
    s."name" AS seccion,
    p3.seccion_id AS seccion_id_bio,
    p3.semestre_id AS semestre_id_bio,
    p2.planificacion_id
FROM planificacion_horario_attendee p
JOIN planificacionhorario p2 ON p.planificacion_horario_id = p2.id
JOIN planificacion p3 ON p2.planificacion_id = p3.id
JOIN grupo g ON p.grupo_id = g.id
JOIN course c ON p3.course_id = c.id
JOIN seccion s ON p3.seccion_id = s.id
JOIN attendee a2 ON p2.teacher_id = a2.id
JOIN semestre s2 ON p3.semestre_id = s2.id
JOIN attendee a3 ON p.attendee_id = a3.id
JOIN planificacion_attendee pa
    ON p2.planificacion_id = pa.planificacion_id
   AND p.attendee_id = pa.attendee_id
WHERE p2.tipo_planificacion = 1 
  AND p2.referida_id is null
  AND p3.anho = :anho
  AND p3.semestre_id = :semestre
"""

QUERY_RESPUESTAS = """
SELECT
    ru.Id,
    ru.IdEncuesta,
    ru.IdPregunta,
    ru.IdRespuesta,
    ru.IdUsuario,
    ru.IdAlumnoExterno,
    ru.IdDocenteExterno,
    ru.IdGrupoExterno,
    ru.IdSeccionExterno,
    ru.IdAsignaturaExterno,
    ru.PlanificacionId,
    ru.IdInscripcion,
    ru.DocenteNombre,
    ru.AsignaturaNombre,
    ru.SeccionNombre,
    ru.GrupoNombre,
    ru.CreatedAt
FROM Academico.RespuestaUsuario ru WITH (NOLOCK)
WHERE ru.IdEncuesta = :id_encuesta
"""

QUERY_RESPUESTAS_RANGO = """
SELECT
    ru.Id,
    ru.IdEncuesta,
    ru.IdPregunta,
    ru.IdRespuesta,
    ru.IdUsuario,
    ru.IdAlumnoExterno,
    ru.IdDocenteExterno,
    ru.IdGrupoExterno,
    ru.IdSeccionExterno,
    ru.IdAsignaturaExterno,
    ru.PlanificacionId,
    ru.IdInscripcion,
    ru.DocenteNombre,
    ru.AsignaturaNombre,
    ru.SeccionNombre,
    ru.GrupoNombre,
    ru.CreatedAt
FROM Academico.RespuestaUsuario ru WITH (NOLOCK)
WHERE ru.IdEncuesta = :id_encuesta
  AND ru.Id >= :min_id AND ru.Id < :max_id
"""

# ru.IdAlumnoExterno vem NULO na maioria dos casos. O ID externo real do
# aluno (o mesmo "system_id" da bio) é obtido via:
#   RespuestaUsuario.IdUsuario = Sistema.Usuario.Id
#   Sistema.Usuario.Id        = dbo.Contacto.IdUser
#   dbo.Contacto.IdExternoUsuario  <- valor que queremos (aliased como
#   IdAlumnoExterno pra manter o resto do pipeline sem precisar mudar nada)
#
# Além disso, QUERY_CONTACTO usa LEFT JOIN com PeriodoLectivoSyseduca e
# UsuariosSyseduca: isso garante que TODOS os usuários tenham seu
# IdAlumnoExterno mapeado (para que nenhum aluno que respondeu a enquete
# seja descartado por mudança de status), enquanto id_syseduca identifica
# os alunos com matrícula ativa nos semestres 1 a 10.
QUERY_CONTACTO = """
SELECT DISTINCT
    s.Id AS IdUsuario,
    c.IdExternoUsuario AS IdAlumnoExterno,
    CASE
        WHEN pl.id_syseduca IS NOT NULL
         AND pl.status_inscripcion = 'Activo'
         AND pl.semestre IN (1,2,3,4,5,6,7,8,9,10)
         AND us.id_syseduca IS NOT NULL
         AND us.status_matricula = 'Activo'
        THEN us.id_syseduca
        ELSE NULL
    END AS id_syseduca,
    LTRIM(RTRIM(CONCAT(ISNULL(us.nombre_alumno, ''), ' ', ISNULL(us.apellidos_alumno, '')))) AS AlumnoNombre
FROM Sistema.Usuario s WITH (NOLOCK)
JOIN dbo.Contacto c WITH (NOLOCK) ON c.IdUser = s.Id
LEFT JOIN dbo.PeriodoLectivoSyseduca pl WITH (NOLOCK)
    ON pl.id_syseduca = c.IdExternoUsuario
   AND pl.periodo = :anho
   AND pl.subperiodo = :subperiodo
LEFT JOIN dbo.UsuariosSyseduca us WITH (NOLOCK)
    ON us.id_syseduca = c.IdExternoUsuario
WHERE s.DeletedAt IS NULL
  AND c.DeletedAt IS NULL
  AND c.IdExternoUsuario IS NOT NULL
  AND (us.nombre_alumno IS NULL OR (us.nombre_alumno NOT LIKE '%Test%' AND us.nombre_alumno NOT LIKE '%Prueba%'))
  AND (us.apellidos_alumno IS NULL OR (us.apellidos_alumno NOT LIKE '%Test%' AND us.apellidos_alumno NOT LIKE '%Prueba%'));
"""

# Metadados da encuesta (nome, vigencia, sede, semestres habilitados) que
# não estavam sendo buscados antes. Mesma VPN/base que RespuestaUsuario
# (SQL Server). IMPORTANTE: filtra DeletedAt IS NULL tanto em Encuesta
# quanto em Sede. SemestresHabilitados vem de Academico.EncuestaSemestres +
# Parametrizacion.Semestre, agregados numa string só (ex: "2025-2, 2026-1").
QUERY_ENCUESTA = """
SELECT
    e.Id AS IdEncuesta,
    e.Nombre AS NombreEncuesta,
    e.FechaDesde,
    e.FechaHasta,
    e.IdSede,
    s.Nombre AS Sede,
    (
        SELECT STRING_AGG(sem.Nombre, ', ') WITHIN GROUP (ORDER BY sem.id)
        FROM [Academico].[EncuestaSemestres] es WITH (NOLOCK)
        JOIN [Parametrizacion].[Semestre] sem WITH (NOLOCK) ON sem.id = es.IdSemestre
        WHERE es.IdEncuesta = e.Id
    ) AS SemestresHabilitados
FROM [Academico].[Encuesta] e WITH (NOLOCK)
LEFT JOIN [Parametrizacion].[Sede] s WITH (NOLOCK)
    ON s.Id = e.IdSede AND s.DeletedAt IS NULL
WHERE e.Id = :id_encuesta AND e.DeletedAt IS NULL
"""


# Estrutura da EV1 (opinião do estudante) no grão de PREGUNTA. Cada
# pregunta É um "criterio"; ela já carrega no próprio registro o indicador
# (IdIndicadoresDesempenoDocente) e a dimensão (IdDimensionEvaluacionDocente)
# a que pertence — não precisa de nenhuma tabela de config manual. Os
# catálogos de indicador/dimensão trazem só o Nombre pra exibição. Filtra
# DeletedAt IS NULL nos três (há indicadores soft-deletados, ex. "Indicador
# A1"). Peso vem preenchido mas NÃO é usado no cálculo (a pedido: escala
# Likert 1-5 sem ponderar) — exportado só como referência.
QUERY_ESTRUCTURA_ENCUESTA = """
SELECT
    ep.Id                             AS id_criterio,
    ep.Pregunta                       AS criterio,
    ep.Peso                           AS peso,
    ep.IdIndicadoresDesempenoDocente  AS id_indicador,
    ind.Nombre                        AS indicador,
    ep.IdDimensionEvaluacionDocente   AS id_dimension,
    dim.Nombre                        AS dimension
FROM [Academico].[EncuestaPregunta] ep WITH (NOLOCK)
LEFT JOIN [Parametrizacion].[IndicadoresDesempenoDocente] ind WITH (NOLOCK)
    ON ind.Id = ep.IdIndicadoresDesempenoDocente AND ind.DeletedAt IS NULL
LEFT JOIN [Parametrizacion].[DimensionEvaluacionDocente] dim WITH (NOLOCK)
    ON dim.Id = ep.IdDimensionEvaluacionDocente AND dim.DeletedAt IS NULL
WHERE ep.IdEncuesta = :id_encuesta AND ep.DeletedAt IS NULL
"""

# Escala de resposta da encuesta: cada opção habilitada com seu Puntaje.
# RespuestaUsuario.IdRespuesta casa DIRETO com TipoRespuestaEncuesta.Id
# (confirmado: p/ IdEncuesta=3 o RespuestaUsuario.IdRespuesta vem = 8, que é
# TipoRespuestaEncuesta.Id de "5 - Totalmente de acuerdo", enquanto os
# EncuestaRespuesta.Id dessa encuesta são 97..101 — logo IdRespuesta NÃO
# aponta pra EncuestaRespuesta.Id). EncuestaRespuesta entra só pra restringir
# a escala às opções realmente habilitadas nessa encuesta. Puntaje NULL =
# opção não numérica (Si/No/Tal vez) — descartada nos promédios.
QUERY_ESCALA_ENCUESTA = """
SELECT
    tre.Id      AS id_respuesta,
    tre.Nombre  AS respuesta,
    tre.Puntaje AS puntaje
FROM [Academico].[EncuestaRespuesta] er WITH (NOLOCK)
JOIN [Parametrizacion].[TipoRespuestaEncuesta] tre WITH (NOLOCK)
    ON tre.Id = er.IdTipoRespuestaEncuesta AND tre.DeletedAt IS NULL
WHERE er.IdEncuesta = :id_encuesta
"""

# Consulta de respuestas libres / abiertas de los estudiantes (Preguntas 17, 18 y 19 de EV1)
QUERY_RESPUESTAS_ABIERTAS = """
SELECT
    rau.Id,
    rau.IdEncuesta,
    rau.IdPreguntaAbierta,
    pae.Pregunta,
    rau.IdUsuario,
    rau.IdAlumnoExterno,
    rau.IdDocenteExterno,
    rau.DocenteNombre,
    rau.IdAsignaturaExterno,
    rau.AsignaturaNombre,
    rau.IdSeccionExterno,
    rau.SeccionNombre,
    rau.IdGrupoExterno,
    rau.GrupoNombre,
    rau.PlanificacionId,
    rau.IdInscripcion,
    rau.Respuesta,
    rau.CreatedAt
FROM [Academico].[RespuestaAbiertaUsuario] rau WITH (NOLOCK)
LEFT JOIN [Academico].[PreguntaAbiertaEncuesta] pae WITH (NOLOCK)
    ON pae.Id = rau.IdPreguntaAbierta AND pae.DeletedAt IS NULL
WHERE rau.IdEncuesta = :id_encuesta
  AND rau.DeletedAt IS NULL
  AND LTRIM(RTRIM(ISNULL(rau.Respuesta, ''))) <> ''
"""


# Consulta de respuestas de Coevaluación entre Docentes Pares (EV3 / IdEncuesta = 4)
# En esta encuesta UsaRespuestasGenerales = False, por lo que ru.IdRespuesta viene NULL
# y la opción marcada se almacena en ru.IdEncuestaPreguntaRespuesta -> Academico.EncuestaPreguntaRespuesta -> Parametrizacion.TipoRespuestaEncuesta (escala 1..4).
# Asimismo, identifica al docente evaluador vía ru.IdUsuario -> Academico.Docente (d_eval.Id_Externo = docente_id en Biometría)
# y al par docente evaluado vía ru.IdDocenteExterno -> Academico.Docente (d_par.Id_Externo = docente_id en Biometría),
# además de resolver Materia y Sección vía Parametrizacion.Seccion -> PlanEstudioDetalle -> Curso.
QUERY_RESPUESTAS_PARES = """
SELECT
    ru.Id,
    ru.IdEncuesta,
    ru.IdPregunta,
    ep.Pregunta AS PreguntaTexto,
    ep.IdDimensionEvaluacionDocente,
    dim.Nombre AS DimensionNombre,
    ru.IdRespuesta,
    ru.IdEncuestaPreguntaRespuesta,
    COALESCE(tre_epr.Id, tre_er.Id) AS IdTipoRespuesta,
    COALESCE(tre_epr.Nombre, tre_er.Nombre) AS RespuestaTexto,
    COALESCE(tre_epr.Puntaje, tre_er.Puntaje) AS Puntaje,
    ru.IdUsuario,
    d_eval.Id AS EvaluadorDocenteId_ERP,
    TRY_CAST(d_eval.Id_Externo AS INT) AS EvaluadorIdExterno,
    LTRIM(RTRIM(CONCAT(ISNULL(d_eval.Nombre, ''), ' ', ISNULL(d_eval.Apellido, '')))) AS EvaluadorNombre_ERP,
    ru.IdDocenteExterno AS EvaluadoDocenteId_ERP,
    TRY_CAST(d_par.Id_Externo AS INT) AS EvaluadoIdExterno,
    COALESCE(NULLIF(LTRIM(RTRIM(ru.DocenteNombre)), ''), LTRIM(RTRIM(CONCAT(ISNULL(d_par.Nombre, ''), ' ', ISNULL(d_par.Apellido, ''))))) AS EvaluadoNombre_ERP,
    ru.IdAsignaturaExterno,
    ru.IdSeccionExterno,
    COALESCE(NULLIF(LTRIM(RTRIM(ru.AsignaturaNombre)), ''), cur.Nombre) AS AsignaturaNombre_ERP,
    COALESCE(NULLIF(LTRIM(RTRIM(ru.SeccionNombre)), ''), s.Nombre) AS SeccionNombre_ERP,
    ru.IdGrupoExterno,
    ru.GrupoNombre,
    ru.PlanificacionId,
    ru.CreatedAt
FROM [Academico].[RespuestaUsuario] ru WITH (NOLOCK)
LEFT JOIN [Academico].[EncuestaPregunta] ep WITH (NOLOCK)
    ON ep.Id = ru.IdPregunta AND ep.DeletedAt IS NULL
LEFT JOIN [Parametrizacion].[DimensionEvaluacionDocente] dim WITH (NOLOCK)
    ON dim.Id = ep.IdDimensionEvaluacionDocente AND dim.DeletedAt IS NULL
LEFT JOIN [Academico].[EncuestaPreguntaRespuesta] epr WITH (NOLOCK)
    ON epr.Id = ru.IdEncuestaPreguntaRespuesta AND epr.DeletedAt IS NULL
LEFT JOIN [Parametrizacion].[TipoRespuestaEncuesta] tre_epr WITH (NOLOCK)
    ON tre_epr.Id = epr.IdTipoRespuestaEncuesta AND tre_epr.DeletedAt IS NULL
LEFT JOIN [Parametrizacion].[TipoRespuestaEncuesta] tre_er WITH (NOLOCK)
    ON tre_er.Id = ru.IdRespuesta AND tre_er.DeletedAt IS NULL
LEFT JOIN [Academico].[Docente] d_eval WITH (NOLOCK)
    ON d_eval.IdUsuario = ru.IdUsuario AND d_eval.DeletedAt IS NULL
LEFT JOIN [Academico].[Docente] d_par WITH (NOLOCK)
    ON d_par.Id = ru.IdDocenteExterno AND d_par.DeletedAt IS NULL
LEFT JOIN [Parametrizacion].[Seccion] s WITH (NOLOCK)
    ON s.Id = ru.IdSeccionExterno
LEFT JOIN [Parametrizacion].[PlanEstudioDetalle] ped WITH (NOLOCK)
    ON ped.Id = s.IdPlanEstudioDetalle
LEFT JOIN [Parametrizacion].[Curso] cur WITH (NOLOCK)
    ON cur.Id = ped.IdCurso
WHERE ru.IdEncuesta = :id_encuesta
  AND ru.DeletedAt IS NULL
"""


# --------------------------------------------------------------------------
# EXTRACAO
# --------------------------------------------------------------------------

def get_pg_engine():
    return create_engine(CONFIG["PG_CONN_STRING"])


def get_mssql_engine():
    # Timeout de conexión y validación de socket activo (pool_pre_ping)
    return create_engine(
        CONFIG["MSSQL_CONN_STRING"],
        connect_args={"timeout": 60},
        pool_pre_ping=True,
    )


def fetch_planificacion(anho: int, semestre: int) -> pd.DataFrame:
    log.info("Buscando planificación (bio) para anho=%s semestre=%s", anho, semestre)
    engine = get_pg_engine()
    with engine.connect() as conn:
        df = pd.read_sql(
            text(QUERY_PLANIFICACION), conn, params={"anho": anho, "semestre": semestre}
        )
    log.info("Planificación: %s linhas", len(df))
    return df


def fetch_respuestas(id_encuesta: int) -> pd.DataFrame:
    log.info("Buscando respuestas (Academico) para IdEncuesta=%s", id_encuesta)
    engine = get_mssql_engine()
    with engine.connect() as conn:
        # Obtenemos el rango de IDs para descargar en bloques si supera el umbral
        q_rango = text(
            "SELECT MIN(Id), MAX(Id) FROM Academico.RespuestaUsuario WITH (NOLOCK) WHERE IdEncuesta = :id_encuesta"
        )
        min_id, max_id = conn.execute(q_rango, {"id_encuesta": id_encuesta}).fetchone()

        if min_id is None or max_id is None:
            log.info("No se encontraron respuestas para IdEncuesta=%s", id_encuesta)
            return pd.DataFrame()

        paso = 100000
        # Si el rango es pequeño, se descarga directamente en una sola petición
        if max_id - min_id < paso:
            df = pd.read_sql(
                text(QUERY_RESPUESTAS), conn, params={"id_encuesta": id_encuesta}
            )
            log.info("Respuestas: %s linhas (descarga directa)", len(df))
            return df

        # Descarga por bloques para evitar saturación y timeouts en el túnel VPN
        chunks = []
        log.info(
            "Descargando respuestas masivas en bloques de %s IDs (rango %s a %s)...",
            paso, min_id, max_id,
        )
        for start_id in range(min_id, max_id + paso, paso):
            end_id = start_id + paso
            df_chunk = pd.read_sql(
                text(QUERY_RESPUESTAS_RANGO),
                conn,
                params={"id_encuesta": id_encuesta, "min_id": start_id, "max_id": end_id},
            )
            if not df_chunk.empty:
                chunks.append(df_chunk)

        if not chunks:
            return pd.DataFrame()

        df = pd.concat(chunks, ignore_index=True)

    log.info("Respuestas consolidadas: %s linhas", len(df))
    return df


def fetch_respuestas_abiertas(id_encuesta: int) -> pd.DataFrame:
    """Obtiene las respuestas libres (preguntas abiertas) registradas en
    Academico.RespuestaAbiertaUsuario + Academico.PreguntaAbiertaEncuesta."""
    log.info("Buscando respuestas abiertas (Academico) para IdEncuesta=%s", id_encuesta)
    engine = get_mssql_engine()
    with engine.connect() as conn:
        df = pd.read_sql(
            text(QUERY_RESPUESTAS_ABIERTAS), conn, params={"id_encuesta": id_encuesta}
        )
    log.info("Respuestas abiertas: %s linhas", len(df))
    return df


def fetch_respuestas_pares(id_encuesta: int) -> pd.DataFrame:
    """Obtiene las respuestas de Coevaluación entre Docentes Pares (EV3 / IdEncuesta=4)
    con enriquecimiento directo de evaluador, par evaluado, materia, sección,
    dimensión, criterio y puntaje (escala 1..4)."""
    log.info("Buscando respuestas de coevaluación de pares (EV3) para IdEncuesta=%s", id_encuesta)
    engine = get_mssql_engine()
    with engine.connect() as conn:
        df = pd.read_sql(
            text(QUERY_RESPUESTAS_PARES), conn, params={"id_encuesta": id_encuesta}
        )
    log.info("Respuestas coevaluación de pares: %s linhas", len(df))
    return df


def fetch_contacto(anho: int, subperiodo: int) -> pd.DataFrame:
    log.info(
        "Buscando Sistema.Usuario + dbo.Contacto (IdUsuario -> IdAlumnoExterno) "
        "para periodo=%s subperiodo=%s",
        anho, subperiodo,
    )
    engine = get_mssql_engine()
    with engine.connect() as conn:
        df = pd.read_sql(
            text(QUERY_CONTACTO), conn, params={"anho": anho, "subperiodo": subperiodo}
        )
    log.info("Contacto: %s linhas | colunas: %s", len(df), list(df.columns))
    return df


def derivar_parametros_periodo(periodo: str) -> dict:
    """Deriva año/subperiodo/semestre_bio a partir de un único "periodo" tipo
    "2026.1" o "2026.2" — así el resto del sistema (config de admin, cron)
    solo necesita pedir/guardar ese único valor.

    - anho: parte entera antes del punto (ej. 2026). Se pasa tal cual a
      QUERY_PLANIFICACION (bio) y a QUERY_CONTACTO (pl.periodo, ERP).
    - subperiodo: parte entera después del punto (1 o 2). Se pasa tal cual a
      QUERY_CONTACTO (pl.subperiodo, ERP) y es el valor "de negocio" que se
      usa en cualquier otro lugar del sistema.
    - semestre_bio: el "semestre_id" que espera la planificación en bio
      (QUERY_PLANIFICACION, parámetro :semestre) — tiene un offset fijo de
      +1 respecto al subperiodo (subperiodo 1 -> 2, subperiodo 2 -> 3), una
      particularidad conocida de cómo bio numera los semestres, distinta del
      resto del sistema (confirmado por el usuario).
    """
    anho_str, sep, sub_str = periodo.partition(".")
    if not sep or not anho_str.isdigit() or not sub_str.isdigit():
        raise ValueError(f"Periodo inválido: {periodo!r}. Formato esperado: 'AAAA.S' (ej. '2026.1').")

    anho = int(anho_str)
    subperiodo = int(sub_str)
    if subperiodo not in (1, 2):
        raise ValueError(f"Subperiodo inválido en {periodo!r}: {subperiodo}. Debe ser 1 o 2.")

    return {"anho": anho, "subperiodo": subperiodo, "semestre_bio": subperiodo + 1}


def fetch_encuesta_metadata(id_encuesta: int) -> pd.DataFrame:
    """Busca nome, vigencia (FechaDesde/FechaHasta) e sede da encuesta em
    Academico.Encuesta + Parametrizacion.Sede (mesma VPN/base que
    RespuestaUsuario). Retorna 1 única linha."""
    log.info("Buscando metadados da encuesta (Nombre/Vigencia/Sede) para IdEncuesta=%s", id_encuesta)
    engine = get_mssql_engine()
    with engine.connect() as conn:
        df = pd.read_sql(
            text(QUERY_ENCUESTA), conn, params={"id_encuesta": id_encuesta}
        )
    if df.empty:
        log.warning(
            "Nenhuma encuesta ativa (DeletedAt IS NULL) encontrada para IdEncuesta=%s "
            "em Academico.Encuesta. nombre_encuesta/vigencia/sede ficarão vazios.",
            id_encuesta,
        )
    return df


def fetch_estructura_encuesta(id_encuesta: int) -> pd.DataFrame:
    """Estrutura da encuesta no grão de pregunta (=criterio), com indicador
    e dimensão de cada uma. Só a EV1 (opinião do estudante) tem esse
    mapeamento preenchido; pras demais encuestas volta vazio/sem indicador."""
    log.info(
        "Buscando estrutura da encuesta (pregunta->indicador/dimensão) para IdEncuesta=%s",
        id_encuesta,
    )
    engine = get_mssql_engine()
    with engine.connect() as conn:
        df = pd.read_sql(
            text(QUERY_ESTRUCTURA_ENCUESTA), conn, params={"id_encuesta": id_encuesta}
        )
    log.info("Estrutura da encuesta: %s preguntas", len(df))
    return df


def fetch_escala_encuesta(id_encuesta: int) -> pd.DataFrame:
    """Escala de resposta da encuesta (IdRespuesta -> Puntaje 1..5).
    Puntaje NULL = opção não numérica (Si/No/Tal vez)."""
    log.info(
        "Buscando escala de resposta (IdRespuesta->Puntaje) para IdEncuesta=%s",
        id_encuesta,
    )
    engine = get_mssql_engine()
    with engine.connect() as conn:
        df = pd.read_sql(
            text(QUERY_ESCALA_ENCUESTA), conn, params={"id_encuesta": id_encuesta}
        )
    log.info("Escala de resposta: %s opções", len(df))
    return df


def _formatar_vigencia(fecha_desde, fecha_hasta) -> str:
    """Formata o par (FechaDesde, FechaHasta) como "dd/mm/aaaa - dd/mm/aaaa".
    Retorna string vazia se alguma das datas vier nula/ausente."""
    if pd.isna(fecha_desde) or pd.isna(fecha_hasta):
        return ""
    desde = pd.to_datetime(fecha_desde).strftime("%d/%m/%Y")
    hasta = pd.to_datetime(fecha_hasta).strftime("%d/%m/%Y")
    return f"{desde} - {hasta}"


def _extraer_metadatos_encuesta(df_encuesta: pd.DataFrame) -> dict:
    """Extrae nombre_encuesta / vigencia / sede / semestres_habilitados de
    la única fila esperada en df_encuesta. Devuelve strings vacíos si
    df_encuesta llegó vacío (encuesta no encontrada o soft-deletada)."""
    if df_encuesta.empty:
        return {"nombre_encuesta": "", "vigencia": "", "sede": "", "semestres_habilitados": ""}
    fila = df_encuesta.iloc[0]
    return {
        "nombre_encuesta": fila.get("NombreEncuesta", "") or "",
        "vigencia": _formatar_vigencia(fila.get("FechaDesde"), fila.get("FechaHasta")),
        "sede": fila.get("Sede", "") or "",
        "semestres_habilitados": fila.get("SemestresHabilitados", "") or "",
    }



def _normalizar_columnas(df: pd.DataFrame, esperadas: list) -> pd.DataFrame:
    """Renomeia as colunas de df para o nome 'canônico' esperado, comparando
    sem diferenciar maiúsculas/minúsculas e ignorando espaços nas pontas.
    Evita quebrar por diferenças de case/whitespace vindas do driver SQL.
    Lança um erro claro (com as colunas reais) se alguma não for encontrada.
    """
    mapa_atual = {c.strip().lower(): c for c in df.columns}
    renomear = {}
    faltando = []
    for nome in esperadas:
        chave = nome.strip().lower()
        if chave in mapa_atual:
            renomear[mapa_atual[chave]] = nome
        else:
            faltando.append(nome)
    if faltando:
        raise KeyError(
            f"As colunas esperadas {faltando} não foram encontradas. "
            f"Colunas realmente retornadas pelo SQL: {list(df.columns)}. "
            f"Confira o nome exato da(s) coluna(s) em dbo.Contacto/Sistema.Usuario "
            f"e ajuste QUERY_CONTACTO se necessário."
        )
    return df.rename(columns=renomear)


def enriquecer_respuestas_con_alumno_externo(
    df_resp: pd.DataFrame, df_contacto: pd.DataFrame
) -> pd.DataFrame:
    """Substitui/completa RespuestaUsuario.IdAlumnoExterno (que vem nulo)
    pelo IdAlumnoExterno real, obtido via:
    IdUsuario -> Sistema.Usuario.Id -> dbo.Contacto.IdUser -> Contacto.IdAlumnoExterno
    (o merge em si é feito por IdUsuario, já que df_contacto já vem com o
    join Usuario+Contacto pronto, feito em fetch_contacto())."""
    df_contacto = _normalizar_columnas(df_contacto, ["IdUsuario", "IdAlumnoExterno"])
    df_resp = _normalizar_columnas(df_resp, ["IdUsuario"])

    df = df_resp.drop(columns=["IdAlumnoExterno"], errors="ignore").merge(
        df_contacto[["IdUsuario", "IdAlumnoExterno"]].drop_duplicates("IdUsuario"),
        on="IdUsuario",
        how="left",
    )
    faltantes = df["IdAlumnoExterno"].isna().sum()
    if faltantes:
        log.warning(
            "%s respuestas ficaram sem IdAlumnoExterno após o merge com Contacto "
            "(IdUsuario não encontrado em Sistema.Usuario/dbo.Contacto).",
            faltantes,
        )
    return df


def filtrar_planificacion_por_contacto(
    df_plan: pd.DataFrame,
    df_contacto: pd.DataFrame,
    df_resp: pd.DataFrame = None,
    df_resp_abiertas: pd.DataFrame = None,
) -> pd.DataFrame:
    """Restringe df_plan (planificación/bio) a los alumnos que:
      1) Aparecen activos en QUERY_CONTACTO (id_syseduca == system_id), O
      2) Poseen respuestas registradas en la encuesta (df_resp o df_resp_abiertas),
         para garantizar que todo alumno que haya respondido aparezca siempre en
         las métricas independientemente de cambios posteriores de estado.
    Además, si un alumno con respuestas en df_resp tiene pares (IdAlumnoExterno,
    PlanificacionId) que no figuraban en df_plan, incorpora dichas asignaciones
    para que queden contabilizadas en el avance."""
    df_contacto = _normalizar_columnas(df_contacto, ["id_syseduca"])
    ids_contacto = set(df_contacto["id_syseduca"].dropna().astype("int64"))

    ids_con_respuestas = set()
    if df_resp is not None and not df_resp.empty and "IdAlumnoExterno" in df_resp.columns:
        ids_con_respuestas |= set(
            pd.to_numeric(df_resp["IdAlumnoExterno"], errors="coerce").dropna().astype("int64")
        )
    if (
        df_resp_abiertas is not None
        and not df_resp_abiertas.empty
        and "IdAlumnoExterno" in df_resp_abiertas.columns
    ):
        ids_con_respuestas |= set(
            pd.to_numeric(df_resp_abiertas["IdAlumnoExterno"], errors="coerce").dropna().astype("int64")
        )

    ids_permitidos = ids_contacto | ids_con_respuestas

    df = df_plan.copy()
    df["system_id"] = df["system_id"].astype("int64")
    df["planificacion_id"] = df["planificacion_id"].astype("int64")
    df_filtrado = df[df["system_id"].isin(ids_permitidos)].copy()

    # Garantizar que todo alumno con respuestas cerradas en df_resp figure en df_plan
    if df_resp is not None and not df_resp.empty and "IdAlumnoExterno" in df_resp.columns:
        r_val = df_resp.dropna(subset=["IdAlumnoExterno", "PlanificacionId"]).copy()
        if not r_val.empty:
            r_val["system_id"] = r_val["IdAlumnoExterno"].astype("int64")
            r_val["planificacion_id"] = r_val["PlanificacionId"].astype("int64")
            pares_existentes = set(zip(df_filtrado["system_id"], df_filtrado["planificacion_id"]))
            mask_faltantes = [
                (sid, pid) not in pares_existentes
                for sid, pid in zip(r_val["system_id"], r_val["planificacion_id"])
            ]
            r_falt = r_val[mask_faltantes].drop_duplicates(
                subset=["system_id", "planificacion_id", "GrupoNombre", "DocenteNombre"]
            )
            if not r_falt.empty:
                mapa_nombres = {}
                if "alumno" in df.columns:
                    mapa_nombres.update(
                        df.dropna(subset=["system_id", "alumno"])
                        .drop_duplicates("system_id")
                        .set_index("system_id")["alumno"]
                        .to_dict()
                    )
                if "AlumnoNombre" in df_contacto.columns and "IdAlumnoExterno" in df_contacto.columns:
                    c_nom = df_contacto.dropna(subset=["IdAlumnoExterno", "AlumnoNombre"]).copy()
                    c_nom["IdAlumnoExterno"] = pd.to_numeric(c_nom["IdAlumnoExterno"], errors="coerce")
                    c_nom = c_nom.dropna(subset=["IdAlumnoExterno"])
                    c_nom["IdAlumnoExterno"] = c_nom["IdAlumnoExterno"].astype("int64")
                    c_nom = c_nom[c_nom["AlumnoNombre"].astype(str).str.strip() != ""]
                    for sid_c, nom_c in zip(c_nom["IdAlumnoExterno"], c_nom["AlumnoNombre"]):
                        if sid_c not in mapa_nombres:
                            mapa_nombres[sid_c] = str(nom_c).strip()

                anho_val = df["anho"].iloc[0] if not df.empty and "anho" in df.columns else 2026
                periodo_val = df["periodo"].iloc[0] if not df.empty and "periodo" in df.columns else "2026-1"

                # Mapas canónicos de Biometría para evitar duplicar nombres con coma del ERP (ej. 230 vs 217)
                mapa_doc_bio = (
                    df.dropna(subset=["docente_id", "docente"])
                    .drop_duplicates("docente_id")
                    .set_index("docente_id")["docente"]
                    .to_dict()
                )
                mapa_asig_bio = (
                    df.dropna(subset=["course_id", "asignatura"])
                    .drop_duplicates("course_id")
                    .set_index("course_id")["asignatura"]
                    .to_dict()
                )
                mapa_sec_bio = (
                    df.dropna(subset=["seccion_id_bio", "seccion"])
                    .drop_duplicates("seccion_id_bio")
                    .set_index("seccion_id_bio")["seccion"]
                    .to_dict()
                )
                mapa_grp_bio = (
                    df.dropna(subset=["grupo_id", "grupo"])
                    .drop_duplicates("grupo_id")
                    .set_index("grupo_id")["grupo"]
                    .to_dict()
                )

                ids_doc_falt = pd.to_numeric(r_falt.get("IdDocenteExterno"), errors="coerce").fillna(-1).astype(int).values
                noms_doc_erp = r_falt.get("DocenteNombre", pd.Series(dtype=str)).fillna("(sin nombre)").astype(str).values
                ids_asig_falt = pd.to_numeric(r_falt.get("IdAsignaturaExterno"), errors="coerce").fillna(-1).astype(int).values
                noms_asig_erp = r_falt.get("AsignaturaNombre", pd.Series(dtype=str)).fillna("—").astype(str).values
                ids_sec_falt = pd.to_numeric(r_falt.get("IdSeccionExterno"), errors="coerce").fillna(-1).astype(int).values
                noms_sec_erp = r_falt.get("SeccionNombre", pd.Series(dtype=str)).fillna("—").astype(str).values
                ids_grp_falt = pd.to_numeric(r_falt.get("IdGrupoExterno"), errors="coerce").fillna(-1).astype(int).values
                noms_grp_erp = r_falt.get("GrupoNombre", pd.Series(dtype=str)).fillna("—").astype(str).values

                filas_extra = pd.DataFrame(
                    {
                        "attendee_id": -1,
                        "system_id": r_falt["system_id"].values,
                        "alumno": [
                            mapa_nombres.get(sid, f"Alumno {sid}") for sid in r_falt["system_id"].values
                        ],
                        "grupo_id": ids_grp_falt,
                        "grupo": [mapa_grp_bio.get(gid, gnom) for gid, gnom in zip(ids_grp_falt, noms_grp_erp)],
                        "docente": [mapa_doc_bio.get(did, dnom) for did, dnom in zip(ids_doc_falt, noms_doc_erp)],
                        "docente_id": ids_doc_falt,
                        "anho": anho_val,
                        "periodo": periodo_val,
                        "asignatura": [mapa_asig_bio.get(cid, anom) for cid, anom in zip(ids_asig_falt, noms_asig_erp)],
                        "course_id": ids_asig_falt,
                        "seccion": [mapa_sec_bio.get(sid_b, snom) for sid_b, snom in zip(ids_sec_falt, noms_sec_erp)],
                        "seccion_id_bio": ids_sec_falt,
                        "semestre_id_bio": 2,
                        "planificacion_id": r_falt["planificacion_id"].values,
                    }
                )
                df_filtrado = pd.concat([df_filtrado, filas_extra], ignore_index=True)

    return df_filtrado.reset_index(drop=True)


# --------------------------------------------------------------------------
# INDICADORES
# --------------------------------------------------------------------------

def _completado_pairs(df_resp: pd.DataFrame) -> pd.DataFrame:
    """Pares únicos (PlanificacionId, IdAlumnoExterno) que já têm ao menos
    uma resposta registrada. Uma linha por pregunta respondida vira 1 par
    após o drop_duplicates."""
    df = df_resp.dropna(subset=["PlanificacionId", "IdAlumnoExterno"]).copy()
    df["PlanificacionId"] = df["PlanificacionId"].astype("int64")
    df["IdAlumnoExterno"] = df["IdAlumnoExterno"].astype("int64")
    return df[["PlanificacionId", "IdAlumnoExterno"]].drop_duplicates()


def _marcar_respondio(df_plan: pd.DataFrame, df_resp: pd.DataFrame, join_key: str) -> pd.DataFrame:
    """Retorna uma cópia de df_plan com uma coluna booleana `respondio`,
    indicando se aquele par (aluno x planificación/materia) já respondeu.

    join_key = "planificacion_id" (recomendado): casa por
        df_plan.planificacion_id + df_plan.system_id
        ==
        df_resp.PlanificacionId + df_resp.IdAlumnoExterno
    Isso é seguro porque planificacion_id representa a inscrição do aluno
    naquela materia/sección/grupo específica.

    join_key = "system_id" (fallback, menos preciso): só verifica se o aluno
    respondeu QUALQUER coisa na encuesta, sem garantir que foi para essa
    materia específica. Útil só se PlanificacionId não vier preenchido.
    """
    plan = df_plan.copy()
    plan["system_id"] = plan["system_id"].astype("int64")
    plan["planificacion_id"] = plan["planificacion_id"].astype("int64")

    if join_key == "planificacion_id":
        pares = _completado_pairs(df_resp)
        merged = plan.merge(
            pares,
            left_on=["planificacion_id", "system_id"],
            right_on=["PlanificacionId", "IdAlumnoExterno"],
            how="left",
            indicator=True,
        )
        plan["respondio"] = (merged["_merge"] == "both").values
    else:
        alumnos_que_respondieron = set(
            df_resp["IdAlumnoExterno"].dropna().astype("int64")
        )
        plan["respondio"] = plan["system_id"].isin(alumnos_que_respondieron)

    return plan


def indicador_avance_por_materia_seccion_grupo(
    df_plan: pd.DataFrame, df_resp: pd.DataFrame, join_key: str = "planificacion_id"
) -> pd.DataFrame:
    """% de encuestas completadas respecto al total esperado, quebrado por
    materia + sección + grupo + docente (docente incluído porque cada
    grupo tem um professor responsável). Incluye docente_id en la deduplicación
    para preservar los 217 docentes consolidados (incluyendo co-docencia en el mismo grupo)."""

    plan = _marcar_respondio(df_plan, df_resp, join_key)
    plan = plan.drop_duplicates(subset=["system_id", "planificacion_id", "grupo", "docente_id"])

    group_cols = ["asignatura", "seccion", "grupo", "docente", "docente_id"]
    esperado = (
        plan.groupby(group_cols)["system_id"].nunique().reset_index(name="alumnos_esperados")
    )
    respondido = (
        plan[plan["respondio"]]
        .groupby(group_cols)["system_id"]
        .nunique()
        .reset_index(name="alumnos_que_respondieron")
    )

    out = esperado.merge(respondido, on=group_cols, how="left").rename(
        columns={"asignatura": "materia"}
    )
    out["alumnos_que_respondieron"] = out["alumnos_que_respondieron"].fillna(0).astype(int)
    out["porcentaje_avance"] = (
        out["alumnos_que_respondieron"] / out["alumnos_esperados"].replace(0, pd.NA) * 100
    ).round(2)
    return out.sort_values(["materia", "seccion", "grupo"])


def indicador_avance_por_alumno(
    df_plan: pd.DataFrame, df_resp: pd.DataFrame, join_key: str = "planificacion_id"
) -> pd.DataFrame:
    """Grano de alumno individual: 1 línea por (alumno x materia/sección/
    grupo x docente, es decir, por planificación), con el booleano `respondio`. Inclui `docente`/`docente_id` para permitir visualizar também os docentes, não só os alumnos.

    Es la base que permite hacer un distinct real de alumnos en cualquier
    nivel de agregación (materia, sección, grupo) en el dashboard, en vez
    de depender de sumas de conteos ya agregados por docente. Se dedupica
    por (system_id, planificacion_id, grupo) — e NÃO só (system_id,
    planificacion_id) — porque um mesmo planificacion_id é compartilhado
    entre a Teórica e todos os subgrupos prácticos (G1, G2, G3, G1-MO,
    G1-MS, etc). Deduplicar só por (system_id, planificacion_id) descartava
    silenciosamente os outros grupos do aluno, mantendo só o primeiro que
    aparecia no CSV (normalmente "Teórica"). Incluir "grupo" na chave
    remove apenas a duplicata real (mesmo aluno + mesma planificación +
    mesmo grupo, com mais de um docente cadastrado)."""

    plan = _marcar_respondio(df_plan, df_resp, join_key)

    out = (
        plan.drop_duplicates(subset=["system_id", "planificacion_id", "grupo"])[
            [
                "system_id",
                "alumno",
                "asignatura",
                "seccion",
                "grupo",
                "docente",
                "docente_id",
                "planificacion_id",
                "respondio",
            ]
        ]
        .rename(columns={"asignatura": "materia"})
        .sort_values(["materia", "seccion", "grupo", "alumno"])
        .reset_index(drop=True)
    )
    return out


def indicador_avance_general(
    df_plan: pd.DataFrame, df_resp: pd.DataFrame, join_key: str = "planificacion_id"
) -> pd.DataFrame:
    """Resumo único considerando todas as materias/secciones/grupos juntos.
    Retorna 1 linha só, com três visões:
      - encuestas_esperadas/respondidas: conta pares (aluno x planificación),
        ou seja, cada materia que o aluno precisa responder conta 1x.
      - alumnos_unicos_*_al_menos_una: conta DISTINCT de alunos (system_id)
        que já responderam AO MENOS UMA de suas materias pendentes.
      - alumnos_unicos_*_todas: conta DISTINCT de alunos que já responderam
        TODAS as materias/planificaciones que tinham pendentes (nenhuma
        ficou sem responder).
    """

    plan = _marcar_respondio(df_plan, df_resp, join_key)

    # garante 1 linha por par (aluno x planificación), mesmo que df_plan
    # tenha vindo com linhas duplicadas do banco (ex: mais de um horário
    # pro mesmo grupo, que a query nao conseguiu colapsar com DISTINCT)
    pares = plan.drop_duplicates(subset=["system_id", "planificacion_id"])

    encuestas_esperadas = len(pares)
    encuestas_respondidas = int(pares["respondio"].sum())

    alumnos_unicos_esperados = pares["system_id"].nunique()
    alumnos_unicos_que_respondieron = pares.loc[pares["respondio"], "system_id"].nunique()

    # Por alumno: True só se TODAS as suas planificaciones pendentes tiverem
    # respondio == True (um alumno com 1 única pendencia sem responder já
    # não entra aqui, mesmo respondendo todas as demais).
    respondio_todas_por_alumno = pares.groupby("system_id")["respondio"].all()
    alumnos_unicos_que_respondieron_todas = int(respondio_todas_por_alumno.sum())

    porcentaje = (
        round(encuestas_respondidas / encuestas_esperadas * 100, 2)
        if encuestas_esperadas
        else None
    )
    porcentaje_alumnos = (
        round(alumnos_unicos_que_respondieron / alumnos_unicos_esperados * 100, 2)
        if alumnos_unicos_esperados
        else None
    )
    porcentaje_alumnos_todas = (
        round(alumnos_unicos_que_respondieron_todas / alumnos_unicos_esperados * 100, 2)
        if alumnos_unicos_esperados
        else None
    )

    return pd.DataFrame(
        [
            {
                "encuestas_esperadas": encuestas_esperadas,
                "encuestas_respondidas": encuestas_respondidas,
                "encuestas_pendientes": encuestas_esperadas - encuestas_respondidas,
                "porcentaje_avance_encuestas": porcentaje,
                "alumnos_unicos_esperados": alumnos_unicos_esperados,
                "alumnos_unicos_que_respondieron_al_menos_una": alumnos_unicos_que_respondieron,
                "porcentaje_avance_alumnos": porcentaje_alumnos,
                "alumnos_unicos_que_respondieron_todas": alumnos_unicos_que_respondieron_todas,
                "porcentaje_avance_alumnos_todas": porcentaje_alumnos_todas,
            }
        ]
    )


# --------------------------------------------------------------------------
# INDICADORES - AUTOEVALUACIÓN DO DOCENTE (encuesta tipo 2)
# --------------------------------------------------------------------------
# Mesma planificación (df_plan) do fluxo alumno->docente, mas aqui quem
# "deveria responder" e quem "respondeu" é o DOCENTE, não o alumno: cada
# docente precisa autoavaliar cada (materia x sección x grupo) em que está
# alocado (mesma granularidade usada em indicador_avance_por_materia_seccion_grupo,
# só que sem agregar).
#
# Diferenças-chave em relação ao fluxo alumno (_marcar_respondio /
# indicador_avance_por_alumno):
#   - Não se aplica filtrar_planificacion_por_contacto: a obrigação do
#     docente de se autoavaliar não depende de quantos alunos ativos ele
#     tem matriculados.
#   - NÃO usa PlanificacionId: confirmado em produção (encuesta id=5,
#     respuestas_docente_raw_5.csv, 2691 linhas) que essa coluna vem 100%
#     nula em RespuestaUsuario para autoevaluación docente.
#   - NÃO usa IdDocenteExterno/IdGrupoExterno/IdAsignaturaExterno/
#     IdSeccionExterno tampouco: essa era a suposição anterior (que esses
#     IDs "externos" da Academico corresponderiam a docente_id/grupo_id/
#     course_id/seccion_id_bio da planificación no bio), mas confirmado
#     contra os dados reais que é FALSA — 0% de overlap nos 4 campos entre
#     df_plan e df_resp. A causa raiz: QUERY_PLANIFICACION usa
#     `p2.teacher_id AS docente_id`, que é o PK interno do attendee na bio
#     (não um id externo sincronizado, diferente de `a3.system_id` usado
#     pro alumno) — grupo_id/course_id/seccion_id_bio são PKs internos do
#     bio da mesma forma. Sem acesso ao schema do bio pra confirmar se
#     existe uma coluna de id externo equivalente pro docente, o join usado
#     aqui é por NOME normalizado (docente + materia + sección + grupo),
#     usando as colunas *Nombre que já vêm em RespuestaUsuario. Validado
#     contra os dados reais: sección e grupo batem 100% após normalizar
#     (maiúsculas, sem acento, espaços colapsados); materia precisa também
#     normalizar variantes de traço (ex: "GINECO–OBSTETRICIA I" vs
#     "GINECO - OBSTETRICIA I"); docente às vezes vem truncado em
#     DocenteNombre (só um subconjunto dos nomes/apellidos completos da
#     planificación) — ver _resolver_docente_truncado.

def _normalizar_texto(series: pd.Series) -> pd.Series:
    """Normaliza texto para cruce entre bases (bio x Académico): mayúsculas,
    sin tildes, sin comas, variantes de guion (– — -) unificadas y espacios colapsados."""
    s = series.astype(str).str.strip().str.upper()
    s = s.apply(
        lambda x: "".join(
            c for c in unicodedata.normalize("NFD", x) if unicodedata.category(c) != "Mn"
        )
    )
    s = s.str.replace(",", " ", regex=False)
    s = s.str.replace(r"[‐-―]", "-", regex=True)
    s = s.str.replace(r"\s*-\s*", "-", regex=True)
    s = s.str.replace(r"\s+", " ", regex=True).str.strip()
    return s


def _resolver_docente_truncado(nombres_resp: pd.Series, nombres_plan: pd.Series) -> dict:
    """Resuelve diferencias de formato o truncamiento entre RespuestaUsuario.DocenteNombre
    (ej. 'APELLIDOS, NOMBRES' o nombre truncado) y el nombre en planificación ('NOMBRES APELLIDOS')
    mediante comparación de conjuntos de tokens."""
    plan_unicos = [(p, set(p.replace(",", " ").split())) for p in nombres_plan.dropna().unique()]
    plan_set = set(nombres_plan.dropna().unique())
    mapa = {}
    for nombre in nombres_resp.dropna().unique():
        if nombre in plan_set:
            continue
        toks = set(nombre.replace(",", " ").split())
        if not toks:
            continue
        exactos = [p for p, ptoks in plan_unicos if toks == ptoks]
        if len(exactos) == 1:
            mapa[nombre] = exactos[0]
            continue
        candidatos = [p for p, ptoks in plan_unicos if toks <= ptoks or ptoks <= toks]
        if len(candidatos) == 1:
            mapa[nombre] = candidatos[0]
    return mapa


def _completado_pairs_docente(df_resp: pd.DataFrame, mapa_docente: dict) -> pd.DataFrame:
    """Pares únicos (docente, materia, sección, grupo — nomes normalizados)
    que já têm ao menos uma resposta registrada (autoevaluación do
    docente), incluyendo la cantidad de criterios respondidos (sobre 13).

    Grupo entra na chave porque um mesmo docente/materia/sección é
    compartilhado entre a Teórica e os grupos prácticos — sem o grupo na
    chave, responder a autoevaluación de UM desses grupos marcaria
    incorretamente TODOS os grupos daquele docente como respondidos."""
    df = df_resp.copy()
    df["docente_n"] = _normalizar_texto(df["DocenteNombre"]).replace(mapa_docente)
    df["asignatura_n"] = _normalizar_texto(df["AsignaturaNombre"])
    df["seccion_n"] = _normalizar_texto(df["SeccionNombre"])
    df["grupo_n"] = _normalizar_texto(df["GrupoNombre"])
    cols = ["docente_n", "asignatura_n", "seccion_n", "grupo_n"]
    df_val = df.dropna(subset=cols).copy()
    if df_val.empty:
        out = pd.DataFrame(columns=cols + ["criterios_respondidos"])
        return out
    if "IdPregunta" in df_val.columns:
        out = (
            df_val.groupby(cols, as_index=False)["IdPregunta"]
            .nunique()
            .rename(columns={"IdPregunta": "criterios_respondidos"})
        )
        out["criterios_respondidos"] = out["criterios_respondidos"].clip(lower=1, upper=13).astype(int)
    else:
        out = df_val[cols].drop_duplicates().copy()
        out["criterios_respondidos"] = 13
    return out


def _marcar_respondio_docente(df_plan: pd.DataFrame, df_resp: pd.DataFrame) -> pd.DataFrame:
    """Análogo a _marcar_respondio, mas a nível docente (autoevaluación):
    liga por nome normalizado (docente, materia, sección, grupo) em vez de
    planificacion_id/IDs externos (ver comentário da seção acima sobre por
    que nenhum dos dois pode ser usado aqui)."""
    plan = df_plan.copy()
    plan["docente_n"] = _normalizar_texto(plan["docente"])
    plan["asignatura_n"] = _normalizar_texto(plan["asignatura"])
    plan["seccion_n"] = _normalizar_texto(plan["seccion"])
    plan["grupo_n"] = _normalizar_texto(plan["grupo"])

    mapa_docente = _resolver_docente_truncado(
        _normalizar_texto(df_resp["DocenteNombre"]), plan["docente_n"]
    )
    pares = _completado_pairs_docente(df_resp, mapa_docente)

    merge_cols = ["docente_n", "asignatura_n", "seccion_n", "grupo_n"]
    merged = plan.merge(pares, on=merge_cols, how="left", indicator=True)
    criterios = merged["criterios_respondidos"].fillna(0).astype(int)
    plan["criterios_respondidos"] = criterios.values
    plan["respondio"] = (merged["_merge"] == "both").values
    plan["estado_ev2"] = [
        "Completada" if c >= 13 else ("En proceso" if c > 0 else "Pendiente")
        for c in plan["criterios_respondidos"]
    ]
    return plan


def indicador_avance_por_docente(df_plan: pd.DataFrame, df_resp: pd.DataFrame) -> pd.DataFrame:
    """Grano de docente individual (autoevaluación): 1 línea por (docente x
    materia/sección/grupo, es decir, por planificación x grupo), con el
    booleano `respondio`, `criterios_respondidos` (sobre 13) y `estado_ev2`.
    Dedup por (docente_id, planificacion_id, grupo) pelo mesmo motivo de
    indicador_avance_por_alumno: um planificacion_id é compartilhado entre
    grupos teóricos e prácticos, e um docente pode estar alocado em mais de
    um desses grupos."""

    plan = _marcar_respondio_docente(df_plan, df_resp)

    out = (
        plan.drop_duplicates(subset=["docente_id", "planificacion_id", "grupo"])[
            [
                "docente_id",
                "docente",
                "asignatura",
                "seccion",
                "grupo",
                "planificacion_id",
                "respondio",
                "criterios_respondidos",
                "estado_ev2",
            ]
        ]
        .rename(columns={"asignatura": "materia"})
        .sort_values(["materia", "seccion", "grupo", "docente"])
        .reset_index(drop=True)
    )
    return out


def indicador_avance_general_docente(df_plan: pd.DataFrame, df_resp: pd.DataFrame) -> pd.DataFrame:
    """Resumo único (autoevaluación docente), análogo a
    indicador_avance_general mas no grão de docente:
      - encuestas_esperadas/respondidas: conta pares (docente x
        planificación x grupo).
      - docentes_unicos_*_al_menos_una: conta DISTINCT de docentes que já
        autoavaliaram AO MENOS UMA de suas materias/secciones/grupos.
      - docentes_unicos_*_todas: conta DISTINCT de docentes que já
        autoavaliaram TODAS as suas materias/secciones/grupos pendentes.
    """

    plan = _marcar_respondio_docente(df_plan, df_resp)
    pares = plan.drop_duplicates(subset=["docente_id", "planificacion_id", "grupo"])

    encuestas_esperadas = len(pares)
    encuestas_respondidas = int((pares["estado_ev2"] == "Completada").sum()) if "estado_ev2" in pares.columns else int(pares["respondio"].sum())
    encuestas_en_proceso = int((pares["estado_ev2"] == "En proceso").sum()) if "estado_ev2" in pares.columns else 0
    encuestas_pendientes = max(encuestas_esperadas - encuestas_respondidas - encuestas_en_proceso, 0)

    docentes_unicos_esperados = pares["docente_id"].nunique()
    docentes_unicos_que_respondieron = pares.loc[pares["respondio"], "docente_id"].nunique()

    respondio_todas_por_docente = pares.groupby("docente_id")["respondio"].all()
    docentes_unicos_que_respondieron_todas = int(respondio_todas_por_docente.sum())

    porcentaje = (
        round(encuestas_respondidas / encuestas_esperadas * 100, 2)
        if encuestas_esperadas
        else None
    )
    porcentaje_docentes = (
        round(docentes_unicos_que_respondieron / docentes_unicos_esperados * 100, 2)
        if docentes_unicos_esperados
        else None
    )
    porcentaje_docentes_todas = (
        round(docentes_unicos_que_respondieron_todas / docentes_unicos_esperados * 100, 2)
        if docentes_unicos_esperados
        else None
    )

    return pd.DataFrame(
        [
            {
                "encuestas_esperadas": encuestas_esperadas,
                "encuestas_respondidas": encuestas_respondidas,
                "encuestas_en_proceso": encuestas_en_proceso,
                "encuestas_pendientes": encuestas_pendientes,
                "porcentaje_avance_encuestas": porcentaje,
                "docentes_unicos_esperados": docentes_unicos_esperados,
                "docentes_unicos_que_respondieron_al_menos_una": docentes_unicos_que_respondieron,
                "porcentaje_avance_docentes": porcentaje_docentes,
                "docentes_unicos_que_respondieron_todas": docentes_unicos_que_respondieron_todas,
                "porcentaje_avance_docentes_todas": porcentaje_docentes_todas,
            }
        ]
    )


# --------------------------------------------------------------------------
# INDICADORES - COEVALUACIÓN ENTRE DOCENTES PARES (EV3 / encuesta tipo 5)
# --------------------------------------------------------------------------
# En la Coevaluación entre Docentes Pares (EV3):
#   1. El universo esperado nace de la planificación académica (df_plan):
#      para cada (planificacion_id, materia, seccion) que posee n >= 2 docentes
#      distintos (docente_id), cada docente debe evaluar a los demás (n - 1)
#      colegas que comparten esa misma materia y sección (evaluador_id != evaluado_id),
#      generando n * (n - 1) evaluaciones entre pares esperadas por sección.
#   2. Además, para cada (docente_id, planificacion_id) se conserva la lista de
#      grupos que dicta el docente en esa sección (ej. "Teórica", "G1", "Teórica / G1").
#   3. Las respuestas reales en Academico.RespuestaUsuario (QUERY_RESPUESTAS_PARES)
#      identifican:
#        - Evaluador: EvaluadorIdExterno (Id_Externo en Academico.Docente == docente_id en Biometría)
#          o EvaluadorNombre_ERP normalizado.
#        - Par Evaluado: EvaluadoIdExterno (Id_Externo en Academico.Docente == docente_id en Biometría)
#          o EvaluadoNombre_ERP normalizado.
#        - Materia y Sección: AsignaturaNombre_ERP y SeccionNombre_ERP normalizados.
#        - Escala de rúbrica 1..4 (Nivel 4 = Destacado, Nivel 3 = Competente,
#          Nivel 2 = Básico, Nivel 1 = Insuficiente) sobre 13 criterios organizados
#          en 4 dimensiones pedagógicas.

INDICADOR_GENERAL_PARES = "avance_general_pares"
INDICADOR_DETALLE_PARES = "avance_por_par_docente"
INDICADOR_CRITERIO_PARES = "resultado_pares_por_criterio"
INDICADOR_DIMENSION_PARES = "resultado_pares_por_dimension"


def _descriptor_puntaje_ev3(promedio) -> str:
    """Descriptor cualitativo en escala 1.00 a 4.00 para EV3 (Coevaluación de Pares)."""
    if promedio is None or pd.isna(promedio):
        return "Sin datos"
    val = float(promedio)
    if val >= 3.60:
        return "Destacado"
    if val >= 3.00:
        return "Competente"
    if val >= 2.50:
        return "En desarrollo"
    return "Prioritario"


def _construir_universo_pares_plan(df_plan: pd.DataFrame) -> pd.DataFrame:
    """Construye el universo esperado de pares (evaluador -> evaluado) por
    (planificacion_id, materia, seccion) donde existen n >= 2 docentes distintos."""
    columnas_base = [
        "planificacion_id",
        "materia",
        "seccion",
        "grupo_evaluador",
        "grupo_evaluado",
        "grupo",
        "evaluador_id",
        "evaluador",
        "evaluado_id",
        "evaluado",
        "n_docentes_seccion",
        "pares_esperados_seccion",
    ]
    if df_plan is None or df_plan.empty:
        return pd.DataFrame(columns=columnas_base)

    plan = df_plan.copy()
    plan["docente_id"] = pd.to_numeric(plan["docente_id"], errors="coerce")
    plan["planificacion_id"] = pd.to_numeric(plan["planificacion_id"], errors="coerce")
    plan = plan.dropna(subset=["docente_id", "planificacion_id", "asignatura", "seccion"]).copy()
    plan["docente_id"] = plan["docente_id"].astype("int64")
    plan["planificacion_id"] = plan["planificacion_id"].astype("int64")
    plan["materia"] = plan["asignatura"].astype(str).str.strip()
    plan["seccion"] = plan["seccion"].astype(str).str.strip()
    plan["docente"] = plan["docente"].astype(str).str.strip()
    plan["grupo"] = plan.get("grupo", pd.Series(dtype=str)).fillna("Teórica").astype(str).str.strip()

    # Agrupar por (planificacion_id, materia, seccion, docente_id) para consolidar grupos del docente en esa sección
    doc_sec = (
        plan.groupby(["planificacion_id", "materia", "seccion", "docente_id"], as_index=False)
        .agg(
            docente=("docente", "first"),
            grupos_lista=("grupo", lambda s: " / ".join(sorted(set(str(x).strip() for x in s if str(x).strip())))),
        )
    )

    # Contar docentes únicos por (planificacion_id, materia, seccion)
    conteo_sec = (
        doc_sec.groupby(["planificacion_id", "materia", "seccion"], as_index=False)["docente_id"]
        .nunique()
        .rename(columns={"docente_id": "n_docentes_seccion"})
    )
    sec_pares = conteo_sec[conteo_sec["n_docentes_seccion"] >= 2].copy()
    if sec_pares.empty:
        return pd.DataFrame(columns=columnas_base)

    sec_pares["pares_esperados_seccion"] = sec_pares["n_docentes_seccion"] * (sec_pares["n_docentes_seccion"] - 1)
    doc_sec_val = doc_sec.merge(sec_pares, on=["planificacion_id", "materia", "seccion"], how="inner")

    # Producto cartesiano por sección: evaluador x evaluado con evaluador_id != evaluado_id
    evaluadores = doc_sec_val.rename(
        columns={
            "docente_id": "evaluador_id",
            "docente": "evaluador",
            "grupos_lista": "grupo_evaluador",
        }
    )
    evaluados = doc_sec_val[
        ["planificacion_id", "materia", "seccion", "docente_id", "docente", "grupos_lista"]
    ].rename(
        columns={
            "docente_id": "evaluado_id",
            "docente": "evaluado",
            "grupos_lista": "grupo_evaluado",
        }
    )

    pares = evaluadores.merge(evaluados, on=["planificacion_id", "materia", "seccion"], how="inner")
    pares = pares[pares["evaluador_id"] != pares["evaluado_id"]].copy()
    pares["grupo"] = pares["grupo_evaluado"].where(
        pares["grupo_evaluado"].astype(str).str.strip() != "", pares["grupo_evaluador"]
    )

    return (
        pares[columnas_base]
        .sort_values(["materia", "seccion", "evaluador", "evaluado"])
        .reset_index(drop=True)
    )


def _normalizar_respuestas_pares(df_plan: pd.DataFrame, df_resp: pd.DataFrame) -> pd.DataFrame:
    """Normaliza las respuestas de QUERY_RESPUESTAS_PARES y alinea nombres e IDs
    de evaluador, par evaluado, materia y sección con el catálogo canónico de Biometría."""
    if df_resp is None or df_resp.empty:
        return pd.DataFrame()

    r = df_resp.copy()
    r["IdPregunta"] = pd.to_numeric(r.get("IdPregunta"), errors="coerce")
    r["IdDimensionEvaluacionDocente"] = pd.to_numeric(r.get("IdDimensionEvaluacionDocente"), errors="coerce")
    r["Puntaje"] = pd.to_numeric(r.get("Puntaje"), errors="coerce")
    r["EvaluadorIdExterno"] = pd.to_numeric(r.get("EvaluadorIdExterno"), errors="coerce")
    r["EvaluadoIdExterno"] = pd.to_numeric(r.get("EvaluadoIdExterno"), errors="coerce")

    # Mapas canónicos desde Biometría (df_plan)
    mapa_id_a_nombre = {}
    mapa_norm_a_id = {}
    mapa_norm_a_nombre = {}
    nombres_plan_norm = pd.Series(dtype=str)
    if df_plan is not None and not df_plan.empty:
        p_doc = df_plan[["docente_id", "docente"]].dropna().drop_duplicates("docente_id").copy()
        p_doc["docente_id"] = pd.to_numeric(p_doc["docente_id"], errors="coerce")
        p_doc = p_doc.dropna(subset=["docente_id"])
        p_doc["docente_id"] = p_doc["docente_id"].astype("int64")
        p_doc["docente_n"] = _normalizar_texto(p_doc["docente"])
        mapa_id_a_nombre = p_doc.set_index("docente_id")["docente"].to_dict()
        mapa_norm_a_id = p_doc.drop_duplicates("docente_n").set_index("docente_n")["docente_id"].to_dict()
        mapa_norm_a_nombre = p_doc.drop_duplicates("docente_n").set_index("docente_n")["docente"].to_dict()
        nombres_plan_norm = p_doc["docente_n"]

    r["evaluador_erp_n"] = _normalizar_texto(r.get("EvaluadorNombre_ERP", pd.Series(dtype=str)).fillna(""))
    r["evaluado_erp_n"] = _normalizar_texto(r.get("EvaluadoNombre_ERP", pd.Series(dtype=str)).fillna(""))

    if not nombres_plan_norm.empty:
        mapa_trunc_eval = _resolver_docente_truncado(r["evaluador_erp_n"], nombres_plan_norm)
        mapa_trunc_par = _resolver_docente_truncado(r["evaluado_erp_n"], nombres_plan_norm)
        r["evaluador_erp_n"] = r["evaluador_erp_n"].replace(mapa_trunc_eval)
        r["evaluado_erp_n"] = r["evaluado_erp_n"].replace(mapa_trunc_par)

    # Resolver evaluador_id y evaluador canónico
    eval_ids = []
    eval_noms = []
    for id_ext, nom_n, nom_raw in zip(
        r["EvaluadorIdExterno"],
        r["evaluador_erp_n"],
        r.get("EvaluadorNombre_ERP", pd.Series(dtype=str)).fillna("(sin nombre)"),
    ):
        if pd.notna(id_ext) and int(id_ext) in mapa_id_a_nombre:
            eid = int(id_ext)
            eval_ids.append(eid)
            eval_noms.append(mapa_id_a_nombre[eid])
        elif nom_n in mapa_norm_a_id:
            eid = int(mapa_norm_a_id[nom_n])
            eval_ids.append(eid)
            eval_noms.append(mapa_norm_a_nombre[nom_n])
        elif pd.notna(id_ext):
            eval_ids.append(int(id_ext))
            eval_noms.append(str(nom_raw).strip() or f"Docente {int(id_ext)}")
        else:
            eval_ids.append(-1)
            eval_noms.append(str(nom_raw).strip() or "(sin nombre)")

    r["evaluador_id"] = eval_ids
    r["evaluador"] = eval_noms

    # Resolver evaluado_id y evaluado canónico
    par_ids = []
    par_noms = []
    for id_ext, nom_n, nom_raw in zip(
        r["EvaluadoIdExterno"],
        r["evaluado_erp_n"],
        r.get("EvaluadoNombre_ERP", pd.Series(dtype=str)).fillna("(sin nombre)"),
    ):
        if pd.notna(id_ext) and int(id_ext) in mapa_id_a_nombre:
            pid = int(id_ext)
            par_ids.append(pid)
            par_noms.append(mapa_id_a_nombre[pid])
        elif nom_n in mapa_norm_a_id:
            pid = int(mapa_norm_a_id[nom_n])
            par_ids.append(pid)
            par_noms.append(mapa_norm_a_nombre[nom_n])
        elif pd.notna(id_ext):
            par_ids.append(int(id_ext))
            par_noms.append(str(nom_raw).strip() or f"Docente {int(id_ext)}")
        else:
            par_ids.append(-1)
            par_noms.append(str(nom_raw).strip() or "(sin nombre)")

    r["evaluado_id"] = par_ids
    r["evaluado"] = par_noms

    # Normalizar materia y sección contra Biometría
    mapa_asig_norm = {}
    if df_plan is not None and not df_plan.empty and "asignatura" in df_plan.columns:
        p_asig = df_plan[["asignatura"]].dropna().drop_duplicates().copy()
        p_asig["asig_n"] = _normalizar_texto(p_asig["asignatura"])
        mapa_asig_norm = p_asig.drop_duplicates("asig_n").set_index("asig_n")["asignatura"].to_dict()

    r["materia_raw"] = r.get("AsignaturaNombre_ERP", pd.Series(dtype=str)).fillna("—").astype(str).str.strip()
    r["materia_n"] = _normalizar_texto(r["materia_raw"])
    r["materia"] = [mapa_asig_norm.get(mn, mr) for mn, mr in zip(r["materia_n"], r["materia_raw"])]
    r["materia_n"] = _normalizar_texto(r["materia"])

    r["seccion"] = r.get("SeccionNombre_ERP", pd.Series(dtype=str)).fillna("—").astype(str).str.strip()
    r["seccion_n"] = _normalizar_texto(r["seccion"])

    r["orden_criterio"] = r.get("PreguntaTexto", pd.Series(dtype=str)).map(_parse_orden)
    r["orden_dimension"] = r.get("DimensionNombre", pd.Series(dtype=str)).map(_parse_orden)
    return r


def indicador_avance_por_par_docente(df_plan: pd.DataFrame, df_resp: pd.DataFrame) -> pd.DataFrame:
    """Grano de par docente individual (evaluador -> evaluado en materia + sección):
    1 fila por par docente esperado o registrado, con estado_ev3 ('Completada',
    'En proceso', 'Pendiente'), criterios_respondidos (sobre 13), puntaje_promedio (1..4)
    y promedios por dimensión (promedio_dim_1..4)."""
    universo = _construir_universo_pares_plan(df_plan)
    universo["materia_n"] = _normalizar_texto(universo["materia"]) if not universo.empty else pd.Series(dtype=str)
    universo["seccion_n"] = _normalizar_texto(universo["seccion"]) if not universo.empty else pd.Series(dtype=str)

    r = _normalizar_respuestas_pares(df_plan, df_resp)

    if not r.empty:
        # Mapear orden_dimension a 1..4
        dims_unicas = (
            r[["IdDimensionEvaluacionDocente", "DimensionNombre", "orden_dimension"]]
            .dropna(subset=["IdDimensionEvaluacionDocente"])
            .drop_duplicates("IdDimensionEvaluacionDocente")
            .sort_values(["orden_dimension", "IdDimensionEvaluacionDocente"])
        )
        mapa_dim_idx = {
            int(row["IdDimensionEvaluacionDocente"]): idx + 1
            for idx, (_, row) in enumerate(dims_unicas.iterrows())
        }
        r["dim_num"] = r["IdDimensionEvaluacionDocente"].map(
            lambda x: mapa_dim_idx.get(int(x), 0) if pd.notna(x) else 0
        )

        gcols_resp = ["evaluador_id", "evaluador", "evaluado_id", "evaluado", "materia_n", "seccion_n"]
        resumen_pares = (
            r.groupby(gcols_resp, as_index=False)
            .agg(
                materia_erp=("materia", "first"),
                seccion_erp=("seccion", "first"),
                criterios_respondidos=("IdPregunta", "nunique"),
                puntaje_promedio=("Puntaje", "mean"),
            )
        )
        resumen_pares["criterios_respondidos"] = (
            resumen_pares["criterios_respondidos"].clip(lower=1, upper=13).astype(int)
        )
        resumen_pares["puntaje_promedio"] = resumen_pares["puntaje_promedio"].round(2)

        # Promedio por dimensión 1..4 para cada par
        r_dim = (
            r[r["dim_num"].isin([1, 2, 3, 4])]
            .groupby(["evaluador_id", "evaluado_id", "materia_n", "seccion_n", "dim_num"], as_index=False)["Puntaje"]
            .mean()
        )
        if not r_dim.empty:
            piv_dim = r_dim.pivot_table(
                index=["evaluador_id", "evaluado_id", "materia_n", "seccion_n"],
                columns="dim_num",
                values="Puntaje",
            ).round(2)
            piv_dim.columns = [f"promedio_dim_{int(c)}" for c in piv_dim.columns]
            piv_dim = piv_dim.reset_index()
            resumen_pares = resumen_pares.merge(
                piv_dim, on=["evaluador_id", "evaluado_id", "materia_n", "seccion_n"], how="left"
            )
        for d_idx in (1, 2, 3, 4):
            col_d = f"promedio_dim_{d_idx}"
            if col_d not in resumen_pares.columns:
                resumen_pares[col_d] = pd.NA
    else:
        resumen_pares = pd.DataFrame(
            columns=[
                "evaluador_id", "evaluador", "evaluado_id", "evaluado",
                "materia_n", "seccion_n", "materia_erp", "seccion_erp",
                "criterios_respondidos", "puntaje_promedio",
                "promedio_dim_1", "promedio_dim_2", "promedio_dim_3", "promedio_dim_4",
            ]
        )

    # Cruzar universo esperado con pares respondidos
    merge_keys = ["evaluador_id", "evaluado_id", "materia_n", "seccion_n"]
    if not universo.empty:
        merged = universo.merge(
            resumen_pares[
                merge_keys + [
                    "criterios_respondidos", "puntaje_promedio",
                    "promedio_dim_1", "promedio_dim_2", "promedio_dim_3", "promedio_dim_4",
                ]
            ],
            on=merge_keys,
            how="left",
        )
        # Verificar si existen respuestas en ERP de pares que no estaban en el cruce exacto de universo
        if not resumen_pares.empty:
            claves_univ = set(zip(universo["evaluador_id"], universo["evaluado_id"], universo["materia_n"], universo["seccion_n"]))
            faltantes_erp = resumen_pares[
                [
                    (ev_id, pr_id, mn, sn) not in claves_univ
                    for ev_id, pr_id, mn, sn in zip(
                        resumen_pares["evaluador_id"],
                        resumen_pares["evaluado_id"],
                        resumen_pares["materia_n"],
                        resumen_pares["seccion_n"],
                    )
                ]
            ].copy()
            if not faltantes_erp.empty:
                extras = pd.DataFrame(
                    {
                        "planificacion_id": -1,
                        "materia": faltantes_erp["materia_erp"].values,
                        "seccion": faltantes_erp["seccion_erp"].values,
                        "grupo_evaluador": "Teórica",
                        "grupo_evaluado": "Teórica",
                        "grupo": "Teórica",
                        "evaluador_id": faltantes_erp["evaluador_id"].values,
                        "evaluador": faltantes_erp["evaluador"].values,
                        "evaluado_id": faltantes_erp["evaluado_id"].values,
                        "evaluado": faltantes_erp["evaluado"].values,
                        "n_docentes_seccion": 2,
                        "pares_esperados_seccion": 2,
                        "materia_n": faltantes_erp["materia_n"].values,
                        "seccion_n": faltantes_erp["seccion_n"].values,
                        "criterios_respondidos": faltantes_erp["criterios_respondidos"].values,
                        "puntaje_promedio": faltantes_erp["puntaje_promedio"].values,
                        "promedio_dim_1": faltantes_erp["promedio_dim_1"].values,
                        "promedio_dim_2": faltantes_erp["promedio_dim_2"].values,
                        "promedio_dim_3": faltantes_erp["promedio_dim_3"].values,
                        "promedio_dim_4": faltantes_erp["promedio_dim_4"].values,
                    }
                )
                merged = pd.concat([merged, extras], ignore_index=True)
    else:
        merged = resumen_pares.rename(columns={"materia_erp": "materia", "seccion_erp": "seccion"}).copy()
        merged["planificacion_id"] = -1
        merged["grupo_evaluador"] = "Teórica"
        merged["grupo_evaluado"] = "Teórica"
        merged["grupo"] = "Teórica"
        merged["n_docentes_seccion"] = 2
        merged["pares_esperados_seccion"] = 2

    merged["criterios_respondidos"] = merged["criterios_respondidos"].fillna(0).astype(int)
    merged["respondio"] = merged["criterios_respondidos"] > 0
    merged["estado_ev3"] = [
        "Completada" if c >= 13 else ("En proceso" if c > 0 else "Pendiente")
        for c in merged["criterios_respondidos"]
    ]

    # Columnas alias para compatibilidad transversal con filtros de docente/materia/sección/grupo
    merged["docente"] = merged["evaluado"]
    merged["docente_id"] = merged["evaluado_id"]

    columnas_salida = [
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
    for c in columnas_salida:
        if c not in merged.columns:
            merged[c] = pd.NA

    return (
        merged[columnas_salida]
        .sort_values(["materia", "seccion", "evaluador", "evaluado"])
        .reset_index(drop=True)
    )


def indicador_avance_general_pares(df_pares: pd.DataFrame, df_plan: pd.DataFrame = None) -> pd.DataFrame:
    """Resumen ejecutivo único (1 fila) de Coevaluación entre Docentes Pares (EV3)."""
    total_docentes_plan = (
        int(pd.to_numeric(df_plan["docente_id"], errors="coerce").dropna().nunique())
        if df_plan is not None and not df_plan.empty and "docente_id" in df_plan.columns
        else 0
    )
    if df_pares is None or df_pares.empty:
        return pd.DataFrame(
            [
                {
                    "pares_esperados": 0,
                    "pares_completados": 0,
                    "pares_en_proceso": 0,
                    "pares_pendientes": 0,
                    "porcentaje_avance_pares": 0.0,
                    "docentes_total_plan": total_docentes_plan,
                    "docentes_en_secciones_pares": 0,
                    "docentes_evaluadores_activos": 0,
                    "docentes_evaluadores_completos": 0,
                    "porcentaje_avance_evaluadores": 0.0,
                    "docentes_evaluados_con_respuesta": 0,
                    "porcentaje_cobertura_evaluados": 0.0,
                    "secciones_con_pares": 0,
                    "materias_con_pares": 0,
                    "promedio_general_ev3": None,
                }
            ]
        )

    pares_esperados = len(df_pares)
    pares_completados = int((df_pares["estado_ev3"] == "Completada").sum())
    pares_en_proceso = int((df_pares["estado_ev3"] == "En proceso").sum())
    pares_pendientes = max(pares_esperados - pares_completados - pares_en_proceso, 0)
    pct_pares = round(pares_completados / pares_esperados * 100, 2) if pares_esperados else 0.0

    docentes_pares_ids = set(df_pares["evaluador_id"].dropna().unique()) | set(df_pares["evaluado_id"].dropna().unique())
    docentes_en_secciones_pares = len(docentes_pares_ids)

    resp_mask = df_pares["respondio"] == True
    docentes_evaluadores_activos = int(df_pares.loc[resp_mask, "evaluador_id"].nunique())
    eval_todos = df_pares.groupby("evaluador_id")["estado_ev3"].apply(lambda s: (s == "Completada").all())
    docentes_evaluadores_completos = int(eval_todos.sum()) if not eval_todos.empty else 0
    pct_evaluadores = (
        round(docentes_evaluadores_activos / docentes_en_secciones_pares * 100, 2)
        if docentes_en_secciones_pares
        else 0.0
    )

    docentes_evaluados_con_respuesta = int(df_pares.loc[resp_mask, "evaluado_id"].nunique())
    pct_evaluados = (
        round(docentes_evaluados_con_respuesta / docentes_en_secciones_pares * 100, 2)
        if docentes_en_secciones_pares
        else 0.0
    )

    secciones_con_pares = int(df_pares[["materia", "seccion"]].drop_duplicates().shape[0])
    materias_con_pares = int(df_pares["materia"].nunique())

    prom_vals = pd.to_numeric(df_pares.loc[resp_mask, "puntaje_promedio"], errors="coerce").dropna()
    promedio_general_ev3 = round(float(prom_vals.mean()), 2) if not prom_vals.empty else None

    return pd.DataFrame(
        [
            {
                "pares_esperados": pares_esperados,
                "pares_completados": pares_completados,
                "pares_en_proceso": pares_en_proceso,
                "pares_pendientes": pares_pendientes,
                "porcentaje_avance_pares": pct_pares,
                "docentes_total_plan": total_docentes_plan or docentes_en_secciones_pares,
                "docentes_en_secciones_pares": docentes_en_secciones_pares,
                "docentes_evaluadores_activos": docentes_evaluadores_activos,
                "docentes_evaluadores_completos": docentes_evaluadores_completos,
                "porcentaje_avance_evaluadores": pct_evaluadores,
                "docentes_evaluados_con_respuesta": docentes_evaluados_con_respuesta,
                "porcentaje_cobertura_evaluados": pct_evaluados,
                "secciones_con_pares": secciones_con_pares,
                "materias_con_pares": materias_con_pares,
                "promedio_general_ev3": promedio_general_ev3,
            }
        ]
    )


def indicador_resultado_pares_por_criterio(df_plan: pd.DataFrame, df_resp: pd.DataFrame) -> pd.DataFrame:
    """Resultados de EV3 desglosados por par evaluado y criterio (13 criterios en escala 1..4).
    Permite filtrar dinámicamente en el dashboard por Docente, Materia, Sección y Grupo,
    conservando la distribución de niveles 1..4 (Insuficiente, Básico, Competente, Destacado)."""
    columnas = [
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
    r = _normalizar_respuestas_pares(df_plan, df_resp)
    if r.empty:
        return pd.DataFrame(columns=columnas)

    r = r[r["Puntaje"].notna()].copy()
    if r.empty:
        return pd.DataFrame(columns=columnas)

    r["puntaje"] = r["Puntaje"].round().astype(int).clip(lower=1, upper=4)

    # Enriquecer con grupo desde universo de planificación cuando esté disponible
    universo = _construir_universo_pares_plan(df_plan)
    if not universo.empty:
        universo["materia_n"] = _normalizar_texto(universo["materia"])
        universo["seccion_n"] = _normalizar_texto(universo["seccion"])
        mapa_grp = (
            universo[["evaluador_id", "evaluado_id", "materia_n", "seccion_n", "grupo"]]
            .drop_duplicates(["evaluador_id", "evaluado_id", "materia_n", "seccion_n"])
        )
        r = r.merge(mapa_grp, on=["evaluador_id", "evaluado_id", "materia_n", "seccion_n"], how="left")
        r["grupo"] = r["grupo"].fillna("Teórica")
    else:
        r["grupo"] = "Teórica"

    r["id_dimension"] = r["IdDimensionEvaluacionDocente"].fillna(-1).astype(int)
    r["dimension_nombre"] = r.get("DimensionNombre", pd.Series(dtype=str)).fillna("Dimensión").astype(str).str.strip()
    r["id_criterio"] = r["IdPregunta"].fillna(-1).astype(int)
    r["criterio_nombre"] = r.get("PreguntaTexto", pd.Series(dtype=str)).fillna("Criterio").astype(str).str.strip()
    r["orden"] = r["orden_criterio"].fillna(9999).astype(int)
    r["nivel_respuesta"] = r["puntaje"].map(
        {4: "Destacado (4)", 3: "Competente (3)", 2: "Básico (2)", 1: "Insuficiente (1)"}
    )
    r["docente_id"] = r["evaluado_id"]
    r["docente"] = r["evaluado"]

    return (
        r[columnas]
        .sort_values(["orden_dimension", "orden", "materia", "seccion", "evaluado"])
        .reset_index(drop=True)
    )


def indicador_resultado_pares_por_dimension(df_crit_pares: pd.DataFrame) -> pd.DataFrame:
    """Resumen consolidado de EV3 por las 4 dimensiones pedagógicas (escala 1..4)."""
    columnas = [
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
    if df_crit_pares is None or df_crit_pares.empty:
        return pd.DataFrame(columns=columnas)

    d = df_crit_pares.copy()
    d["puntaje"] = pd.to_numeric(d["puntaje"], errors="coerce")
    d = d.dropna(subset=["puntaje"]).copy()
    if d.empty:
        return pd.DataFrame(columns=columnas)

    d["puntaje_int"] = d["puntaje"].round().astype(int)
    # Método A: promedio de promedios de sus criterios
    crit_agg = (
        d.groupby(["id_dimension", "dimension_nombre", "orden_dimension", "id_criterio"], as_index=False)
        .agg(promedio_crit=("puntaje", "mean"))
    )
    dim_prom = (
        crit_agg.groupby(["id_dimension", "dimension_nombre", "orden_dimension"], as_index=False)
        .agg(
            promedio=("promedio_crit", "mean"),
            n_criterios=("id_criterio", "nunique"),
        )
    )

    # Distribución plana 1..4 por dimensión
    dist_rows = []
    for (id_dim, dim_nom, ord_dim), grp in d.groupby(["id_dimension", "dimension_nombre", "orden_dimension"]):
        n_tot = len(grp)
        d1 = int((grp["puntaje_int"] == 1).sum())
        d2 = int((grp["puntaje_int"] == 2).sum())
        d3 = int((grp["puntaje_int"] == 3).sum())
        d4 = int((grp["puntaje_int"] == 4).sum())
        dist_rows.append(
            {
                "id_dimension": id_dim,
                "dist_1": d1,
                "dist_2": d2,
                "dist_3": d3,
                "dist_4": d4,
                "n_respuestas": n_tot,
                "pct_favorable": round((d3 + d4) / n_tot * 100, 2) if n_tot else 0.0,
                "pct_basico": round(d2 / n_tot * 100, 2) if n_tot else 0.0,
                "pct_insuficiente": round(d1 / n_tot * 100, 2) if n_tot else 0.0,
            }
        )
    df_dist = pd.DataFrame(dist_rows)
    out = dim_prom.merge(df_dist, on="id_dimension", how="left").rename(columns={"orden_dimension": "orden"})
    out["promedio"] = out["promedio"].round(2)
    out["descriptor"] = out["promedio"].map(_descriptor_puntaje_ev3)
    prom_gen = round(float(out["promedio"].mean()), 2) if not out.empty else None
    out["delta_vs_general"] = (out["promedio"] - prom_gen).round(2) if prom_gen is not None else pd.NA

    return out[columnas].sort_values("orden").reset_index(drop=True)



# --------------------------------------------------------------------------
# INDICADORES - RESULTADOS (EV1: opinião do estudante, puntajes 1..5)
# --------------------------------------------------------------------------
# Diferente dos indicadores de AVANCE (participação), aqui interessa QUÊ foi
# respondido, não SE foi respondido. Fonte: RespuestaUsuario (1 linha por
# alumno x planificación x pregunta) + estrutura (pregunta->criterio->
# indicador->dimensão) + escala (IdRespuesta->puntaje 1..5).
#
# Consolidação = MÉTODO A ("promedio de promedios"), a pedido:
#   criterio  = promédio simples das respostas desse criterio
#   indicador = promédio dos promédios dos seus criterios
#   dimensão  = promédio dos promédios dos seus indicadores
#   general   = promédio dos promédios das dimensões
# Cada criterio/indicador/dimensão pesa igual no nível de cima,
# independentemente de quantas respostas ou sub-itens tem. Os Peso de
# EncuestaPregunta são ignorados (escala Likert 1..5 sem ponderar).
#
# pct_favorable (4-5) / pct_neutral (3) / pct_desfavorable (1-2) e dist_1..5
# SÃO sobre o total plano de respostas válidas — é uma distribuição, não um
# promédio. Por isso "pct_favorable" não tem que "fechar" com "promedio".
#
# Anonimato: nenhum destes indicadores leva system_id / nome de alumno. O
# grão mínimo exposto é o docente (que é justamente o avaliado).

INDICADOR_RESULTADO_GENERAL = "resultado_general"
INDICADOR_RESULTADO_DIMENSION = "resultado_por_dimension"
INDICADOR_RESULTADO_INDICADOR = "resultado_por_indicador"
INDICADOR_RESULTADO_CRITERIO = "resultado_por_criterio"
INDICADOR_RESULTADO_DOCENTE = "resultado_por_docente"
INDICADOR_RESPUESTAS_LIBRES = "respuestas_libres"

_RE_ORDEN = re.compile(r"\d+")


def _parse_orden(texto) -> int:
    """Ordem de exibição a partir do número no início do texto:
    "1. El docente..." -> 1 ; "10. Percepción..." -> 10 ;
    "Dimensión 4: ..." -> 4. Sem número -> 9999 (vai pro fim)."""
    if texto is None or (isinstance(texto, float) and pd.isna(texto)):
        return 9999
    m = _RE_ORDEN.search(str(texto))
    return int(m.group()) if m else 9999


# Descriptores por defecto sobre el promedio (escala 1..5). Son
# ilustrativos: los umbrales reales deberían ser parametrizables en el
# dashboard; acá se estampa un valor de referencia para el export.
def _descriptor_puntaje(promedio) -> str:
    if promedio is None or pd.isna(promedio):
        return None
    if promedio >= 4.30:
        return "Fortaleza"
    if promedio >= 4.00:
        return "Adecuado"
    if promedio >= 3.50:
        return "Seguimiento"
    return "Oportunidad"


def _enriquecer_respuestas_con_puntaje(
    df_resp: pd.DataFrame, df_estructura: pd.DataFrame, df_escala: pd.DataFrame
) -> pd.DataFrame:
    """1 linha por resposta VÁLIDA (com puntaje 1..5), já com
    criterio/indicador/dimensão e o docente/materia/sección/grupo a que a
    resposta se refere (colunas *Nombre que já vêm em RespuestaUsuario).
    Respostas sem puntaje (opção Si/No/Tal vez) são descartadas."""
    d = _normalizar_columnas(df_resp.copy(), ["IdPregunta", "IdRespuesta"])
    d["IdPregunta"] = pd.to_numeric(d["IdPregunta"], errors="coerce")
    d["IdRespuesta"] = pd.to_numeric(d["IdRespuesta"], errors="coerce")

    est = df_estructura.copy()
    est["id_criterio"] = pd.to_numeric(est["id_criterio"], errors="coerce")
    for col in ("id_indicador", "id_dimension"):
        est[col] = pd.to_numeric(est[col], errors="coerce").astype("Int64")

    esc = df_escala.copy()
    esc["id_respuesta"] = pd.to_numeric(esc["id_respuesta"], errors="coerce")
    esc["puntaje"] = pd.to_numeric(esc["puntaje"], errors="coerce")

    d = d.merge(est, left_on="IdPregunta", right_on="id_criterio", how="inner")
    d = d.merge(
        esc[["id_respuesta", "puntaje"]],
        left_on="IdRespuesta",
        right_on="id_respuesta",
        how="left",
    )

    d["docente"] = d.get("DocenteNombre")
    d["docente_id"] = pd.to_numeric(d.get("IdDocenteExterno"), errors="coerce")
    d["materia"] = d.get("AsignaturaNombre")
    d["seccion"] = d.get("SeccionNombre")
    d["grupo"] = d.get("GrupoNombre")

    n_sin_puntaje = int(d["puntaje"].isna().sum())
    d = d[d["puntaje"].notna()].copy()
    d["puntaje"] = d["puntaje"].round().astype(int)
    d = d[d["puntaje"].between(1, 5)]
    log.info(
        "Resultados EV: %s respuestas con puntaje válido (%s descartadas sin puntaje).",
        len(d), n_sin_puntaje,
    )

    d["orden_criterio"] = d["criterio"].map(_parse_orden)
    d["orden_indicador"] = d["indicador"].map(_parse_orden)
    d["orden_dimension"] = d["dimension"].map(_parse_orden)
    return d


def _agg_puntaje(df: pd.DataFrame, group_cols: list) -> pd.DataFrame:
    """promedio + n + %fav/%neu/%desf sobre las respuestas de cada grupo
    (promedio plano — sólo se usa en el nivel hoja, el criterio)."""
    d = df.copy()
    d["_fav"] = d["puntaje"].isin([4, 5])
    d["_neu"] = d["puntaje"].eq(3)
    d["_desf"] = d["puntaje"].isin([1, 2])
    res = d.groupby(group_cols, as_index=False).agg(
        promedio=("puntaje", "mean"),
        n_respuestas=("puntaje", "size"),
        pct_favorable=("_fav", "mean"),
        pct_neutral=("_neu", "mean"),
        pct_desfavorable=("_desf", "mean"),
    )
    res["promedio"] = res["promedio"].round(2)
    for c in ("pct_favorable", "pct_neutral", "pct_desfavorable"):
        res[c] = (res[c] * 100).round(2)
    return res


# Las columnas con el TEXTO de criterio/indicador/dimensión se exportan como
# `*_nombre` — NO como `criterio`/`indicador`/`dimension` a secas — porque
# `indicador` es el nombre de la columna discriminadora que el pipeline
# estampa en cada fila del CSV/parquet combinado (ver _agregar_metadatos +
# el insert(6, "indicador", ...) en generar_indicadores). Si estos frames
# trajeran una columna `indicador` propia, ese insert reventaría con
# "cannot insert indicador, already exists".
def indicador_resultado_por_criterio(df_enr: pd.DataFrame) -> pd.DataFrame:
    """1 fila por criterio (pregunta): promedio, distribución 1..5 y
    favorable/neutral/desfavorable. Nivel hoja -> promedio plano."""
    gcols = [
        "id_dimension", "dimension", "id_indicador", "indicador",
        "id_criterio", "criterio", "orden_criterio",
    ]
    base = _agg_puntaje(df_enr, gcols).rename(
        columns={
            "orden_criterio": "orden",
            "criterio": "criterio_nombre",
            "indicador": "indicador_nombre",
            "dimension": "dimension_nombre",
        }
    )

    dist = (
        df_enr.groupby("id_criterio")["puntaje"]
        .value_counts()
        .unstack(fill_value=0)
        .reindex(columns=[1, 2, 3, 4, 5], fill_value=0)
    )
    dist.columns = [f"dist_{c}" for c in dist.columns]
    base = base.merge(dist.reset_index(), on="id_criterio", how="left")
    return base.sort_values(["id_dimension", "id_indicador", "orden"]).reset_index(drop=True)


def indicador_resultado_por_indicador(df_crit: pd.DataFrame) -> pd.DataFrame:
    """1 fila por indicador: promedio = media de los promedios de sus
    criterios (método A)."""
    g = df_crit.groupby(
        ["id_dimension", "dimension_nombre", "id_indicador", "indicador_nombre"],
        as_index=False,
    ).agg(
        promedio=("promedio", "mean"),
        pct_favorable=("pct_favorable", "mean"),
        pct_desfavorable=("pct_desfavorable", "mean"),
        n_criterios=("id_criterio", "nunique"),
        n_respuestas=("n_respuestas", "sum"),
    )
    for c in ("promedio", "pct_favorable", "pct_desfavorable"):
        g[c] = g[c].round(2)
    g["orden"] = g["indicador_nombre"].map(_parse_orden)
    g["descriptor"] = g["promedio"].map(_descriptor_puntaje)
    return g.sort_values(["id_dimension", "orden"]).reset_index(drop=True)


def indicador_resultado_por_dimension(df_ind: pd.DataFrame) -> pd.DataFrame:
    """1 fila por dimensión: promedio = media de los promedios de sus
    indicadores (método A). delta_vs_general = promedio de la dimensión
    menos el promedio general (media de las dimensiones)."""
    g = df_ind.groupby(["id_dimension", "dimension_nombre"], as_index=False).agg(
        promedio=("promedio", "mean"),
        pct_favorable=("pct_favorable", "mean"),
        pct_desfavorable=("pct_desfavorable", "mean"),
        n_indicadores=("id_indicador", "nunique"),
        n_respuestas=("n_respuestas", "sum"),
    )
    for c in ("promedio", "pct_favorable", "pct_desfavorable"):
        g[c] = g[c].round(2)
    promedio_general = round(g["promedio"].mean(), 2) if len(g) else None
    g["delta_vs_general"] = (
        (g["promedio"] - promedio_general).round(2) if promedio_general is not None else pd.NA
    )
    g["orden"] = g["dimension_nombre"].map(_parse_orden)
    return g.sort_values("orden").reset_index(drop=True)


def indicador_resultado_general(df_dim: pd.DataFrame, df_enr: pd.DataFrame) -> pd.DataFrame:
    """1 sola fila: promedio general (media de las dimensiones), split
    favorable/neutral/desfavorable y dist_1..5 sobre el total plano de
    respuestas válidas, dimensión mejor / con más oportunidad y conteos."""
    promedio_general = round(df_dim["promedio"].mean(), 2) if len(df_dim) else None
    n = len(df_enr)
    fila = {
        "promedio_general": promedio_general,
        "pct_favorable": round(df_enr["puntaje"].isin([4, 5]).mean() * 100, 2) if n else None,
        "pct_neutral": round(df_enr["puntaje"].eq(3).mean() * 100, 2) if n else None,
        "pct_desfavorable": round(df_enr["puntaje"].isin([1, 2]).mean() * 100, 2) if n else None,
        "n_respuestas_validas": n,
        "n_docentes_evaluados": int(df_enr["docente"].nunique()) if n else 0,
        "n_criterios": int(df_enr["id_criterio"].nunique()) if n else 0,
        "dimension_mejor": df_dim.loc[df_dim["promedio"].idxmax(), "dimension_nombre"] if len(df_dim) else None,
        "dimension_oportunidad": df_dim.loc[df_dim["promedio"].idxmin(), "dimension_nombre"] if len(df_dim) else None,
    }
    for k in (1, 2, 3, 4, 5):
        fila[f"dist_{k}"] = int((df_enr["puntaje"] == k).sum()) if n else 0
    return pd.DataFrame([fila])


def indicador_resultado_por_docente(df_enr: pd.DataFrame) -> pd.DataFrame:
    """1 fila por docente evaluado: promedio consolidado (método A, mismo
    roll-up de 4 niveles pero acotado a las respuestas de ese docente) y el
    promedio por dimensión (promedio_dim_<id>). n_evaluaciones_recibidas =
    pares distintos (alumno x planificación) que evaluaron a ese docente."""
    d = df_enr.copy()
    d["docente"] = d["docente"].fillna("(sin nombre)")
    d["docente_id"] = pd.to_numeric(d["docente_id"], errors="coerce").fillna(-1).astype(int)
    key = ["docente", "docente_id"]

    lvl_crit = d.groupby(key + ["id_dimension", "id_indicador", "id_criterio"], as_index=False)["puntaje"].mean()
    lvl_ind = lvl_crit.groupby(key + ["id_dimension", "id_indicador"], as_index=False)["puntaje"].mean()
    lvl_dim = lvl_ind.groupby(key + ["id_dimension"], as_index=False)["puntaje"].mean()
    lvl_doc = lvl_dim.groupby(key, as_index=False)["puntaje"].mean().rename(columns={"puntaje": "promedio"})
    lvl_doc["promedio"] = lvl_doc["promedio"].round(2)

    dim_piv = lvl_dim.pivot_table(index=key, columns="id_dimension", values="puntaje")
    dim_piv.columns = [f"promedio_dim_{int(c)}" for c in dim_piv.columns]
    dim_piv = dim_piv.round(2).reset_index()

    dedup_cols = key + [c for c in ("IdUsuario", "PlanificacionId") if c in d.columns]
    recibidas = (
        d.drop_duplicates(dedup_cols)
        .groupby(key, as_index=False)
        .size()
        .rename(columns={"size": "n_evaluaciones_recibidas"})
    )
    n_resp = (
        d.groupby(key, as_index=False)
        .size()
        .rename(columns={"size": "n_respuestas_validas"})
    )

    out = (
        lvl_doc.merge(dim_piv, on=key, how="left")
        .merge(recibidas, on=key, how="left")
        .merge(n_resp, on=key, how="left")
    )
    out["descriptor"] = out["promedio"].map(_descriptor_puntaje)
    return out.sort_values("docente").reset_index(drop=True)


def indicador_respuestas_libres(
    df_resp_abiertas: pd.DataFrame, ids_alumnos: set = None
) -> pd.DataFrame:
    """Transforma las filas de Academico.RespuestaAbiertaUsuario en el indicador
    `respuestas_libres` con las columnas esperadas por el portal (materia,
    docente, docente_id, seccion, grupo, pregunta, respuesta).
    Si se indica `ids_alumnos`, filtra previamente por IdAlumnoExterno sin
    exponer jamás el identificador del estudiante en las columnas de salida."""
    columnas_salida = [
        "materia",
        "docente",
        "docente_id",
        "seccion",
        "grupo",
        "pregunta",
        "respuesta",
    ]
    if df_resp_abiertas is None or df_resp_abiertas.empty:
        return pd.DataFrame(columns=columnas_salida)

    d = df_resp_abiertas.copy()
    if ids_alumnos is not None and "IdAlumnoExterno" in d.columns:
        ids_num = pd.to_numeric(d["IdAlumnoExterno"], errors="coerce")
        d = d[ids_num.isin(ids_alumnos)].copy()
        if d.empty:
            return pd.DataFrame(columns=columnas_salida)

    d["materia"] = d.get("AsignaturaNombre", pd.Series(dtype=str)).fillna("—").astype(str).str.strip()
    d["docente"] = d.get("DocenteNombre", pd.Series(dtype=str)).fillna("(sin nombre)").astype(str).str.strip()
    d["docente_id"] = pd.to_numeric(d.get("IdDocenteExterno"), errors="coerce").fillna(-1).astype(int)
    d["seccion"] = d.get("SeccionNombre", pd.Series(dtype=str)).fillna("—").astype(str).str.strip()
    d["grupo"] = d.get("GrupoNombre", pd.Series(dtype=str)).fillna("—").astype(str).str.strip()
    d["pregunta"] = d.get("Pregunta", pd.Series(dtype=str)).fillna("Pregunta abierta").astype(str).str.strip()
    d["respuesta"] = d.get("Respuesta", pd.Series(dtype=str)).fillna("").astype(str).str.strip()

    # Conservar únicamente respuestas no vacías
    d = d[d["respuesta"] != ""].copy()
    if d.empty:
        return pd.DataFrame(columns=columnas_salida)

    d["_orden_pregunta"] = d["pregunta"].map(_parse_orden)
    d = d.sort_values(["materia", "docente", "grupo", "_orden_pregunta"]).reset_index(drop=True)
    return d[columnas_salida]


def generar_indicadores_resultados(
    df_resp: pd.DataFrame, df_estructura: pd.DataFrame, df_escala: pd.DataFrame
) -> dict:
    """Dict {indicador: DataFrame} con los 5 indicadores de RESULTADOS de la
    EV1. Devuelve {} (sin romper) si faltan respuestas, estructura o escala,
    o si el origen no tiene el mapeo pregunta->indicador (p. ej. otra
    encuesta) — en ese caso el pipeline sigue generando sólo el avance."""
    if (
        df_resp is None or df_resp.empty
        or df_estructura is None or df_estructura.empty
        or df_escala is None or df_escala.empty
    ):
        log.warning(
            "Resultados EV: faltan respuestas / estructura / escala — no se generan indicadores resultado_*."
        )
        return {}

    cols_resp = {c.strip().lower() for c in df_resp.columns}
    if not {"idpregunta", "idrespuesta"} <= cols_resp:
        log.warning(
            "Resultados EV: respuestas_raw sin IdPregunta/IdRespuesta — no se generan indicadores resultado_*."
        )
        return {}
    if df_estructura["id_indicador"].notna().sum() == 0:
        log.warning(
            "Resultados EV: la estructura no tiene mapeo pregunta->indicador — no se generan indicadores resultado_*."
        )
        return {}

    df_enr = _enriquecer_respuestas_con_puntaje(df_resp, df_estructura, df_escala)
    if df_enr.empty:
        log.warning(
            "Resultados EV: 0 respuestas con puntaje válido tras el cruce — no se generan indicadores resultado_*."
        )
        return {}

    df_crit = indicador_resultado_por_criterio(df_enr)
    df_ind = indicador_resultado_por_indicador(df_crit)
    df_dim = indicador_resultado_por_dimension(df_ind)
    df_gen = indicador_resultado_general(df_dim, df_enr)
    df_doc = indicador_resultado_por_docente(df_enr)

    return {
        INDICADOR_RESULTADO_GENERAL: df_gen,
        INDICADOR_RESULTADO_DIMENSION: df_dim,
        INDICADOR_RESULTADO_INDICADOR: df_ind,
        INDICADOR_RESULTADO_CRITERIO: df_crit,
        INDICADOR_RESULTADO_DOCENTE: df_doc,
    }


def _agregar_metadatos(
    df: pd.DataFrame,
    sede: str,
    carrera: str,
    periodo: str,
    nombre_encuesta: str,
    vigencia: str,
    semestres_habilitados: str,
) -> pd.DataFrame:
    """Insere as colunas de metadados que não vêm de nenhum banco (sede,
    carrera, nombre_encuesta, vigencia, semestres_habilitados) ou que
    precisam ser "achatadas" pra aparecer em todo indicador (periodo). São
    os mesmos 6 valores repetidos em todas as linhas do df — não são
    calculados, só carimbados."""
    df = df.copy()
    df.insert(0, "sede", sede)
    df.insert(1, "carrera", carrera)
    df.insert(2, "periodo", periodo)
    df.insert(3, "nombre_encuesta", nombre_encuesta)
    df.insert(4, "vigencia", vigencia)
    df.insert(5, "semestres_habilitados", semestres_habilitados)
    return df


def _inferir_periodo(df_plan: pd.DataFrame, anho: int, semestre: int) -> str:
    """O periodo (nome do semestre) já vem da query de planificación
    (coluna `periodo`, ex: "2026-2"). Usa o valor único se existir; caso
    contrário (ex: df_plan vazio) cai no fallback anho-semestre."""
    if "periodo" in df_plan.columns and df_plan["periodo"].notna().any():
        valores = df_plan["periodo"].dropna().unique()
        if len(valores) > 1:
            log.warning(
                "Mais de um valor de 'periodo' encontrado na planificación: %s. "
                "Usando o primeiro.",
                valores,
            )
        return str(valores[0])
    return f"{anho}-{semestre}"


# --------------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------------

def exportar_planificacion(anho: int, semestre: int, output_dir: str = None) -> str:
    """PASSO 1 (rodar conectado na VPN da bio/Postgres).

    Busca só a planificación e salva em CSV. Não toca no SQL Server.

        from generar_indicadores_encuestas import exportar_planificacion
        exportar_planificacion(anho=2026, semestre=2, output_dir="./output")
    """
    output_dir = output_dir or CONFIG["OUTPUT_DIR"]
    os.makedirs(output_dir, exist_ok=True)
    df_plan = fetch_planificacion(anho, semestre)
    path = os.path.join(output_dir, "planificacion_raw.csv")
    df_plan.to_csv(path, index=False, encoding="utf-8-sig")
    log.info("Planificación exportada: %s (%s linhas)", path, len(df_plan))
    return path


def exportar_respuestas(id_encuesta: int, anho: int, subperiodo: int, output_dir: str = None) -> str:
    """PASSO 2 (rodar conectado na VPN do SQL Server / ERP).

    Busca as respuestas + Sistema.Usuario/dbo.Contacto (mesma VPN), corrige
    o IdAlumnoExterno (que vem nulo em RespuestaUsuario) via
    IdUsuario -> Sistema.Usuario.Id -> Contacto.IdUser -> Contacto.IdAlumnoExterno,
    e salva em CSV. Também busca (mesma VPN) e salva os metadados da
    encuesta (nombre, vigencia, sede) via Academico.Encuesta + Parametrizacion.Sede,
    e o próprio Contacto (QUERY_CONTACTO), que define quem deveria responder
    (filtrado por anho/subperiodo — ver derivar_parametros_periodo).

        from generar_indicadores_encuestas import exportar_respuestas
        exportar_respuestas(id_encuesta=3, anho=2026, subperiodo=1, output_dir="./output")
    """
    output_dir = output_dir or CONFIG["OUTPUT_DIR"]
    os.makedirs(output_dir, exist_ok=True)
    df_resp = fetch_respuestas(id_encuesta)
    df_contacto = fetch_contacto(anho, subperiodo)
    df_resp = enriquecer_respuestas_con_alumno_externo(df_resp, df_contacto)
    path = os.path.join(output_dir, "respuestas_raw.csv")
    df_resp.to_csv(path, index=False, encoding="utf-8-sig")
    log.info("Respuestas exportadas: %s (%s linhas)", path, len(df_resp))

    path_contacto = os.path.join(output_dir, "contacto_raw.csv")
    df_contacto.to_csv(path_contacto, index=False, encoding="utf-8-sig")
    log.info("Contacto exportado: %s (%s linhas)", path_contacto, len(df_contacto))

    df_encuesta = fetch_encuesta_metadata(id_encuesta)
    path_encuesta = os.path.join(output_dir, "encuesta_raw.csv")
    df_encuesta.to_csv(path_encuesta, index=False, encoding="utf-8-sig")
    log.info("Metadados da encuesta exportados: %s (%s linhas)", path_encuesta, len(df_encuesta))

    # Estrutura (pregunta->criterio/indicador/dimensão) e escala
    # (IdRespuesta->puntaje) — base dos indicadores de RESULTADOS (EV1).
    # Mesma VPN/base (SQL Server). Pras encuestas sem esse mapeo, os CSVs
    # saem vazios/sem indicador e o pipeline gera só o avance.
    df_estructura = fetch_estructura_encuesta(id_encuesta)
    path_estructura = os.path.join(output_dir, "estructura_encuesta_raw.csv")
    df_estructura.to_csv(path_estructura, index=False, encoding="utf-8-sig")
    log.info("Estrutura da encuesta exportada: %s (%s linhas)", path_estructura, len(df_estructura))

    df_escala = fetch_escala_encuesta(id_encuesta)
    path_escala = os.path.join(output_dir, "escala_encuesta_raw.csv")
    df_escala.to_csv(path_escala, index=False, encoding="utf-8-sig")
    log.info("Escala da encuesta exportada: %s (%s linhas)", path_escala, len(df_escala))

    # Respuestas abiertas / libres de los estudiantes (Academico.RespuestaAbiertaUsuario)
    try:
        df_resp_abiertas = fetch_respuestas_abiertas(id_encuesta)
        df_resp_abiertas = enriquecer_respuestas_con_alumno_externo(df_resp_abiertas, df_contacto)
        path_abiertas = os.path.join(output_dir, "respuestas_abiertas_raw.csv")
        df_resp_abiertas.to_csv(path_abiertas, index=False, encoding="utf-8-sig")
        log.info("Respuestas abiertas exportadas: %s (%s linhas)", path_abiertas, len(df_resp_abiertas))
    except Exception as exc:
        log.warning("No fue posible exportar respuestas abiertas para IdEncuesta=%s: %s", id_encuesta, exc)

    return path


def exportar_respuestas_docente(id_encuesta: int, output_dir: str = None) -> str:
    """PASSO 2, mas para as encuestas de DOCENTE (autoevaluación / evaluando
    par), rodar conectado na VPN do SQL Server/ERP.

    Diferente de exportar_respuestas (fluxo alumno), aqui NÃO faz
    enriquecimento via Contacto: para encuestas de docente,
    IdDocenteExterno já vem correto em RespuestaUsuario (confirmado em
    produção), então não precisa descobrir quem respondeu via
    IdUsuario -> Sistema.Usuario -> Contacto.

        from generar_indicadores_encuestas import exportar_respuestas_docente
        exportar_respuestas_docente(id_encuesta=23, output_dir="./output")
    """
    output_dir = output_dir or CONFIG["OUTPUT_DIR"]
    os.makedirs(output_dir, exist_ok=True)

    df_resp = fetch_respuestas(id_encuesta)
    path = os.path.join(output_dir, f"respuestas_docente_raw_{id_encuesta}.csv")
    df_resp.to_csv(path, index=False, encoding="utf-8-sig")
    log.info("Respuestas (docente) exportadas: %s (%s linhas)", path, len(df_resp))

    df_encuesta = fetch_encuesta_metadata(id_encuesta)
    path_encuesta = os.path.join(output_dir, f"encuesta_docente_raw_{id_encuesta}.csv")
    df_encuesta.to_csv(path_encuesta, index=False, encoding="utf-8-sig")
    log.info(
        "Metadados da encuesta (docente) exportados: %s (%s linhas)",
        path_encuesta, len(df_encuesta),
    )

    return path


def exportar_respuestas_pares(id_encuesta: int, output_dir: str = None) -> str:
    """PASSO 2 para a encuesta de COEVALUACIÓN ENTRE DOCENTES PARES (EV3 / IdEncuesta=4),
    ejecutado conectado a la VPN del SQL Server / ERP.
    Descarga las respuestas enriquecidas vía QUERY_RESPUESTAS_PARES y los metadatos
    de Academico.Encuesta."""
    output_dir = output_dir or CONFIG["OUTPUT_DIR"]
    os.makedirs(output_dir, exist_ok=True)

    df_resp = fetch_respuestas_pares(id_encuesta)
    path = os.path.join(output_dir, f"respuestas_pares_raw_{id_encuesta}.csv")
    df_resp.to_csv(path, index=False, encoding="utf-8-sig")
    log.info("Respuestas (coevaluación de pares) exportadas: %s (%s linhas)", path, len(df_resp))

    df_encuesta = fetch_encuesta_metadata(id_encuesta)
    path_encuesta = os.path.join(output_dir, f"encuesta_pares_raw_{id_encuesta}.csv")
    df_encuesta.to_csv(path_encuesta, index=False, encoding="utf-8-sig")
    log.info(
        "Metadados da encuesta (coevaluación de pares) exportados: %s (%s linhas)",
        path_encuesta, len(df_encuesta),
    )

    return path



def generar_indicadores(
    id_encuesta: int,
    anho: int,
    semestre: int,
    subperiodo: int,
    carrera: str = None,
    output_dir: str = None,
    offline_plan_csv: str = None,
    offline_resp_csv: str = None,
    offline_encuesta_csv: str = None,
    offline_contacto_csv: str = None,
    offline_estructura_csv: str = None,
    offline_escala_csv: str = None,
    offline_resp_abiertas_csv: str = None,
    ids_activos_filtro: set = None,
) -> dict:
    """Función principal, pensada para ser llamada tanto desde la línea de
    comando (via main()) como directamente desde un notebook/Jupyter:

        from generar_indicadores_encuestas import generar_indicadores
        exports = generar_indicadores(
            id_encuesta=3, anho=2026, semestre=2, subperiodo=1,
            offline_plan_csv="./output/planificacion_raw.csv",
            offline_resp_csv="./output/respuestas_raw.csv",
            offline_encuesta_csv="./output/encuesta_raw.csv",
            offline_contacto_csv="./output/contacto_raw.csv",
        )

    Si se proporciona `ids_activos_filtro` (Versión 2), restringe el universo
    de alumnos y de respuestas (cerradas y libres) a dicho conjunto de IDs,
    recalculando todos los indicadores para Versión 2.
    """
    output_dir = output_dir or CONFIG["OUTPUT_DIR"]
    os.makedirs(output_dir, exist_ok=True)

    carrera = carrera if carrera is not None else CONFIG["CARRERA"]

    # -------------------- Extracción --------------------
    if offline_plan_csv:
        log.info("Usando CSV offline de planificación: %s", offline_plan_csv)
        df_plan = pd.read_csv(offline_plan_csv)
    else:
        df_plan = fetch_planificacion(anho, semestre)

    if offline_resp_csv:
        log.info("Usando CSV offline de respuestas: %s", offline_resp_csv)
        df_resp = pd.read_csv(offline_resp_csv)
        if offline_contacto_csv:
            log.info("Usando CSV offline de contacto: %s", offline_contacto_csv)
            df_contacto = pd.read_csv(offline_contacto_csv)
        else:
            df_contacto = fetch_contacto(anho, subperiodo)
        df_resp = enriquecer_respuestas_con_alumno_externo(df_resp, df_contacto)
    else:
        df_resp = fetch_respuestas(id_encuesta)
        df_contacto = fetch_contacto(anho, subperiodo)
        df_resp = enriquecer_respuestas_con_alumno_externo(df_resp, df_contacto)

    if offline_encuesta_csv:
        log.info("Usando CSV offline de metadados da encuesta: %s", offline_encuesta_csv)
        df_encuesta = pd.read_csv(offline_encuesta_csv)
    else:
        df_encuesta = fetch_encuesta_metadata(id_encuesta)

    # Estrutura + escala pros indicadores de RESULTADOS. Se rodou offline mas
    # não passaram os CSVs (ou eles não existem), fica sem resultados — o
    # avance continua saindo normal.
    df_estructura = pd.DataFrame()
    df_escala = pd.DataFrame()
    df_resp_abiertas = pd.DataFrame()
    if offline_resp_csv:
        if offline_estructura_csv and os.path.exists(offline_estructura_csv):
            log.info("Usando CSV offline de estrutura da encuesta: %s", offline_estructura_csv)
            df_estructura = pd.read_csv(offline_estructura_csv)
        if offline_escala_csv and os.path.exists(offline_escala_csv):
            log.info("Usando CSV offline de escala da encuesta: %s", offline_escala_csv)
            df_escala = pd.read_csv(offline_escala_csv)
        ruta_abiertas = offline_resp_abiertas_csv or os.path.join(output_dir, "respuestas_abiertas_raw.csv")
        if ruta_abiertas and os.path.exists(ruta_abiertas):
            log.info("Usando CSV offline de respuestas abiertas: %s", ruta_abiertas)
            df_resp_abiertas = pd.read_csv(ruta_abiertas)
            df_resp_abiertas = enriquecer_respuestas_con_alumno_externo(df_resp_abiertas, df_contacto)
    else:
        df_estructura = fetch_estructura_encuesta(id_encuesta)
        df_escala = fetch_escala_encuesta(id_encuesta)
        try:
            df_resp_abiertas = fetch_respuestas_abiertas(id_encuesta)
            df_resp_abiertas = enriquecer_respuestas_con_alumno_externo(df_resp_abiertas, df_contacto)
        except Exception as exc:
            log.warning("No fue posible consultar respuestas abiertas para IdEncuesta=%s: %s", id_encuesta, exc)

    if df_plan.empty:
        log.warning("La planificación llegó vacía. Revisar anho/semestre o la conexión al bio.")
    if df_resp.empty:
        log.warning("Las respuestas llegaron vacías. Revisar IdEncuesta o la conexión a Academico.")

    # Restringe o universo esperado aos alumnos ativos segundo QUERY_CONTACTO
    # ou aos alumnos que já possuem respostas (ver filtrar_planificacion_por_contacto).
    filas_plan_antes = len(df_plan)
    df_plan = filtrar_planificacion_por_contacto(df_plan, df_contacto, df_resp, df_resp_abiertas)
    log.info(
        "Planificación filtrada por QUERY_CONTACTO + respuestas: %s -> %s linhas",
        filas_plan_antes, len(df_plan),
    )

    # Si se solicita filtro por población de activos V2 (ids_activos_filtro),
    # restringir df_plan y las respuestas a dicho universo de alumnos.
    if ids_activos_filtro is not None:
        ids_activos_int = {int(x) for x in ids_activos_filtro}
        df_plan = df_plan[df_plan["system_id"].astype("int64").isin(ids_activos_int)].reset_index(drop=True)
        if not df_resp.empty and "IdAlumnoExterno" in df_resp.columns:
            ids_r = pd.to_numeric(df_resp["IdAlumnoExterno"], errors="coerce")
            df_resp = df_resp[ids_r.isin(ids_activos_int)].reset_index(drop=True)

    ids_universo_actual = set(df_plan["system_id"].dropna().astype("int64"))
    if ids_activos_filtro is not None:
        ids_universo_actual |= {int(x) for x in ids_activos_filtro}

    # -------------------- Cálculo de indicadores --------------------
    avance_materia_seccion_grupo = indicador_avance_por_materia_seccion_grupo(
        df_plan, df_resp, CONFIG["JOIN_KEY"]
    )
    avance_general = indicador_avance_general(df_plan, df_resp, CONFIG["JOIN_KEY"])
    avance_por_alumno = indicador_avance_por_alumno(df_plan, df_resp, CONFIG["JOIN_KEY"])

    periodo = _inferir_periodo(df_plan, anho, semestre)
    meta_encuesta = _extraer_metadatos_encuesta(df_encuesta)

    exports = {
        "avance_por_materia_seccion_grupo": avance_materia_seccion_grupo,
        "avance_general": avance_general,
        "avance_por_alumno": avance_por_alumno,
    }
    # Indicadores de RESULTADOS (puntajes 1..5). {} si el origen no tiene el
    # mapeo pregunta->indicador/dimensión (sólo la EV1 lo tiene) — en ese
    # caso el CSV combinado sale sólo con los indicadores de avance.
    exports.update(generar_indicadores_resultados(df_resp, df_estructura, df_escala))

    # Respuestas libres consignadas en preguntas abiertas (Academico.RespuestaAbiertaUsuario),
    # filtradas por el universo de alumnos de la versión actual (V1 o V2) sin exponer su ID.
    df_libres = indicador_respuestas_libres(df_resp_abiertas, ids_alumnos=ids_universo_actual)
    if not df_libres.empty:
        exports[INDICADOR_RESPUESTAS_LIBRES] = df_libres

    # -------------------- Carimba metadados + combina em 1 único CSV --------------------
    # sede/nombre_encuesta/vigencia vêm de Academico.Encuesta + Parametrizacion.Sede.
    # periodo vem da planificación (bio). carrera é o único manual.
    combinados = []
    for nombre, df in exports.items():
        tmp = _agregar_metadatos(
            df,
            sede=meta_encuesta["sede"],
            carrera=carrera,
            periodo=periodo,
            nombre_encuesta=meta_encuesta["nombre_encuesta"],
            vigencia=meta_encuesta["vigencia"],
            semestres_habilitados=meta_encuesta["semestres_habilitados"],
        )
        tmp.insert(6, "indicador", nombre)
        exports[nombre] = tmp  # o dict retornado também já vem com metadados
        combinados.append(tmp)
    df_combinado = pd.concat(combinados, ignore_index=True, sort=False)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    sufijo_ver = "_v2" if ids_activos_filtro is not None else ""
    path_combinado = os.path.join(output_dir, f"indicadores_encuestas{sufijo_ver}_{timestamp}.csv")
    df_combinado.to_csv(path_combinado, index=False, encoding="utf-8-sig")
    log.info("Exportado (único CSV): %s (%s linhas)", path_combinado, len(df_combinado))

    return exports


def generar_indicadores_docente_autoeval(
    id_encuesta: int,
    anho: int,
    semestre: int,
    carrera: str = None,
    output_dir: str = None,
    offline_plan_csv: str = None,
    offline_resp_csv: str = None,
    offline_encuesta_csv: str = None,
) -> dict:
    """Equivalente a generar_indicadores(), mas para a encuesta de
    AUTOEVALUACIÓN do docente (id_encuesta diferente da encuesta
    alumno->docente). Reusa a MESMA planificación (bio) do semestre — pode
    reaproveitar o mesmo planificacion_raw.csv já exportado pelo fluxo
    alumno, desde que seja o mesmo anho/semestre.

        from generar_indicadores_encuestas import generar_indicadores_docente_autoeval
        exports_docente = generar_indicadores_docente_autoeval(
            id_encuesta=23, anho=2026, semestre=2,
            offline_plan_csv="./output/planificacion_raw.csv",
            offline_resp_csv="./output/respuestas_docente_raw_23.csv",
            output_dir="./output",
        )

    Diferenças em relação a generar_indicadores (fluxo alumno):
      - NÃO usa QUERY_CONTACTO/filtrar_planificacion_por_contacto: a
        obrigação do docente de se autoavaliar não depende de quantos
        alunos ativos ele tem matriculados.
      - NÃO enriquece IdDocenteExterno via Contacto (já vem correto).
      - O grão é por docente, não por alumno
        (indicador_avance_por_docente / indicador_avance_general_docente).
    """
    output_dir = output_dir or CONFIG["OUTPUT_DIR"]
    os.makedirs(output_dir, exist_ok=True)
    carrera = carrera if carrera is not None else CONFIG["CARRERA"]

    # -------------------- Extracción --------------------
    if offline_plan_csv:
        log.info("Usando CSV offline de planificación: %s", offline_plan_csv)
        df_plan = pd.read_csv(offline_plan_csv)
    else:
        df_plan = fetch_planificacion(anho, semestre)

    if offline_resp_csv:
        log.info("Usando CSV offline de respuestas (docente): %s", offline_resp_csv)
        df_resp = pd.read_csv(offline_resp_csv)
    else:
        df_resp = fetch_respuestas(id_encuesta)

    if offline_encuesta_csv:
        log.info("Usando CSV offline de metadados da encuesta: %s", offline_encuesta_csv)
        df_encuesta = pd.read_csv(offline_encuesta_csv)
    else:
        df_encuesta = fetch_encuesta_metadata(id_encuesta)

    if df_plan.empty:
        log.warning("La planificación llegó vacía. Revisar anho/semestre o la conexión al bio.")
    if df_resp.empty:
        log.warning("Las respuestas (docente) llegaron vacías. Revisar IdEncuesta o la conexión a Academico.")

    # -------------------- Cálculo de indicadores --------------------
    avance_general_docente = indicador_avance_general_docente(df_plan, df_resp)
    avance_por_docente = indicador_avance_por_docente(df_plan, df_resp)

    periodo = _inferir_periodo(df_plan, anho, semestre)
    meta_encuesta = _extraer_metadatos_encuesta(df_encuesta)

    exports = {
        "avance_general_docente": avance_general_docente,
        "avance_por_docente": avance_por_docente,
    }

    # -------------------- Carimba metadados + combina em 1 único CSV --------------------
    combinados = []
    for nombre, df in exports.items():
        tmp = _agregar_metadatos(
            df,
            sede=meta_encuesta["sede"],
            carrera=carrera,
            periodo=periodo,
            nombre_encuesta=meta_encuesta["nombre_encuesta"],
            vigencia=meta_encuesta["vigencia"],
            semestres_habilitados=meta_encuesta["semestres_habilitados"],
        )
        tmp.insert(6, "indicador", nombre)
        exports[nombre] = tmp
        combinados.append(tmp)
    df_combinado = pd.concat(combinados, ignore_index=True, sort=False)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path_combinado = os.path.join(
        output_dir, f"indicadores_encuestas_docente_autoeval_{timestamp}.csv"
    )
    df_combinado.to_csv(path_combinado, index=False, encoding="utf-8-sig")
    log.info(
        "Exportado (docente autoevaluación, único CSV): %s (%s linhas)",
        path_combinado, len(df_combinado),
    )

    return exports


def generar_indicadores_evaluacion_pares(
    id_encuesta: int,
    anho: int,
    semestre: int,
    carrera: str = None,
    output_dir: str = None,
    offline_plan_csv: str = None,
    offline_resp_csv: str = None,
    offline_encuesta_csv: str = None,
) -> dict:
    """Genera los indicadores de Coevaluación entre Docentes Pares (EV3 / IdEncuesta=4):
      - avance_general_pares (resumen ejecutivo de pares n*(n-1), docentes y secciones)
      - avance_por_par_docente (detalle por par evaluador -> evaluado en materia + sección)
      - resultado_pares_por_criterio (puntajes 1..4 por criterio y par evaluado)
      - resultado_pares_por_dimension (consolidado por las 4 dimensiones pedagógicas)
    """
    output_dir = output_dir or CONFIG["OUTPUT_DIR"]
    os.makedirs(output_dir, exist_ok=True)
    carrera = carrera if carrera is not None else CONFIG["CARRERA"]

    # -------------------- Extracción --------------------
    if offline_plan_csv:
        log.info("Usando CSV offline de planificación: %s", offline_plan_csv)
        df_plan = pd.read_csv(offline_plan_csv)
    else:
        df_plan = fetch_planificacion(anho, semestre)

    if offline_resp_csv:
        log.info("Usando CSV offline de respuestas (pares): %s", offline_resp_csv)
        df_resp = pd.read_csv(offline_resp_csv)
    else:
        df_resp = fetch_respuestas_pares(id_encuesta)

    if offline_encuesta_csv:
        log.info("Usando CSV offline de metadados da encuesta (pares): %s", offline_encuesta_csv)
        df_encuesta = pd.read_csv(offline_encuesta_csv)
    else:
        df_encuesta = fetch_encuesta_metadata(id_encuesta)

    if df_plan.empty:
        log.warning("La planificación llegó vacía. Revisar anho/semestre o la conexión al bio.")
    if df_resp.empty:
        log.warning("Las respuestas (coevaluación de pares) llegaron vacías. Revisar IdEncuesta=%s.", id_encuesta)

    # -------------------- Cálculo de indicadores --------------------
    avance_por_par = indicador_avance_por_par_docente(df_plan, df_resp)
    avance_general_pares = indicador_avance_general_pares(avance_por_par, df_plan=df_plan)
    resultado_criterio_pares = indicador_resultado_pares_por_criterio(df_plan, df_resp)
    resultado_dimension_pares = indicador_resultado_pares_por_dimension(resultado_criterio_pares)

    periodo = _inferir_periodo(df_plan, anho, semestre)
    meta_encuesta = _extraer_metadatos_encuesta(df_encuesta)

    exports = {
        INDICADOR_GENERAL_PARES: avance_general_pares,
        INDICADOR_DETALLE_PARES: avance_por_par,
    }
    if not resultado_criterio_pares.empty:
        exports[INDICADOR_CRITERIO_PARES] = resultado_criterio_pares
    if not resultado_dimension_pares.empty:
        exports[INDICADOR_DIMENSION_PARES] = resultado_dimension_pares

    # -------------------- Estampa metadatos + combina en 1 único CSV --------------------
    combinados = []
    for nombre, df in exports.items():
        tmp = _agregar_metadatos(
            df,
            sede=meta_encuesta["sede"],
            carrera=carrera,
            periodo=periodo,
            nombre_encuesta=meta_encuesta["nombre_encuesta"],
            vigencia=meta_encuesta["vigencia"],
            semestres_habilitados=meta_encuesta["semestres_habilitados"],
        )
        tmp.insert(6, "indicador", nombre)
        exports[nombre] = tmp
        combinados.append(tmp)
    df_combinado = pd.concat(combinados, ignore_index=True, sort=False)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path_combinado = os.path.join(
        output_dir, f"indicadores_encuestas_evaluacion_pares_{timestamp}.csv"
    )
    df_combinado.to_csv(path_combinado, index=False, encoding="utf-8-sig")
    log.info(
        "Exportado (coevaluación de pares, único CSV): %s (%s linhas)",
        path_combinado, len(df_combinado),
    )

    return exports



# --------------------------------------------------------------------------
# FILTRO POR ALUMNOS ATIVOS (ver services/etl/activos_ids.py)
# --------------------------------------------------------------------------
# Gera um segundo CSV, alem do "com todos os dados" que generar_indicadores()
# ja produz: o mesmo indicador avance_por_alumno, mas restrito ao conjunto
# de ids ativos (subido via a tela de admin "Alumnos Activos" -- ver
# services/etl/activos_ids.py, que substituiu o antigo base_datos_activos.csv).
# Os demais indicadores (avance_general, avance_por_materia_seccion_grupo)
# sao agregados e nao tem 1 linha por alumno, entao nao sao recalculados
# aqui - o filtro vale so para avance_por_alumno.

def filtrar_avance_por_alumno_activos(
    df_avance_por_alumno: pd.DataFrame, ids_activos: set
) -> pd.DataFrame:
    """Retorna so as linhas de avance_por_alumno cujo system_id esta em
    ids_activos (ver services/etl/activos_ids.cargar_ids_activos)."""
    df = df_avance_por_alumno.copy()
    df["system_id"] = df["system_id"].astype("int64")
    return df[df["system_id"].isin(ids_activos)].reset_index(drop=True)


def exportar_avance_por_alumno_activos(
    exports: dict, ids_activos: set, output_dir: str = None
) -> str:
    """Recebe o dict retornado por generar_indicadores(), filtra
    avance_por_alumno pelos alumnos ativos e salva num CSV separado
    (sufixo _activos), sem alterar o CSV combinado "com todos os dados"."""
    output_dir = output_dir or CONFIG["OUTPUT_DIR"]
    os.makedirs(output_dir, exist_ok=True)

    df_total = exports["avance_por_alumno"]
    df_filtrado = filtrar_avance_por_alumno_activos(df_total, ids_activos)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(output_dir, f"avance_por_alumno_activos_{timestamp}.csv")
    df_filtrado.to_csv(path, index=False, encoding="utf-8-sig")
    log.info(
        "Avance por alumno (so ativos) exportado: %s (%s de %s linhas totais)",
        path, len(df_filtrado), len(df_total),
    )
    return path
