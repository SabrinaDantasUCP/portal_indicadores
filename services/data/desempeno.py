"""Resultados de las evaluaciones registradas en Correccion de ERP.TEST."""

from contextlib import closing
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from services.data.erp_test import conectar_erp_test

PERIODO_VIGENTE_SQL = """
p.DeletedAt IS NULL AND sp.DeletedAt IS NULL
  AND NULLIF(LTRIM(RTRIM(p.Nombre)), '') IS NOT NULL
  AND NULLIF(LTRIM(RTRIM(sp.Nombre)), '') IS NOT NULL
""".strip()

PERIODOS_SQL = f"""
SELECT p.Nombre AS Periodo, sp.Nombre AS SubPeriodo
FROM Parametrizacion.SubPeriodo AS sp
JOIN Parametrizacion.Periodo AS p ON p.Id = sp.IdPeriodo
WHERE {PERIODO_VIGENTE_SQL}
GROUP BY p.Nombre, sp.Nombre
ORDER BY TRY_CONVERT(int, p.Nombre) DESC,
         TRY_CONVERT(int, sp.Nombre) DESC,
         MAX(sp.FechaInicio) DESC, p.Nombre DESC, sp.Nombre DESC;
""".strip()

ORIGEN_LOTES_SQL = """
    FROM Correccion.LoteCorreccion AS lc
    JOIN Correccion.EstadoCorreccion AS est ON est.Id = lc.IdEstadoCorreccion
    JOIN Parametrizacion.Seccion AS sec ON sec.Id = lc.IdSeccion
    JOIN Parametrizacion.Oferta AS o ON o.Id = sec.IdOferta
    JOIN Parametrizacion.SubPeriodo AS sp ON sp.Id = o.IdSubPeriodo
    JOIN Parametrizacion.Periodo AS p ON p.Id = COALESCE(o.IdPeriodo, sp.IdPeriodo)
    JOIN Parametrizacion.Evaluacion AS ev ON ev.Id = lc.IdEvaluacion
""".strip()

LOTES_VIGENTES_SQL = """
lc.DeletedAt IS NULL AND sec.DeletedAt IS NULL
      AND o.DeletedAt IS NULL AND ev.DeletedAt IS NULL
      AND COALESCE(est.Codigo, '') NOT LIKE N'RECHAZADO%'
""".strip()


def _notas_sql(*, por_estudiante=False):
    filtro_periodo = PERIODO_VIGENTE_SQL if por_estudiante else "p.Nombre = ? AND sp.Nombre = ?"
    filtro_alumno = " AND n.IdAlumno = ?" if por_estudiante else ""
    # Se conserva una nota por alumno, evaluación, sección, grupo y modalidad.
    # El grupo teórico puede aparecer sin ID o con el nombre Teórica.
    return f"""
WITH Lotes AS (
    SELECT lc.Id AS IdLote, lc.IdEvaluacion, lc.IdSeccion, lc.IdTipoCorreccion,
           p.Nombre AS Periodo, sp.Nombre AS SubPeriodo,
           COALESCE(ped.IdCurso, ev.IdCurso, 0) AS IdCurso,
           CASE
               WHEN tc.Codigo = N'TEORICA' AND
                    (lc.IdSeccionGrupo IS NULL OR
                     LTRIM(RTRIM(sg.Nombre)) COLLATE Latin1_General_100_CI_AI IN (N'Teórica', N'Teórico'))
               THEN 0 ELSE COALESCE(lc.IdSeccionGrupo, 0)
           END AS GrupoAnalitico,
           COALESCE(NULLIF(LTRIM(RTRIM(sede.Nombre)), ''), N'Sin sede') AS Sede,
           COALESCE(NULLIF(LTRIM(RTRIM(ca.Nombre)), ''), N'Sin carrera') AS Carrera,
           COALESCE(NULLIF(LTRIM(RTRIM(sem.Nombre)), ''), N'Sin semestre') AS Semestre,
           COALESCE(NULLIF(LTRIM(RTRIM(cur.Nombre)), ''), N'Sin materia') AS Materia,
           COALESCE(NULLIF(LTRIM(RTRIM(ep.Nombre)), ''), NULLIF(LTRIM(RTRIM(ev.Nombre)), ''),
                    CONCAT(N'Evaluación ', ev.Id)) AS Evaluacion,
           COALESCE(NULLIF(LTRIM(RTRIM(te.Nombre)), ''), N'Sin tipo') AS TipoEvaluacion,
           COALESCE(NULLIF(LTRIM(RTRIM(sec.Nombre)), ''), N'Sin sección') AS Seccion,
           COALESCE(NULLIF(LTRIM(RTRIM(sg.Nombre)), ''),
                    CASE WHEN tc.Codigo = N'TEORICA' THEN N'Teórica' END,
                    NULLIF(LTRIM(RTRIM(tc.Nombre)), ''), N'Sin grupo') AS Grupo,
           COALESCE(NULLIF(LTRIM(RTRIM(CONCAT(d.Nombre, ' ', d.Apellido))), ''), N'Sin docente') AS Docente,
           est.Codigo AS CodigoEstado, est.Nombre AS EstadoLote,
           CASE
               WHEN tc.Codigo = N'TEORICA' AND comp.Teoricos = 1 AND comp.PuntajeTeorico > 0
               THEN comp.PuntajeTeorico
               WHEN tc.Codigo = N'TEORICA' AND comp.Componentes = 0
                    AND COALESCE(ev.EsPractico, 0) = 0 AND ev.PuntajeMax > 0
               THEN ev.PuntajeMax
           END AS PuntajeMaximo
    {ORIGEN_LOTES_SQL}
    JOIN Correccion.TipoCorreccion AS tc ON tc.Id = lc.IdTipoCorreccion
    LEFT JOIN Parametrizacion.EvaluacionParametro AS ep ON ep.Id = ev.IdEvaluacionParametro
    LEFT JOIN Parametrizacion.TipoEvaluacion AS te ON te.Id = ev.IdTipoEvaluacion
    LEFT JOIN Parametrizacion.PlanEstudioDetalle AS ped
        ON ped.Id = COALESCE(sec.IdPlanEstudioDetalle, o.IdPlanEstudioDetalle, ev.IdPlanEstudioDetalle)
    LEFT JOIN Parametrizacion.Semestre AS sem ON sem.Id = ped.IdSemestre
    LEFT JOIN Parametrizacion.Curso AS cur ON cur.Id = COALESCE(ped.IdCurso, ev.IdCurso)
    LEFT JOIN Parametrizacion.SeccionGrupo AS sg ON sg.Id = lc.IdSeccionGrupo
    LEFT JOIN Parametrizacion.Sede AS sede ON sede.Id = o.IdSede
    LEFT JOIN Parametrizacion.Carrera AS ca ON ca.Id = o.IdCarrera
    LEFT JOIN Academico.Docente AS d ON d.Id = lc.IdDocente
    OUTER APPLY (
        SELECT COUNT(*) AS Componentes,
               COUNT(CASE WHEN c.EsTeorico = 1 THEN 1 END) AS Teoricos,
               MAX(CASE WHEN c.EsTeorico = 1 THEN c.Puntaje END) AS PuntajeTeorico
        FROM Academico.EvaluacionComponente AS c
        WHERE c.IdEvaluacion = ev.Id AND c.DeletedAt IS NULL
    ) AS comp
    WHERE {filtro_periodo}
      AND {LOTES_VIGENTES_SQL}
),
Notas AS (
    SELECT n.IdLoteCorreccion, n.IdAlumno, n.Nota, UPPER(LTRIM(RTRIM(n.Presencia))) AS Presencia,
           ROW_NUMBER() OVER (
               PARTITION BY l.Periodo, l.SubPeriodo, l.IdEvaluacion, l.IdSeccion, l.IdTipoCorreccion,
                            l.GrupoAnalitico, n.IdAlumno
               ORDER BY CASE WHEN l.CodigoEstado = N'APROBADO_FINAL' THEN 0 ELSE 1 END,
                        COALESCE(n.UpdatedAt, n.FechaCorreccion, n.CreatedAt) DESC, n.Id DESC
           ) AS Orden
    FROM Lotes AS l
    JOIN Correccion.NotaCorreccion AS n ON n.IdLoteCorreccion = l.IdLote
    WHERE n.DeletedAt IS NULL{filtro_alumno}
),
Resultados AS (
    SELECT l.*, n.IdAlumno, n.Nota, n.Presencia,
           CASE
               WHEN n.Presencia = N'AUSENTE' THEN N'Ausente'
               WHEN n.Presencia = N'PRESENTE' AND n.Nota IS NULL THEN N'Presente sin nota'
               WHEN n.Presencia = N'PRESENTE' AND n.Nota BETWEEN 0 AND l.PuntajeMaximo
               THEN CASE WHEN n.Nota >= l.PuntajeMaximo * 0.60 THEN N'Aprobado' ELSE N'Reprobado' END
               ELSE N'Sin clasificar'
           END AS Resultado
    FROM Lotes AS l
    JOIN Notas AS n ON n.IdLoteCorreccion = l.IdLote AND n.Orden = 1
)
""".strip()


NOTAS_SQL = _notas_sql()
RESULTADOS_SQL = f"""{NOTAS_SQL}
SELECT r.IdLote, r.IdCurso, r.Sede, r.Carrera, r.Semestre, r.Materia, r.Evaluacion, r.TipoEvaluacion,
       r.Seccion, r.Grupo, r.Docente, r.EstadoLote, r.PuntajeMaximo,
       CASE WHEN r.CodigoEstado = N'APROBADO_FINAL' THEN N'Validado' ELSE N'Provisional' END AS Validacion,
       COUNT_BIG(*) AS Inscritos,
       COUNT_BIG(CASE WHEN r.Presencia = N'PRESENTE' THEN 1 END) AS Rindieron,
       COUNT_BIG(CASE WHEN r.Resultado = N'Ausente' THEN 1 END) AS Ausentes,
       COUNT_BIG(CASE WHEN r.Resultado = N'Presente sin nota' THEN 1 END) AS PresentesSinNota,
       COUNT_BIG(CASE WHEN r.Resultado = N'Aprobado' THEN 1 END) AS Aprobados,
       COUNT_BIG(CASE WHEN r.Resultado = N'Reprobado' THEN 1 END) AS Reprobados,
       COUNT_BIG(CASE WHEN r.Resultado = N'Sin clasificar' THEN 1 END) AS SinClasificar
FROM Resultados AS r
GROUP BY r.IdLote, r.IdCurso, r.Sede, r.Carrera, r.Semestre, r.Materia, r.Evaluacion, r.TipoEvaluacion,
         r.Seccion, r.Grupo, r.Docente, r.EstadoLote, r.PuntajeMaximo, r.CodigoEstado
ORDER BY r.Sede, r.Carrera, r.Materia, r.Evaluacion, r.TipoEvaluacion, r.Seccion, r.IdLote;
""".strip()


NOMBRE_ALUMNO_SQL = """COALESCE(NULLIF(LTRIM(RTRIM(CONCAT(c.Nombre, ' ', c.Apellido))), ''), N'Sin nombre registrado')"""
PUNTAJE_ALUMNO_SQL = """CASE r.Presencia
           WHEN N'PRESENTE' THEN N'Presente'
           WHEN N'AUSENTE' THEN N'Ausente'
           ELSE N'Sin registro'
       END AS Presencia,
       CASE WHEN r.Presencia = N'PRESENTE' THEN r.Nota END AS Puntaje,
       r.PuntajeMaximo, r.Resultado"""


ALUMNOS_SQL = f"""{NOTAS_SQL}
SELECT r.IdAlumno, {NOMBRE_ALUMNO_SQL} AS Alumno,
       {PUNTAJE_ALUMNO_SQL}
FROM Resultados AS r
LEFT JOIN dbo.Contacto AS c ON c.Id = r.IdAlumno AND c.DeletedAt IS NULL
WHERE r.IdLote = ?
ORDER BY Alumno, r.IdAlumno;
""".strip()


BUSQUEDA_ESTUDIANTES_SQL = f"""
SELECT TOP (26) c.Id AS IdAlumno, {NOMBRE_ALUMNO_SQL} AS Alumno
FROM dbo.Contacto AS c
WHERE c.DeletedAt IS NULL
  AND LTRIM(RTRIM(CONCAT(c.Nombre, ' ', c.Apellido))) COLLATE Latin1_General_100_CI_AI LIKE ? ESCAPE N'~'
  AND EXISTS (
    SELECT 1
    {ORIGEN_LOTES_SQL}
    JOIN Correccion.TipoCorreccion AS tc ON tc.Id = lc.IdTipoCorreccion
    JOIN Correccion.NotaCorreccion AS n ON n.IdLoteCorreccion = lc.Id
    WHERE n.IdAlumno = c.Id AND n.DeletedAt IS NULL
      AND {PERIODO_VIGENTE_SQL}
      AND {LOTES_VIGENTES_SQL}
  )
ORDER BY Alumno, c.Id;
""".strip()


ESTUDIANTE_SQL = f"""{_notas_sql(por_estudiante=True)}
SELECT r.IdLote, r.IdCurso, r.Periodo, r.SubPeriodo, r.Sede, r.Carrera, r.Semestre, r.Materia,
       r.Evaluacion, r.TipoEvaluacion, r.Seccion, r.Grupo, r.Docente, {PUNTAJE_ALUMNO_SQL},
       CASE WHEN r.CodigoEstado = N'APROBADO_FINAL' THEN N'Validado' ELSE N'Provisional' END AS Validacion
FROM Resultados AS r
ORDER BY r.Sede, r.Carrera, r.Materia, r.Evaluacion, r.TipoEvaluacion, r.Seccion, r.Grupo, r.IdLote;
""".strip()


@st.cache_data(ttl=300, show_spinner=False)
def cargar_periodos():
    """Devuelve los nombres de periodo y subperiodo disponibles en ERP.TEST."""
    with conectar_erp_test() as conexion:
        conexion.timeout = 15
        with closing(conexion.cursor()) as cursor:
            cursor.execute(PERIODOS_SQL)
            return [(periodo, subperiodo) for periodo, subperiodo in cursor]


def _consultar_dataframe(consulta, *parametros):
    with conectar_erp_test() as conexion:
        conexion.timeout = 20
        with closing(conexion.cursor()) as cursor:
            cursor.execute(consulta, *parametros)
            columnas = [columna[0] for columna in cursor.description]
            filas = [tuple(fila) for fila in cursor.fetchall()]
    return pd.DataFrame.from_records(filas, columns=columnas)


@st.cache_data(ttl=300, show_spinner=False)
def cargar_resultados_por_materia(periodo, subperiodo):
    """Devuelve conteos por lote y la hora de consulta."""
    resultados = _consultar_dataframe(RESULTADOS_SQL, periodo, subperiodo)
    resultados["PuntajeMaximo"] = pd.to_numeric(resultados["PuntajeMaximo"])
    return resultados, datetime.now(ZoneInfo("America/Asuncion"))


def _cargar_puntajes(consulta, *parametros):
    resultados = _consultar_dataframe(consulta, *parametros)
    for columna in ("Puntaje", "PuntajeMaximo"):
        resultados[columna] = pd.to_numeric(resultados[columna])
    return resultados


def cargar_resultados_por_alumno(periodo, subperiodo, lote):
    """Devuelve el listado de un lote vigente con los mismos criterios del resumen."""
    return _cargar_puntajes(ALUMNOS_SQL, periodo, subperiodo, lote)


def buscar_estudiantes(nombre):
    """Busca por nombre y apellido entre los estudiantes con evaluaciones."""
    palabras = nombre.split()
    if len("".join(palabras)) < 2:
        raise ValueError("Escribí al menos dos caracteres para buscar.")
    palabras = [
        palabra.replace("~", "~~").replace("%", "~%").replace("_", "~_").replace("[", "~[")
        for palabra in palabras
    ]
    patron = "%" + "%".join(palabras) + "%"
    return _consultar_dataframe(BUSQUEDA_ESTUDIANTES_SQL, patron)


def cargar_resultados_estudiante(alumno):
    """Devuelve las evaluaciones del estudiante en los periodos disponibles."""
    return _cargar_puntajes(ESTUDIANTE_SQL, alumno)
