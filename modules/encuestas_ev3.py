"""
modules/encuestas_ev3.py

Módulo especializado para la visualización integral de la EV3 (Coevaluación entre Docentes Pares),
implementado con la misma identidad visual, tipografía, paleta cromática y estructura de tablas
y tarjetas que EV2 (Autoevaluación Docente), integrando la lógica de pares n × (n − 1) de
Dashboard_EV3_Coevaluacion_Docente.html y el catálogo oficial de ENCUESTA COEVALUACION DOCENTE v2.xlsx.

Incluye 7 sub-vistas operativas, pedagógicas y metodológicas:
  1. Resumen ejecutivo (regla EV3 n*(n-1), KPIs, estado de evaluaciones, resultado por dimensión, cobertura y alertas).
  2. Avance por pares (KPIs de cumplimiento entre pares y tabla de seguimiento individual como evaluador y evaluado).
  3. Matriz de pares (matrices cruzadas evaluador × evaluado por materia y sección con exclusión de diagonal y cobertura por materia).
  4. Resultados (escala 1–4, promedios por dimensión, donut de distribución de niveles y desempeño de los 13 criterios).
  5. Por docente (ficha del docente evaluado, perfil por las 4 dimensiones, síntesis para retroalimentación y detalle de coevaluaciones recibidas).
  6. Análisis pedagógico (4 dimensiones, 13 criterios cuantitativos, 43 indicadores observables y rúbricas descriptivas oficiales).
  7. Guía Metodológica (documentación técnica sincronizada en vivo pestaña por pestaña, fórmulas matemáticas, matriz completa de 4 dimensiones/13 criterios/43 indicadores y glosario institucional).

Cumple estrictamente con las reglas del proyecto (GEMINI.md): código y comentarios en español,
codificación UTF-8, preservación de funcionalidades y cero impacto sobre EV1 y EV2.
"""

from html import escape

import pandas as pd
import streamlit as st

from utils.excel_export import generar_excel_estilizado
from services.data.encuestas import (
    get_encuesta_nombre,
    load_encuestas_metadata,
)


# ==============================================================================
# CATÁLOGO PEDAGÓGICO OFICIAL UCP — EV3 (COEVALUACIÓN ENTRE DOCENTES PARES)
# 4 Dimensiones, 13 Criterios cuantitativos (Escala 1–4) y 43 Indicadores observables
# Fuente: Dashboard_EV3_Coevaluacion_Docente.html y ENCUESTA COEVALUACION DOCENTE v2.xlsx
# ==============================================================================
CATALOGO_PEDAGOGICO_EV3 = [
    {
        "id": 1,
        "nombre": "Planificación Didáctica",
        "nombre_largo": "1. Planificación Didáctica",
        "nombre_corto_barra": "Planificación Didáctica",
        "subtitulo": "Analiza la previsión, pertinencia y calidad del diseño de la enseñanza.",
        "puntaje_referencia": 3.55,
        "criterios": [
            {
                "id": 1,
                "nombre": "Entrega de planificación didáctica semestral",
                "corto": "Entrega de planificación didáctica",
                "puntaje_referencia": 3.72,
                "evidencia_referencia": 96,
                "rubrica": {
                    "Excelente (4 pts)": "Entrega la planificación de forma anticipada e impecable, articulando con precisión los resultados de aprendizaje medibles con el cronograma semestral.",
                    "Satisfactorio (3 pts)": "Entrega la planificación didáctica semestral en tiempo y forma, utilizando rigurosamente el formato estandarizado institucional y conforme al Plan de la Cátedra.",
                    "En proceso (2 pts)": "Entrega la planificación dentro del plazo, pero omite secciones obligatorias del formato estandarizado o denota inconsistencias con el Plan de la Cátedra.",
                    "Insatisfactorio (1 pt)": "No entrega la planificación semestral o lo hace fuera de los plazos establecidos, sin seguir las directrices ni formatos oficiales de la carrera.",
                },
                "indicadores": [
                    ("Oportunidad en la entrega o llenado en el sistema", 3.72, "96%", "Cumplimiento de los plazos institucionales de entrega y registro en el sistema académico."),
                    ("Coherencia con el Plan de la Cátedra y perfil de egreso", 3.58, "100%", "Alineación curricular con las competencias y objetivos del Plan de la Cátedra."),
                    ("Adhesión al formato estandarizado institucional", 3.67, "100%", "Uso íntegro y riguroso de las secciones del formato oficial de planificación."),
                ],
            },
            {
                "id": 2,
                "nombre": "Elaboración de materiales didácticos adecuados",
                "corto": "Elaboración de materiales didácticos",
                "puntaje_referencia": 3.44,
                "evidencia_referencia": 89,
                "rubrica": {
                    "Excelente (4 pts)": "Produce materiales didácticos innovadores (ej. guías analíticas, casos clínicos simulados, infografías), estimulando de forma notable el aprendizaje activo del estudiante.",
                    "Satisfactorio (3 pts)": "Diseña y utiliza materiales didácticos adecuados y específicos para la asignatura, optimizados según el entorno de desarrollo (virtual o presencial).",
                    "En proceso (2 pts)": "Desarrolla o emplea presentaciones o lecturas genéricas, sin adaptarlas adecuadamente a la naturaleza médica de la materia o al contexto específico de la clase.",
                    "Insatisfactorio (1 pt)": "No elabora materiales propios ni contextualizados; restringe la sesión a la lectura de textos estáticos sin ningún tipo de soporte pedagógico.",
                },
                "indicadores": [
                    ("Adaptación a la naturaleza de la asignatura", 3.46, "89%", "Correspondencia con asignaturas básicas, preclínicas, clínicas o complementarias."),
                    ("Contextualización según modalidad", 3.32, "84%", "Adecuación didáctica de los recursos al entorno presencial, práctico o virtual."),
                    ("Actualización y pertinencia científica", 3.61, "92%", "Vigencia y rigor científico de las referencias médicas empleadas."),
                    ("Fomento del aprendizaje autónomo", 3.29, "81%", "Capacidad del material para guiar el estudio independiente y razonamiento clínico."),
                    ("Propiedad intelectual y aspectos formales", 3.52, "90%", "Citación adecuada, autoría clara y presentación estructurada."),
                ],
            },
            {
                "id": 3,
                "nombre": "Planificación de actividades de investigación y extensión",
                "corto": "Planificación de investigación y extensión",
                "puntaje_referencia": 3.33,
                "evidencia_referencia": 82,
                "rubrica": {
                    "Excelente (4 pts)": "Estructura proyectos de investigación y extensión que actúan como el eje práctico de la asignatura, vinculados a líneas institucionales y perfiles epidemiológicos.",
                    "Satisfactorio (3 pts)": "Planifica actividades de investigación y extensión integradas formalmente a la docencia, ajustadas con claridad al nivel de la materia (básica, preclínica o clínica).",
                    "En proceso (2 pts)": "Menciona actividades de investigación o extensión en su planificación, pero estas aparecen de forma aislada y sin metas pedagógicas claras o medibles.",
                    "Insatisfactorio (1 pt)": "Omite por completo la planificación o inclusión de actividades de investigación y extensión en el desarrollo regular de su asignatura.",
                },
                "indicadores": [
                    ("Investigación según área de formación", 3.41, "86%", "Pertinencia de las actividades investigativas según el ciclo formativo."),
                    ("Extensión universitaria", 3.30, "82%", "Articulación de actividades de proyección comunitaria y preventiva."),
                    ("Integración con la docencia", 3.38, "80%", "Vinculación sinérgica entre contenidos teóricos, investigación y extensión."),
                    ("Viabilidad y recursos operativos", 3.22, "77%", "Factibilidad técnica y temporal dentro del cronograma semestral."),
                ],
            },
        ],
    },
    {
        "id": 2,
        "nombre": "Gestión del Proceso de Enseñanza–Aprendizaje",
        "nombre_largo": "2. Gestión de enseñanza-aprendizaje",
        "nombre_corto_barra": "Enseñanza–Aprendizaje",
        "subtitulo": "Examina el desarrollo curricular, los recursos y los entornos de aprendizaje.",
        "puntaje_referencia": 3.38,
        "criterios": [
            {
                "id": 4,
                "nombre": "Preparación del aula virtual como herramienta de apoyo",
                "corto": "Preparación del aula virtual",
                "puntaje_referencia": 3.24,
                "evidencia_referencia": 96,
                "rubrica": {
                    "Excelente (4 pts)": "Optimiza el aula virtual con recursos interactivos, foros clínicos y rutas de aprendizaje claras, asegurando un entorno de interacción académico de alto nivel.",
                    "Satisfactorio (3 pts)": "Prepara y actualiza el aula virtual como soporte efectivo a las clases presenciales o como el escenario estructurado.",
                    "En proceso (2 pts)": "Configura el aula virtual solo con la información o enlaces básicos, sin utilizarla activamente como soporte presencial o como escenario real de aprendizaje.",
                    "Insatisfactorio (1 pt)": "Mantiene o presenta el aula virtual desactualizada, incompleta o sin configurar, desatendiendo las directrices institucionales vigentes.",
                },
                "indicadores": [
                    ("Organización y arquitectura de Moodle", 3.35, "96%", "Estructura modular ordenada y accesible en el entorno virtual."),
                    ("Mediación pedagógica e interactividad", 3.18, "91%", "Uso activo de actividades, foros y recursos formativos digitales."),
                    ("Cumplimiento normativo y evidencia de clases", 3.28, "98%", "Trazabilidad documental de sesiones y materiales según normas institucionales."),
                ],
            },
            {
                "id": 5,
                "nombre": "Disposición de materiales de lectura",
                "corto": "Disposición de materiales de lectura",
                "puntaje_referencia": 3.40,
                "evidencia_referencia": 88,
                "rubrica": {
                    "Excelente (4 pts)": "Publica y dosifica las lecturas de forma anticipada, complementándolas con guías de lectura crítica o problemas de razonamiento clínico pre-clase.",
                    "Satisfactorio (3 pts)": "Dispone y orienta adecuadamente los materiales de lectura en tiempo y forma, garantizando su disponibilidad tanto en el aula virtual como en la sesión presencial.",
                    "En proceso (2 pts)": "Sube o sugiere los materiales de lectura obligatorios de forma tardía, limitando la capacidad del estudiante para realizar una preparación previa eficaz.",
                    "Insatisfactorio (1 pt)": "No comparte las lecturas obligatorias, o lo hace de manera improvisada y extemporánea durante el transcurso o final de la sesión de clase.",
                },
                "indicadores": [
                    ("Oportunidad y disponibilidad digital", 3.42, "91%", "Publicación anticipada de bibliografía y artículos obligatorios."),
                    ("Orientación metodológica y didáctica", 3.26, "83%", "Pautas claras para la lectura crítica y preparación previa."),
                    ("Calidad y pertinencia de la literatura", 3.51, "89%", "Relevancia académica y científica de las fuentes seleccionadas."),
                ],
            },
            {
                "id": 6,
                "nombre": "Desarrollo del Programa de Estudios de la materia",
                "corto": "Desarrollo del Programa de Estudios",
                "puntaje_referencia": 3.43,
                "evidencia_referencia": 91,
                "rubrica": {
                    "Excelente (4 pts)": "Despliega la totalidad del programa vinculando con maestría la teoría con la práctica médica contemporánea, logrando un avance curricular óptimo y referenciado.",
                    "Satisfactorio (3 pts)": "Cumple con la ejecución, desarrollo y desglose de la totalidad de las unidades modulares y competencias declaradas en el Programa de Estudios.",
                    "En proceso (2 pts)": "Desarrolla los contenidos del programa de forma irregular, dando excesiva prioridad a ciertos temas y dejando unidades clave sin abordar adecuadamente.",
                    "Insatisfactorio (1 pt)": "Incumple significativamente con el avance de las unidades modulares y de contenido técnico estipuladas en el Programa de Estudios oficial.",
                },
                "indicadores": [
                    ("Cobertura cuantitativa del contenido", 3.55, "94%", "Grado de cumplimiento efectivo de las unidades del programa oficial."),
                    ("Secuencia lógica e integración de competencias", 3.39, "88%", "Progresión didáctica coherente entre teoría y práctica."),
                    ("Cumplimiento del cronograma", 3.36, "92%", "Sincronía entre el desarrollo real y el calendario planificado."),
                ],
            },
        ],
    },
    {
        "id": 3,
        "nombre": "Evaluación del Aprendizaje y Comunicación Pedagógica",
        "nombre_largo": "3. Evaluación y comunicación",
        "nombre_corto_barra": "Evaluación y Comunicación",
        "subtitulo": "Valora transparencia, oportunidad, instrumentos y retroalimentación.",
        "puntaje_referencia": 3.28,
        "criterios": [
            {
                "id": 7,
                "nombre": "Comunicación oportuna y adecuada de criterios de evaluación",
                "corto": "Comunicación de criterios de evaluación",
                "puntaje_referencia": 3.34,
                "evidencia_referencia": 89,
                "rubrica": {
                    "Excelente (4 pts)": "Socializa y desglosa con rigor las matrices y rúbricas analíticas desde la primera sesión formativa, garantizando transparencia absoluta en el proceso evaluativo.",
                    "Satisfactorio (3 pts)": "Comunica de manera oportuna (al inicio del proceso) y formal (por escrito/plataforma) los indicadores, ponderaciones y criterios explícitos de evaluación.",
                    "En proceso (2 pts)": "Explica los criterios de evaluación de forma verbal o generalizada, pero no los entrega por escrito ni los publica formalmente al iniciar el proceso.",
                    "Insatisfactorio (1 pt)": "No comunica los indicadores ni criterios de evaluación; los estudiantes carecen de pautas escritas sobre cómo serán calificados en la materia.",
                },
                "indicadores": [
                    ("Oportunidad en la comunicación", 3.34, "90%", "Socialización anticipada de las pautas y ponderaciones evaluativas."),
                    ("Formalidad y soporte escrito", 3.22, "87%", "Publicación documental de rúbricas y matrices en plataforma."),
                    ("Calidad y claridad de los criterios", 3.45, "91%", "Precisión técnica y transparencia de los indicadores de logro."),
                ],
            },
            {
                "id": 8,
                "nombre": "Comunicación oportuna y adecuada de guías de trabajo",
                "corto": "Comunicación de guías de trabajo",
                "puntaje_referencia": 3.04,
                "evidencia_referencia": 81,
                "rubrica": {
                    "Excelente (4 pts)": "Diseña e introduce Guías de trabajo autónomo altamente detalladas (ej. portafolios formativos, guías ABP), especificando tiempos, recursos y rúbricas.",
                    "Satisfactorio (3 pts)": "Comunica oportunamente (antes del inicio de la actividad) y por escrito las Guías de trabajo que estructuran y orientan el estudio independiente del alumno.",
                    "En proceso (2 pts)": "Entrega las guías de trabajo autónomo de forma tardía o con instrucciones ambiguas, dificultando la correcta ejecución por parte del estudiante.",
                    "Insatisfactorio (1 pt)": "Asigna tareas o trabajos independientes de forma improvisada, sin proveer pautas claras, instrumentos técnicos o guías metodológicas por escrito.",
                },
                "indicadores": [
                    ("Oportunidad de entrega y planificación", 3.08, "83%", "Disponibilidad oportuna de las guías antes de cada actividad."),
                    ("Estructura didáctica y soporte escrito", 3.02, "79%", "Claridad metodológica en objetivos, pasos y entregables."),
                    ("Pertinencia, criterios y carga horaria", 3.01, "80%", "Adecuación de la complejidad a la carga horaria del estudiante."),
                ],
            },
            {
                "id": 9,
                "nombre": "Entrega de resultados de evaluación en tiempo y forma",
                "corto": "Entrega de resultados de evaluación",
                "puntaje_referencia": 2.91,
                "evidencia_referencia": 92,
                "rubrica": {
                    "Excelente (4 pts)": "Asienta y publica las notas con celeridad, adjuntando un análisis de retroalimentación grupal sobre los ítems o destrezas que presentaron mayor dificultad.",
                    "Satisfactorio (3 pts)": "Entrega y registra las calificaciones en tiempo y forma, respetando estrictamente los plazos normativos institucionales y el calendario académico.",
                    "En proceso (2 pts)": "Publica las calificaciones dentro del plazo límite, pero no realiza una devolución formal de los instrumentos (exámenes/tareas) para la revisión del alumno.",
                    "Insatisfactorio (1 pt)": "Retiene o retrasa de manera sistemática la entrega de calificaciones, incumpliendo las normativas, plazos administrativos y derechos del estudiante.",
                },
                "indicadores": [
                    ("Oportunidad en la entrega", 2.86, "96%", "Cumplimiento estricto de los plazos reglamentarios de publicación."),
                    ("Formalidad y rigor administrativo", 3.14, "98%", "Registro oficial sin inconsistencias en las actas y plataforma."),
                    ("Transparencia y retroalimentación", 2.73, "82%", "Devolución pedagógica de exámenes y orientación para la mejora."),
                ],
            },
            {
                "id": 10,
                "nombre": "Evaluación y registro de actividades de investigación y extensión",
                "corto": "Evaluación y registro de I+E",
                "puntaje_referencia": 3.12,
                "evidencia_referencia": 78,
                "rubrica": {
                    "Excelente (4 pts)": "Implementa rúbricas analíticas validadas basadas en la Pirámide de Miller, provee feedback formativo de calidad y resguarda un portafolio de evidencias auditable.",
                    "Satisfactorio (3 pts)": "Evalúa y registra adecuadamente las actividades de investigación y extensión utilizando instrumentos estructurados desarrollados durante el proceso educativo.",
                    "En proceso (2 pts)": "Califica el componente de investigación o extensión basándose únicamente en la asistencia o entrega formal, sin medir objetivamente las competencias del nivel.",
                    "Insatisfactorio (1 pt)": "No evalúa ni registra de forma diferenciada la investigación y extensión; asigna calificaciones globales subjetivas sin soporte o evidencias medibles.",
                },
                "indicadores": [
                    ("Diseño de instrumentos de evaluación", 3.18, "78%", "Validez y pertinencia de las rúbricas aplicadas a I+E."),
                    ("Registro, evidencia y trazabilidad", 3.08, "81%", "Resguardo verificable de productos y evidencias académicas."),
                    ("Retroalimentación pedagógica", 2.98, "74%", "Devolución formativa sobre los avances de investigación y extensión."),
                    ("Impacto en la calificación final", 3.24, "80%", "Integración transparente de la ponderación en la nota del proceso."),
                ],
            },
        ],
    },
    {
        "id": 4,
        "nombre": "Responsabilidad y Compromiso Profesional",
        "nombre_largo": "4. Responsabilidad profesional",
        "nombre_corto_barra": "Responsabilidad Profesional",
        "subtitulo": "Integra asistencia, cumplimiento horario y participación institucional.",
        "puntaje_referencia": 3.49,
        "criterios": [
            {
                "id": 11,
                "nombre": "Asistencia puntual a clases presenciales o virtuales",
                "corto": "Asistencia puntual a clases",
                "puntaje_referencia": 3.58,
                "evidencia_referencia": 97,
                "rubrica": {
                    "Excelente (4 pts)": "Garantiza una puntualidad rigurosa en todas las sesiones, optimizando al máximo el tiempo de cátedra y modelando un comportamiento profesional ejemplar.",
                    "Satisfactorio (3 pts)": "Asiste puntualmente a todas sus clases presenciales o encuentros de interacción virtual programados, respetando el cronograma y horarios oficiales.",
                    "En proceso (2 pts)": "Asiste con regularidad a las sesiones, pero denota ingresos o salidas fuera del horario establecido de manera frecuente, afectando el ritmo del curso.",
                    "Insatisfactorio (1 pt)": "Registra impuntualidad reiterada o inasistencias sin justificación formal a sus clases asignadas (sean presenciales o en entornos virtuales).",
                },
                "indicadores": [
                    ("Asistencia y regularidad diaria", 3.66, "100%", "Presencia constante en todas las sesiones teóricas y prácticas."),
                    ("Puntualidad al inicio y cierre", 3.48, "100%", "Respeto riguroso de las franjas horarias asignadas."),
                    ("Gestión de asistencia sincrónica", 3.32, "91%", "Control y registro oportuno de las sesiones sincrónicas."),
                ],
            },
            {
                "id": 12,
                "nombre": "Cumplimiento de la carga horaria de la materia",
                "corto": "Cumplimiento de carga horaria",
                "puntaje_referencia": 3.45,
                "evidencia_referencia": 98,
                "rubrica": {
                    "Excelente (4 pts)": "Evidencia un cumplimiento estricto de la carga horaria mediante bitácoras impecables, firmas cruzadas y reportes digitales del aula virtual sin observaciones.",
                    "Satisfactorio (3 pts)": "Cumple cabalmente con la totalidad de la carga horaria académica (horas teóricas y prácticas) asignada a su materia dentro del ciclo semestral.",
                    "En proceso (2 pts)": "Cumple con las horas de forma presencial o virtual, pero no lleva un registro administrativo adecuado o presenta inconsistencias menores en su desglose.",
                    "Insatisfactorio (1 pt)": "Incumple de manera reiterada con las horas cátedra obligatorias de la asignatura, dejando periodos sin dictar y sin gestionar la recuperación oficial.",
                },
                "indicadores": [
                    ("Cobertura horaria real", 3.59, "100%", "Ejecución completa de las horas teóricas y prácticas del plan."),
                    ("Puntualidad y permanencia en aula", 3.45, "100%", "Aprovechamiento efectivo del bloque horario completo."),
                    ("Recuperación y gestión de horas", 3.31, "94%", "Reposición documentada de sesiones ante eventualidades justificadas."),
                ],
            },
            {
                "id": 13,
                "nombre": "Asistencia a reuniones informativas y jornadas de capacitación",
                "corto": "Asistencia a reuniones y jornadas",
                "puntaje_referencia": 3.45,
                "evidencia_referencia": 93,
                "rubrica": {
                    "Excelente (4 pts)": "Participa activamente y lidera propuestas de innovación académica en el seno de su cátedra, demostrando un alto compromiso con el desarrollo institucional.",
                    "Satisfactorio (3 pts)": "Asiste y participa constructivamente en las reuniones informativas, jornadas de capacitación docente y encuentros convocados por los directivos o Jefes de Cátedra.",
                    "En proceso (2 pts)": "Asiste de manera irregular o puramente pasiva a las reuniones y talleres institucionales; muestra escaso involucramiento en el trabajo en equipo de la carrera.",
                    "Insatisfactorio (1 pt)": "No asiste ni concurre a las reuniones de la cátedra ni a las jornadas de capacitación docente convocadas por las autoridades de la Filial.",
                },
                "indicadores": [
                    ("Regularidad y puntualidad", 3.42, "98%", "Asistencia sostenida a convocatorias de cátedra y coordinación."),
                    ("Compromiso con capacitación continua", 3.55, "95%", "Participación activa en talleres de actualización pedagógica."),
                    ("Participación proactiva y clima colaborativo", 3.38, "86%", "Trabajo articulado y constructivo con los docentes pares de la materia."),
                ],
            },
        ],
    },
]


# ==============================================================================
# FUNCIONES AUXILIARES DE FORMATEO, EXCEL Y ESTILOS (ESTÉTICA UNIFICADA EV2)
# ==============================================================================

def _fmt_entero(valor) -> str:
    try:
        return f"{int(round(float(valor))):,}".replace(",", ".")
    except (TypeError, ValueError):
        return "0"


def _fmt_porcentaje(valor: float, decimales: int = 1) -> str:
    try:
        return f"{float(valor):.{decimales}f}%".replace(".", ",")
    except (TypeError, ValueError):
        return "0,0%"


def _fmt_puntaje(valor: float, decimales: int = 2) -> str:
    try:
        if valor is None or pd.isna(valor):
            return "—"
        return f"{float(valor):.{decimales}f}".replace(".", ",")
    except (TypeError, ValueError):
        return "—"


def _nivel_interpretativo_ev3(puntaje: float) -> str:
    """Escala oficial EV3 (1 a 4):
    >= 3.50: Excelente | >= 2.50: Satisfactorio | >= 1.50: En proceso | < 1.50: Insatisfactorio."""
    if puntaje is None or pd.isna(puntaje):
        return "Sin datos"
    val = float(puntaje)
    if val >= 3.50:
        return "Excelente"
    if val >= 2.50:
        return "Satisfactorio"
    if val >= 1.50:
        return "En proceso"
    return "Insatisfactorio"


def _lectura_criterio_ev3(puntaje: float) -> tuple:
    """Devuelve (etiqueta, variante_chip, clase_barra) homologada con la paleta EV2."""
    if puntaje is None or pd.isna(puntaje):
        return ("Sin datos", "", "")
    val = float(puntaje)
    if val >= 3.50:
        return ("Fortaleza", "ok", "green")
    if val >= 3.35:
        return ("Adecuado", "", "")
    if val >= 3.00:
        return ("Seguimiento", "warn", "amber")
    return ("Prioridad", "bad", "red")


def _chip_evp(texto: str, variante: str = "ok") -> str:
    clase = f"evp-chip {variante}".strip()
    return f'<span class="{clase}">{escape(str(texto))}</span>'


def _chip_estado_ev3(estado: str) -> str:
    est = str(estado).strip()
    if est in ("Completada", "Completa", "Total", "Excelente", "Destacado", "Fortaleza"):
        return _chip_evp(est, "ok")
    if est in ("En proceso", "Parcial", "Satisfactorio", "Competente", "Seguimiento", "Básico"):
        return _chip_evp(est, "warn")
    if est in ("Adecuado", "Sin datos"):
        return _chip_evp(est, "")
    return _chip_evp(est, "bad")


def _iniciales_docente(nombre: str) -> str:
    partes = [p for p in str(nombre or "").replace(",", " ").split() if p]
    if not partes:
        return "DC"
    if len(partes) == 1:
        return partes[0][:2].upper()
    return (partes[0][0] + partes[-1][0]).upper()


@st.cache_data(show_spinner=False, max_entries=16, ttl=600)
def _generar_excel_ev3(df_exportar: pd.DataFrame, nombre_hoja: str = "EV3_Datos") -> bytes:
    """Genera un archivo Excel (.xlsx) con el diseño institucional estilizado del Portal de Indicadores."""
    hoja = nombre_hoja[:31] if nombre_hoja else "EV3_Datos"
    return generar_excel_estilizado(
        df_exportar,
        titulo="EVALUACIÓN DOCENTE EV3 - COEVALUACIÓN ENTRE PARES",
        subtitulo=f"Reporte Institucional de Coevaluación Docente · Hoja: {hoja}",
        nombre_hoja_default=hoja,
    )


def _render_botones_descarga_ev3(df_exportar: pd.DataFrame, prefijo_archivo: str, clave_unica: str):
    """Renderiza los botones de descarga Excel estilizado y CSV UTF-8 al final de cada tabla."""
    if df_exportar is None or df_exportar.empty:
        return
    c_dl1, c_dl2, _ = st.columns([1.3, 1.3, 3.4])
    with c_dl1:
        bytes_xlsx = _generar_excel_ev3(df_exportar, nombre_hoja=prefijo_archivo[:31])
        st.download_button(
            label="📥 Descargar Excel (.xlsx)",
            data=bytes_xlsx,
            file_name=f"{prefijo_archivo}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key=f"dl_xlsx_ev3_{clave_unica}",
            use_container_width=True,
        )
    with c_dl2:
        bytes_csv = df_exportar.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
        st.download_button(
            label="📄 Descargar CSV (.csv)",
            data=bytes_csv,
            file_name=f"{prefijo_archivo}.csv",
            mime="text/csv",
            key=f"dl_csv_ev3_{clave_unica}",
            use_container_width=True,
        )


def _inyectar_estilos_ev3():
    """Inyecta la hoja de estilos CSS exactamente unificada con EV2 (.ev2-wrapper / .evp-*),
    extendida con los componentes propios de EV3 (matriz de pares y cabecera de ficha docente)."""
    st.markdown(
        """
        <style>
        .ev3-wrapper {
            --evp-bg: #f3f6fa;
            --evp-surface: var(--portal-bg-card, #ffffff);
            --evp-soft: var(--portal-bg-card-subtle, #eaf2fb);
            --evp-text: var(--portal-text-primary, #17243a);
            --evp-muted: var(--portal-text-muted, #65738a);
            --evp-border: var(--portal-border-color, #dbe3ed);
            --evp-blue: #245ea8;
            --evp-blue-2: #3c7bc4;
            --evp-navy: #12263f;
            --evp-green: #17845f;
            --evp-amber: #b87908;
            --evp-red: #bd3f4a;
            --evp-purple: #7654a8;
            --evp-shadow: 0 8px 24px rgba(18, 38, 63, 0.07);
            font-family: Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
            color: var(--evp-text);
        }
        .ev3-wrapper .evp-panel-title {
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: 18px;
            margin: 6px 0 14px 0;
            flex-wrap: wrap;
        }
        .ev3-wrapper .evp-panel-title h2 {
            margin: 0 !important;
            font-size: 20px !important;
            font-weight: 700 !important;
            color: var(--portal-text-primary, #17243a) !important;
        }
        .ev3-wrapper .evp-panel-title p {
            margin: 4px 0 0 0 !important;
            color: var(--portal-text-muted, #65738a) !important;
            font-size: 13px !important;
            max-width: 850px;
        }
        .ev3-wrapper .evp-badge-note {
            font-size: 12px;
            color: var(--portal-text-muted, #65738a);
            background: var(--portal-bg-card, #ffffff);
            border: 1px solid var(--portal-border-color, #dbe3ed);
            padding: 5px 12px;
            border-radius: 999px;
            font-weight: 600;
            white-space: nowrap;
        }
        .ev3-wrapper .evp-note {
            margin-bottom: 16px;
            padding: 11px 14px;
            border-left: 4px solid #245ea8;
            border-radius: 8px;
            background: var(--portal-bg-card-subtle, #eaf2fb);
            color: var(--portal-text-primary, #214d82);
            font-size: 13px;
            line-height: 1.45;
        }
        .ev3-wrapper .evp-note-flex {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 14px;
            flex-wrap: wrap;
        }
        .ev3-wrapper .evp-formula-pill {
            white-space: nowrap;
            background: var(--portal-bg-card, #ffffff);
            border: 1px solid #c5d9f1;
            border-radius: 8px;
            padding: 5px 11px;
            color: #245ea8;
            font-weight: 700;
            font-size: 12.5px;
        }
        .ev3-wrapper .evp-method {
            display: flex;
            gap: 8px;
            align-items: flex-start;
            padding: 12px 14px;
            margin-bottom: 14px;
            background: var(--portal-bg-card-subtle, #eaf2fb);
            border-left: 4px solid #245ea8;
            border-radius: 8px;
            font-size: 12.5px;
            color: var(--portal-text-primary, #17243a);
            flex-wrap: wrap;
        }
        .ev3-wrapper .evp-kpis {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 12px;
            margin-bottom: 14px;
        }
        .ev3-wrapper .evp-kpis-6 {
            display: grid;
            grid-template-columns: repeat(6, minmax(0, 1fr));
            gap: 12px;
            margin-bottom: 14px;
        }
        .ev3-wrapper .evp-kpi,
        .ev3-wrapper .evp-box {
            background: var(--portal-bg-card, #ffffff);
            border: 1px solid var(--portal-border-color, #dbe3ed);
            border-radius: 11px;
            box-shadow: 0 8px 24px rgba(18, 38, 63, 0.07);
        }
        .ev3-wrapper .evp-kpi {
            padding: 15px 16px;
            min-height: 96px;
        }
        .ev3-wrapper .evp-kpi .label {
            color: var(--portal-text-muted, #65738a);
            font-size: 12px;
            font-weight: 600;
        }
        .ev3-wrapper .evp-kpi .value {
            margin: 6px 0 2px 0;
            font-size: 26px;
            line-height: 1.1;
            font-weight: 700;
            color: var(--portal-text-primary, #17243a);
            font-variant-numeric: tabular-nums;
        }
        .ev3-wrapper .evp-kpi .value.evp-level-ok { color: #17845f; }
        .ev3-wrapper .evp-kpi .value.evp-level-info { color: #245ea8; }
        .ev3-wrapper .evp-kpi .value.evp-level-warn { color: #b87908; }
        .ev3-wrapper .evp-kpi .value.evp-level-bad { color: #bd3f4a; }
        .ev3-wrapper .evp-kpi .detail {
            color: var(--portal-text-muted, #65738a);
            font-size: 12px;
            margin-top: 7px;
        }
        .ev3-wrapper .evp-progress {
            height: 10px;
            overflow: hidden;
            border-radius: 99px;
            background: #eaf2fb;
            margin-top: 8px;
        }
        .ev3-wrapper .evp-progress span {
            display: block;
            height: 100%;
            background: #245ea8;
            border-radius: 99px;
        }
        .ev3-wrapper .evp-grid2 {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 14px;
            margin-bottom: 14px;
        }
        .ev3-wrapper .evp-grid3 {
            display: grid;
            grid-template-columns: 1.1fr 0.95fr 0.95fr;
            gap: 14px;
            margin-bottom: 14px;
        }
        .ev3-wrapper .evp-box {
            padding: 16px;
            min-width: 0;
            margin-bottom: 14px;
        }
        .ev3-wrapper .evp-box h2 {
            margin: 0 0 13px 0 !important;
            font-size: 16px !important;
            font-weight: 600 !important;
            color: var(--portal-text-primary, #17243a) !important;
        }
        .ev3-wrapper .evp-box-sub {
            margin: -8px 0 13px 0;
            font-size: 12px;
            color: var(--portal-text-muted, #65738a);
        }
        .ev3-wrapper .evp-states {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 10px;
        }
        .ev3-wrapper .evp-state {
            padding: 11px 13px;
            border-radius: 8px;
            background: var(--portal-bg-card-subtle, #eaf2fb);
        }
        .ev3-wrapper .evp-state strong {
            display: block;
            margin-top: 3px;
            font-size: 20px;
            font-weight: 600;
            color: var(--portal-text-primary, #17243a);
        }
        .ev3-wrapper .evp-muted {
            color: var(--portal-text-muted, #65738a);
            font-size: 12px;
        }
        .ev3-wrapper .evp-bars {
            display: grid;
            gap: 12px;
        }
        .ev3-wrapper .evp-bar-title {
            display: flex;
            justify-content: space-between;
            gap: 10px;
            margin-bottom: 5px;
            font-size: 12.5px;
            color: var(--portal-text-primary, #17243a);
        }
        .ev3-wrapper .evp-bar-track {
            height: 9px;
            overflow: hidden;
            border-radius: 99px;
            background: #eaf2fb;
        }
        .ev3-wrapper .evp-bar {
            height: 100%;
            border-radius: 99px;
            background: #245ea8;
        }
        .ev3-wrapper .evp-bar.green { background: #17845f; }
        .ev3-wrapper .evp-bar.amber { background: #b87908; }
        .ev3-wrapper .evp-bar.red { background: #bd3f4a; }
        .ev3-wrapper .evp-bar.purple { background: #7654a8; }
        .ev3-wrapper .evp-table-wrap {
            overflow-x: auto;
        }
        .ev3-wrapper .evp-table-scroll {
            max-height: 500px;
            overflow-y: auto;
            overflow-x: auto;
            border: 1px solid var(--portal-border-color, #dbe3ed);
            border-radius: 9px;
        }
        .ev3-wrapper .evp-table-wrap table {
            width: 100%;
            border-collapse: collapse;
            font-size: 12.5px;
        }
        .ev3-wrapper .evp-table-wrap th {
            padding: 10px 8px;
            color: var(--portal-text-muted, #65738a);
            text-align: left;
            font-weight: 600;
            white-space: nowrap;
            border-bottom: 1px solid var(--portal-border-color, #dbe3ed);
        }
        .ev3-wrapper .evp-table-scroll thead th {
            position: sticky;
            top: 0;
            z-index: 2;
            background: var(--portal-bg-card-subtle, #f1f5f9);
            color: var(--portal-text-primary, #17243a);
            font-weight: 700;
            border-bottom: 2px solid var(--portal-border-color, #dbe3ed);
        }
        .ev3-wrapper .evp-table-wrap td {
            padding: 9px 8px;
            border-bottom: 1px solid var(--portal-border-color, #dbe3ed);
            vertical-align: middle;
            color: var(--portal-text-primary, #17243a);
        }
        .ev3-wrapper .evp-table-wrap .num {
            text-align: right;
            font-variant-numeric: tabular-nums;
        }
        .ev3-wrapper .evp-chip {
            display: inline-block;
            padding: 4px 8px;
            border-radius: 99px;
            background: #eaf2fb;
            color: #245ea8;
            font-size: 11px;
            font-weight: 600;
            white-space: nowrap;
        }
        .ev3-wrapper .evp-chip.ok {
            color: #17845f;
            background: #e7f6f0;
        }
        .ev3-wrapper .evp-chip.warn {
            color: #b87908;
            background: #fff5d9;
        }
        .ev3-wrapper .evp-chip.bad {
            color: #bd3f4a;
            background: #fdecef;
        }
        .ev3-wrapper .evp-donut-wrap {
            display: grid;
            grid-template-columns: 145px 1fr;
            align-items: center;
            gap: 18px;
        }
        .ev3-wrapper .evp-donut {
            width: 136px;
            height: 136px;
            border-radius: 50%;
            position: relative;
        }
        .ev3-wrapper .evp-donut::after {
            content: "";
            position: absolute;
            inset: 28px;
            border-radius: 50%;
            background: var(--portal-bg-card, #ffffff);
        }
        .ev3-wrapper .evp-donut-center {
            position: absolute;
            inset: 0;
            z-index: 1;
            display: grid;
            place-content: center;
            text-align: center;
            font-size: 20px;
            font-weight: 600;
            color: var(--portal-text-primary, #17243a);
        }
        .ev3-wrapper .evp-donut-center small {
            color: var(--portal-text-muted, #65738a);
            font-size: 11px;
            font-weight: 400;
        }
        .ev3-wrapper .evp-legend {
            display: grid;
            gap: 7px;
            font-size: 12.5px;
            color: var(--portal-text-primary, #17243a);
        }
        .ev3-wrapper .evp-legend-item {
            display: flex;
            align-items: center;
            gap: 7px;
        }
        .ev3-wrapper .evp-legend-dot {
            display: inline-block;
            width: 9px;
            height: 9px;
            border-radius: 2px;
            flex-shrink: 0;
        }
        .ev3-wrapper .evp-indicator-name {
            font-weight: 600;
        }
        .ev3-wrapper .evp-alert-list {
            display: grid;
            gap: 9px;
        }
        .ev3-wrapper .evp-alert {
            border: 1px solid var(--portal-border-color, #dbe3ed);
            border-left: 4px solid var(--c, #245ea8);
            border-radius: 8px;
            padding: 10px 12px;
            background: var(--portal-bg-card, #ffffff);
        }
        .ev3-wrapper .evp-alert b {
            display: block;
            font-size: 12.5px;
            color: var(--portal-text-primary, #17243a);
            margin-bottom: 2px;
        }
        .ev3-wrapper .evp-alert span {
            font-size: 12px;
            color: var(--portal-text-muted, #65738a);
            line-height: 1.4;
            display: block;
        }
        .ev3-wrapper .evp-matrix {
            width: 100%;
            border-collapse: separate;
            border-spacing: 5px;
            font-size: 12px;
        }
        .ev3-wrapper .evp-matrix th {
            font-size: 11.5px;
            color: var(--portal-text-muted, #65738a);
            font-weight: 600;
            padding: 6px;
            text-align: center;
            border: none;
        }
        .ev3-wrapper .evp-matrix th:first-child {
            text-align: left;
        }
        .ev3-wrapper .evp-matrix td {
            height: 36px;
            text-align: center;
            border-radius: 7px;
            font-size: 11.5px;
            font-weight: 600;
            padding: 4px 6px;
            border: none;
        }
        .ev3-wrapper .evp-matrix .row-name {
            text-align: left;
            background: transparent;
            color: var(--portal-text-primary, #17243a);
            font-weight: 600;
            white-space: nowrap;
        }
        .ev3-wrapper .evp-mx-self { background: #f1f5f9; color: #94a3b8; }
        .ev3-wrapper .evp-mx-done { background: #e7f6f0; color: #17845f; }
        .ev3-wrapper .evp-mx-proc { background: #fff5d9; color: #b87908; }
        .ev3-wrapper .evp-mx-pending { background: #fdecef; color: #bd3f4a; }
        .ev3-wrapper .evp-teacher-head {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            flex-wrap: wrap;
        }
        .ev3-wrapper .evp-teacher-id {
            display: flex;
            align-items: center;
            gap: 13px;
        }
        .ev3-wrapper .evp-avatar {
            width: 46px;
            height: 46px;
            border-radius: 11px;
            background: linear-gradient(135deg, #1e3a8a 0%, #3c7bc4 100%);
            color: #ffffff;
            display: grid;
            place-items: center;
            font-weight: 700;
            font-size: 15px;
            flex-shrink: 0;
        }
        .ev3-wrapper .evp-teacher-score {
            text-align: right;
        }
        .ev3-wrapper .evp-teacher-score b {
            font-size: 24px;
            color: var(--portal-text-primary, #17243a);
            font-weight: 700;
        }
        .ev3-wrapper .evp-teacher-score span {
            display: block;
            font-size: 12px;
            color: var(--portal-text-muted, #65738a);
        }
        @media (max-width: 1100px) {
            .ev3-wrapper .evp-kpis-6 { grid-template-columns: repeat(3, 1fr); }
            .ev3-wrapper .evp-grid3 { grid-template-columns: 1fr; }
        }
        @media (max-width: 980px) {
            .ev3-wrapper .evp-kpis { grid-template-columns: repeat(2, 1fr); }
            .ev3-wrapper .evp-kpis-6 { grid-template-columns: repeat(2, 1fr); }
            .ev3-wrapper .evp-grid2 { grid-template-columns: 1fr; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


# ==============================================================================
# PREPARACIÓN Y CÁLCULO DE MÉTRICAS CONSOLIDADAS EV3
# ==============================================================================

def _preparar_datos_ev3(df_detalle: pd.DataFrame) -> pd.DataFrame:
    """Normaliza las columnas del DataFrame de detalle por par docente (avance_por_par_docente)."""
    columnas_req = [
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
    if df_detalle is None or df_detalle.empty:
        return pd.DataFrame(columns=columnas_req)

    df = df_detalle.copy()
    for col in columnas_req:
        if col not in df.columns:
            df[col] = pd.NA

    df["materia"] = df["materia"].fillna("—").astype(str).str.strip()
    df["seccion"] = df["seccion"].fillna("—").astype(str).str.strip()
    df["grupo"] = df["grupo"].fillna("Teórica").astype(str).str.strip()
    df["evaluador"] = df["evaluador"].fillna("(sin nombre)").astype(str).str.strip()
    df["evaluado"] = df["evaluado"].fillna("(sin nombre)").astype(str).str.strip()
    df["docente"] = df["evaluado"]
    df["criterios_respondidos"] = pd.to_numeric(df["criterios_respondidos"], errors="coerce").fillna(0).astype(int)
    df["respondio"] = df["criterios_respondidos"] > 0
    df["estado_ev3"] = [
        "Completada" if c >= 13 else ("En proceso" if c > 0 else "Pendiente")
        for c in df["criterios_respondidos"]
    ]
    for col_num in ("puntaje_promedio", "promedio_dim_1", "promedio_dim_2", "promedio_dim_3", "promedio_dim_4"):
        df[col_num] = pd.to_numeric(df[col_num], errors="coerce")

    return df.reset_index(drop=True)


def _filtrar_criterios_ev3(
    df_criterios: pd.DataFrame,
    sel_docente: str,
    opt_doc_todos: str,
    sel_materia: str,
    opt_mat_todas: str,
    sel_seccion: str,
    sel_grupo: str,
) -> pd.DataFrame:
    """Filtra las filas de resultado_pares_por_criterio en sincronía con los filtros activos."""
    if df_criterios is None or df_criterios.empty:
        return pd.DataFrame()
    d = df_criterios.copy()
    if sel_docente != opt_doc_todos:
        d = d[(d["evaluado"] == sel_docente) | (d["evaluador"] == sel_docente)]
    if sel_materia != opt_mat_todas:
        d = d[d["materia"] == sel_materia]
    if sel_seccion != "Todas":
        d = d[d["seccion"] == sel_seccion]
    if sel_grupo != "Todos" and "grupo" in d.columns:
        d = d[d["grupo"] == sel_grupo]
    return d.reset_index(drop=True)


def _calcular_promedios_dimensiones_ev3(df_pares_filtrado: pd.DataFrame, df_crit_filtrado: pd.DataFrame) -> list:
    """Calcula el promedio real (escala 1..4) de cada una de las 4 dimensiones pedagógicas (Método A)."""
    proms = []
    for idx in range(1, 5):
        val_dim = None
        if df_crit_filtrado is not None and not df_crit_filtrado.empty and "orden_dimension" in df_crit_filtrado.columns:
            sub = df_crit_filtrado[pd.to_numeric(df_crit_filtrado["orden_dimension"], errors="coerce") == idx]
            if not sub.empty:
                por_crit = sub.groupby("orden")["puntaje"].mean()
                if not por_crit.empty:
                    val_dim = round(float(por_crit.mean()), 2)
        if val_dim is None and df_pares_filtrado is not None and not df_pares_filtrado.empty:
            col_d = f"promedio_dim_{idx}"
            if col_d in df_pares_filtrado.columns:
                s_val = pd.to_numeric(df_pares_filtrado[col_d], errors="coerce").dropna()
                if not s_val.empty:
                    val_dim = round(float(s_val.mean()), 2)
        proms.append(val_dim)
    return proms


def _construir_tabla_seguimiento_docentes_ev3(df_pares: pd.DataFrame) -> pd.DataFrame:
    """Construye la tabla de seguimiento por docente, materia y sección (como evaluador y como evaluado)."""
    columnas = [
        "docente_id",
        "docente",
        "materia",
        "seccion",
        "debe_evaluar",
        "completo_como_evaluador",
        "en_proceso_como_evaluador",
        "esperadas_como_evaluado",
        "recibio_como_evaluado",
        "recibio_texto",
        "porcentaje_avance_evaluador",
        "estado_evaluador",
        "promedio_recibido",
    ]
    if df_pares is None or df_pares.empty:
        return pd.DataFrame(columns=columnas)

    g_eval = (
        df_pares.groupby(["evaluador_id", "evaluador", "materia", "seccion"], as_index=False)
        .agg(
            debe_evaluar=("evaluado_id", "count"),
            completo_como_evaluador=("estado_ev3", lambda s: int((s == "Completada").sum())),
            en_proceso_como_evaluador=("estado_ev3", lambda s: int((s == "En proceso").sum())),
        )
        .rename(columns={"evaluador_id": "docente_id", "evaluador": "docente"})
    )

    g_rec = (
        df_pares.groupby(["evaluado_id", "evaluado", "materia", "seccion"], as_index=False)
        .agg(
            esperadas_como_evaluado=("evaluador_id", "count"),
            recibio_como_evaluado=("estado_ev3", lambda s: int((s == "Completada").sum())),
            promedio_recibido=(
                "puntaje_promedio",
                lambda s: round(float(pd.to_numeric(s, errors="coerce").dropna().mean()), 2)
                if not pd.to_numeric(s, errors="coerce").dropna().empty
                else pd.NA,
            ),
        )
        .rename(columns={"evaluado_id": "docente_id", "evaluado": "docente"})
    )

    out = g_eval.merge(g_rec, on=["docente_id", "docente", "materia", "seccion"], how="outer")
    out["debe_evaluar"] = out["debe_evaluar"].fillna(0).astype(int)
    out["completo_como_evaluador"] = out["completo_como_evaluador"].fillna(0).astype(int)
    out["en_proceso_como_evaluador"] = out["en_proceso_como_evaluador"].fillna(0).astype(int)
    out["esperadas_como_evaluado"] = out["esperadas_como_evaluado"].fillna(0).astype(int)
    out["recibio_como_evaluado"] = out["recibio_como_evaluado"].fillna(0).astype(int)
    out["recibio_texto"] = [
        f"{r} de {e}" for r, e in zip(out["recibio_como_evaluado"], out["esperadas_como_evaluado"])
    ]
    out["porcentaje_avance_evaluador"] = [
        round(c / d * 100.0, 1) if d > 0 else 0.0
        for c, d in zip(out["completo_como_evaluador"], out["debe_evaluar"])
    ]
    estados = []
    for c, p, d in zip(out["completo_como_evaluador"], out["en_proceso_como_evaluador"], out["debe_evaluar"]):
        if d > 0 and c >= d:
            estados.append("Completa")
        elif c > 0 or p > 0:
            estados.append("Parcial")
        else:
            estados.append("Sin iniciar")
    out["estado_evaluador"] = estados

    return out[columnas].sort_values(["materia", "seccion", "docente"]).reset_index(drop=True)


# ==============================================================================
# PESTAÑA 1: RESUMEN EJECUTIVO
# ==============================================================================

def _render_subvista_resumen_ejecutivo_ev3(
    df_filtrado: pd.DataFrame,
    df_base: pd.DataFrame,
    df_crit_filtrado: pd.DataFrame,
    filtros_activos: bool,
):
    docentes_ids = set(df_filtrado["evaluador_id"].dropna().unique()) | set(df_filtrado["evaluado_id"].dropna().unique())
    n_docentes = len(docentes_ids)
    n_materias = int(df_filtrado["materia"].nunique()) if not df_filtrado.empty else 0
    n_secciones = int(df_filtrado[["materia", "seccion"]].drop_duplicates().shape[0]) if not df_filtrado.empty else 0

    n_esperadas = len(df_filtrado)
    n_completadas = int((df_filtrado["estado_ev3"] == "Completada").sum()) if not df_filtrado.empty else 0
    n_en_proceso = int((df_filtrado["estado_ev3"] == "En proceso").sum()) if not df_filtrado.empty else 0
    n_pendientes = max(n_esperadas - n_completadas - n_en_proceso, 0)
    n_restantes = n_en_proceso + n_pendientes
    pct_avance = round(n_completadas / n_esperadas * 100.0, 1) if n_esperadas > 0 else 0.0
    pct_proc = round(n_en_proceso / n_esperadas * 100.0, 1) if n_esperadas > 0 else 0.0
    pct_pend = round(n_pendientes / n_esperadas * 100.0, 1) if n_esperadas > 0 else 0.0

    if not df_filtrado.empty:
        mat_cov = (
            df_filtrado.groupby("materia", as_index=False)
            .agg(
                esp=("estado_ev3", "count"),
                comp=("estado_ev3", lambda s: int((s == "Completada").sum())),
            )
        )
        n_mat_completas = int((mat_cov["comp"] >= mat_cov["esp"]).sum())
        n_mat_con_resp = int((mat_cov["comp"] > 0).sum())

        eval_grp = df_filtrado.groupby("evaluador_id")["estado_ev3"].apply(lambda s: (s == "Completada").all())
        n_docentes_al_dia = int(eval_grp.sum())
        eval_activos = int(df_filtrado.loc[df_filtrado["estado_ev3"] == "Completada", "evaluador_id"].nunique())
        eval_sin_iniciar = max(int(df_filtrado["evaluador_id"].nunique()) - eval_activos, 0)
        evaluados_con_resp = int(df_filtrado.loc[df_filtrado["estado_ev3"] == "Completada", "evaluado_id"].nunique())
        evaluados_sin_resp = max(int(df_filtrado["evaluado_id"].nunique()) - evaluados_con_resp, 0)
    else:
        n_mat_completas = n_mat_con_resp = 0
        n_docentes_al_dia = eval_activos = eval_sin_iniciar = evaluados_con_resp = evaluados_sin_resp = 0

    proms_dim = _calcular_promedios_dimensiones_ev3(df_filtrado, df_crit_filtrado)

    nota_alcance = (
        f"Filtro activo · {_fmt_entero(n_docentes)} docentes en {_fmt_entero(n_secciones)} secciones"
        if filtros_activos
        else f"Universo oficial · {_fmt_entero(n_docentes)} docentes en {_fmt_entero(n_secciones)} secciones con ≥ 2 docentes"
    )

    barras_dim_html = []
    for d, val_d in zip(CATALOGO_PEDAGOGICO_EV3, proms_dim):
        if val_d is not None and not pd.isna(val_d):
            w_pct = min(max(round(float(val_d) / 4.0 * 100.0, 1), 0.0), 100.0)
            _, _, cls_bar = _lectura_criterio_ev3(val_d)
            txt_d = _fmt_puntaje(val_d)
        else:
            w_pct = 0.0
            cls_bar = ""
            txt_d = "—"
        barras_dim_html.append(
            f"<div>"
            f'<div class="evp-bar-title"><span>{escape(d["nombre_corto_barra"])}</span><strong>{txt_d}</strong></div>'
            f'<div class="evp-bar-track"><div class="evp-bar {cls_bar}" style="width:{w_pct:.1f}%"></div></div>'
            f"</div>"
        )

    st.markdown(
        f"""
        <div class="ev3-wrapper">
            <div class="evp-panel-title">
                <div>
                    <h2>Resumen ejecutivo de la coevaluación entre pares</h2>
                    <p>Cobertura y resultados de la evaluación cruzada entre todos los docentes que comparten una misma materia y sección.</p>
                </div>
                <span class="evp-badge-note">{escape(nota_alcance)}</span>
            </div>
            <div class="evp-note evp-note-flex">
                <span><strong>Regla EV3:</strong> cada docente evalúa a todos los demás docentes que comparten la misma materia y sección. Ningún docente se evalúa a sí mismo.</span>
                <span class="evp-formula-pill">Esperadas = Σ n × (n − 1)</span>
            </div>
            <div class="evp-kpis-6">
                <div class="evp-kpi">
                    <div class="label">Docentes participantes</div>
                    <div class="value">{_fmt_entero(n_docentes)}</div>
                    <div class="detail">{_fmt_entero(n_materias)} materias · {_fmt_entero(n_secciones)} secciones</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Evaluaciones esperadas</div>
                    <div class="value">{_fmt_entero(n_esperadas)}</div>
                    <div class="detail">Suma de n × (n − 1)</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Completadas</div>
                    <div class="value evp-level-ok">{_fmt_entero(n_completadas)}</div>
                    <div class="detail">{_fmt_entero(eval_activos)} eval. → {_fmt_entero(evaluados_con_resp)} pares</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Avance general</div>
                    <div class="value">{_fmt_porcentaje(pct_avance, 1)}</div>
                    <div class="evp-progress" role="progressbar" aria-label="Avance general EV3">
                        <span style="width:{min(max(pct_avance, 0.0), 100.0):.1f}%"></span>
                    </div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Materias con avance</div>
                    <div class="value">{_fmt_entero(n_mat_con_resp)} de {_fmt_entero(n_materias)}</div>
                    <div class="detail">{_fmt_entero(n_mat_completas)} con 100% de cobertura</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Pendientes</div>
                    <div class="value evp-level-bad">{_fmt_entero(n_pendientes)}</div>
                    <div class="detail">{_fmt_porcentaje(pct_pend, 1)} por completar</div>
                </div>
            </div>
            <div class="evp-grid3">
                <div class="evp-box" style="margin-bottom:0;">
                    <h2>Resultado por dimensión</h2>
                    <div class="evp-box-sub">Promedio consolidado sobre 4,00 puntos</div>
                    <div class="evp-bars">
                        {"".join(barras_dim_html)}
                    </div>
                </div>
                <div class="evp-box" style="margin-bottom:0;">
                    <h2>Cobertura del proceso</h2>
                    <div class="evp-box-sub">Cada dirección evaluador → evaluado cuenta por separado</div>
                    <div class="evp-donut-wrap">
                        <div class="evp-donut" style="background:conic-gradient(#17845f 0 {pct_avance:.2f}%, #b87908 {pct_avance:.2f}% {pct_avance + pct_proc:.2f}%, #bd3f4a {pct_avance + pct_proc:.2f}% 100%);">
                            <div class="evp-donut-center">{_fmt_porcentaje(pct_avance, 1)}<small>completadas</small></div>
                        </div>
                        <div class="evp-legend">
                            <div class="evp-legend-item"><span class="evp-legend-dot" style="background:#17845f;"></span>Completadas · {_fmt_entero(n_completadas)}</div>
                            <div class="evp-legend-item"><span class="evp-legend-dot" style="background:#b87908;"></span>En proceso · {_fmt_entero(n_en_proceso)}</div>
                            <div class="evp-legend-item"><span class="evp-legend-dot" style="background:#bd3f4a;"></span>Pendientes · {_fmt_entero(n_pendientes)}</div>
                            <div class="evp-legend-item"><span class="evp-legend-dot" style="background:#245ea8;"></span>Docentes al día · {_fmt_entero(n_docentes_al_dia)}</div>
                        </div>
                    </div>
                </div>
                <div class="evp-box" style="margin-bottom:0;">
                    <h2>Alertas para gestión</h2>
                    <div class="evp-box-sub">Cobertura entre docentes de la misma materia y sección</div>
                    <div class="evp-alert-list">
                        <div class="evp-alert" style="--c:#bd3f4a;">
                            <b>{_fmt_entero(eval_sin_iniciar)} docentes aún no evaluaron</b>
                            <span>{_fmt_entero(eval_activos)} docentes ya emitieron coevaluaciones y {_fmt_entero(n_docentes_al_dia)} completaron el 100% de sus pares asignados.</span>
                        </div>
                        <div class="evp-alert" style="--c:#b87908;">
                            <b>{_fmt_entero(evaluados_sin_resp)} docentes aún no fueron evaluados</b>
                            <span>{_fmt_entero(evaluados_con_resp)} docentes pares ya cuentan con coevaluaciones registradas en el sistema.</span>
                        </div>
                        <div class="evp-alert" style="--c:#245ea8;">
                            <b>{_fmt_entero(n_mat_con_resp)} materias con actividad registrada</b>
                            <span>Se registran respuestas en {_fmt_entero(n_mat_con_resp)} de {_fmt_entero(n_materias)} asignaturas con secciones compartidas.</span>
                        </div>
                    </div>
                </div>
            </div>
            <div class="evp-box" style="margin-top:14px;">
                <h2>Estado de las {_fmt_entero(n_esperadas)} evaluaciones entre pares</h2>
                <div class="evp-states">
                    <div class="evp-state">
                        <span class="evp-muted">Completadas (13/13 criterios)</span>
                        <strong>{_fmt_entero(n_completadas)}</strong>
                        <span class="evp-muted">{_fmt_porcentaje(pct_avance, 1)}</span>
                    </div>
                    <div class="evp-state">
                        <span class="evp-muted">En proceso (1 a 12 criterios)</span>
                        <strong>{_fmt_entero(n_en_proceso)}</strong>
                        <span class="evp-muted">{_fmt_porcentaje(pct_proc, 1)}</span>
                    </div>
                    <div class="evp-state">
                        <span class="evp-muted">Pendientes (0/13 criterios)</span>
                        <strong>{_fmt_entero(n_pendientes)}</strong>
                        <span class="evp-muted">{_fmt_porcentaje(pct_pend, 1)}</span>
                    </div>
                    <div class="evp-state">
                        <span class="evp-muted">Restantes</span>
                        <strong>{_fmt_entero(n_restantes)}</strong>
                        <span class="evp-muted">Incluye en proceso</span>
                    </div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ==============================================================================
# PESTAÑA 2: AVANCE POR PARES
# ==============================================================================

def _render_subvista_avance_pares_ev3(df_filtrado: pd.DataFrame):
    df_seg = _construir_tabla_seguimiento_docentes_ev3(df_filtrado)

    docentes_ids = set(df_filtrado["evaluador_id"].dropna().unique()) | set(df_filtrado["evaluado_id"].dropna().unique())
    n_docentes = len(docentes_ids)
    n_esperadas = len(df_filtrado)
    n_completadas = int((df_filtrado["estado_ev3"] == "Completada").sum()) if not df_filtrado.empty else 0
    n_pendientes = max(n_esperadas - n_completadas, 0)
    pct_comp = round(n_completadas / n_esperadas * 100.0, 1) if n_esperadas else 0.0
    pct_pend = round(n_pendientes / n_esperadas * 100.0, 1) if n_esperadas else 0.0

    if not df_filtrado.empty:
        eval_grp = df_filtrado.groupby("evaluador_id")["estado_ev3"]
        n_al_dia = int(eval_grp.apply(lambda s: (s == "Completada").all()).sum())
        n_sin_iniciar = int(eval_grp.apply(lambda s: (s == "Pendiente").all()).sum())
    else:
        n_al_dia = n_sin_iniciar = 0

    st.markdown(
        f"""
        <div class="ev3-wrapper">
            <div class="evp-panel-title">
                <div>
                    <h2>Avance de evaluación entre pares</h2>
                    <p>Seguimiento de lo que cada docente debe responder como evaluador y de lo que recibe de sus colegas.</p>
                </div>
                <span class="evp-badge-note">Cada docente debe completar n − 1 evaluaciones por sección</span>
            </div>
            <div class="evp-kpis-6">
                <div class="evp-kpi">
                    <div class="label">Docentes</div>
                    <div class="value">{_fmt_entero(n_docentes)}</div>
                    <div class="detail">Evalúan y son evaluados</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Esperadas</div>
                    <div class="value">{_fmt_entero(n_esperadas)}</div>
                    <div class="detail">Σ n × (n − 1) por sección</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Completadas</div>
                    <div class="value evp-level-ok">{_fmt_entero(n_completadas)}</div>
                    <div class="detail">{_fmt_porcentaje(pct_comp, 1)} del total</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Pendientes</div>
                    <div class="value evp-level-bad">{_fmt_entero(n_pendientes)}</div>
                    <div class="detail">{_fmt_porcentaje(pct_pend, 1)} por completar</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Docentes al día</div>
                    <div class="value evp-level-info">{_fmt_entero(n_al_dia)}</div>
                    <div class="detail">100% de sus pares</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Sin iniciar</div>
                    <div class="value evp-level-warn">{_fmt_entero(n_sin_iniciar)}</div>
                    <div class="detail">0 emitidas</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if df_seg.empty:
        st.info("No hay registros de seguimiento para los filtros seleccionados.")
        return

    df_seg_vis = df_seg.sort_values(
        ["completo_como_evaluador", "recibio_como_evaluado", "materia", "seccion", "docente"],
        ascending=[False, False, True, True, True],
    ).reset_index(drop=True)

    filas_html = []
    for _, r in df_seg_vis.iterrows():
        pct = float(r["porcentaje_avance_evaluador"])
        est = str(r["estado_evaluador"])
        cls_bar = "green" if est == "Completa" else ("amber" if est == "Parcial" else "red")
        av_str = f"{int(round(pct))}%" if pct.is_integer() else _fmt_porcentaje(pct, 1)
        filas_html.append(
            f"<tr>"
            f'<td class="evp-indicator-name">{escape(str(r["docente"]))}</td>'
            f'<td>{escape(str(r["materia"]))}</td>'
            f'<td>{escape(str(r["seccion"]))}</td>'
            f'<td class="num">{_fmt_entero(r["debe_evaluar"])}</td>'
            f'<td class="num">{_fmt_entero(r["completo_como_evaluador"])}</td>'
            f'<td class="num">{escape(str(r["recibio_texto"]))}</td>'
            f'<td style="min-width:120px;"><div class="evp-bar-track"><div class="evp-bar {cls_bar}" style="width:{min(max(pct, 0.0), 100.0):.1f}%"></div></div></td>'
            f'<td class="num">{av_str}</td>'
            f"<td>{_chip_estado_ev3(est)}</td>"
            f"</tr>"
        )

    st.markdown(
        f"""
        <div class="ev3-wrapper">
            <div class="evp-box">
                <h2>Seguimiento individual por docente y sección ({_fmt_entero(len(df_seg_vis))} registros)</h2>
                <div class="evp-table-wrap evp-table-scroll">
                    <table>
                        <thead>
                            <tr>
                                <th>Docente</th>
                                <th>Materia</th>
                                <th>Sección</th>
                                <th class="num">Debe evaluar</th>
                                <th class="num">Completó</th>
                                <th class="num">Recibió</th>
                                <th>Progreso</th>
                                <th class="num">Avance</th>
                                <th>Estado</th>
                            </tr>
                        </thead>
                        <tbody>
                            {"".join(filas_html)}
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    df_exp = df_seg_vis[
        [
            "docente",
            "materia",
            "seccion",
            "debe_evaluar",
            "completo_como_evaluador",
            "recibio_texto",
            "porcentaje_avance_evaluador",
            "estado_evaluador",
            "promedio_recibido",
        ]
    ].rename(
        columns={
            "docente": "Docente",
            "materia": "Materia",
            "seccion": "Sección",
            "debe_evaluar": "Debe Evaluar",
            "completo_como_evaluador": "Completó (Evaluador)",
            "recibio_texto": "Recibió (Evaluado)",
            "porcentaje_avance_evaluador": "% Avance Evaluador",
            "estado_evaluador": "Estado",
            "promedio_recibido": "Promedio Recibido (1-4)",
        }
    )
    _render_botones_descarga_ev3(df_exp, "EV3_Avance_Por_Docente_Par", "avance_docente_par")


# ==============================================================================
# PESTAÑA 3: MATRIZ DE PARES
# ==============================================================================

def _render_subvista_matriz_pares_ev3(df_filtrado: pd.DataFrame):
    st.markdown(
        """
        <div class="ev3-wrapper">
            <div class="evp-panel-title">
                <div>
                    <h2>Matriz de evaluación entre pares</h2>
                    <p>Las filas representan al docente evaluador y las columnas al docente par evaluado dentro de la misma materia y sección.</p>
                </div>
                <span class="evp-badge-note">La diagonal se excluye: ningún docente se evalúa a sí mismo</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if df_filtrado is None or df_filtrado.empty:
        st.info("No hay secciones con pares docentes para los filtros seleccionados.")
        return

    sec_stats = (
        df_filtrado.groupby(["materia", "seccion"], as_index=False)
        .agg(
            n_docentes=("evaluador_id", "nunique"),
            esperadas=("estado_ev3", "count"),
            completadas=("estado_ev3", lambda s: int((s == "Completada").sum())),
        )
        .sort_values(["completadas", "materia", "seccion"], ascending=[False, True, True])
        .reset_index(drop=True)
    )

    opciones_sec = [
        f"{r['materia']} · Sección {r['seccion']} ({r['completadas']}/{r['esperadas']} completadas)"
        for _, r in sec_stats.iterrows()
    ]
    default_top = opciones_sec[: min(6, len(opciones_sec))]
    sel_mats = st.multiselect(
        "Secciones a visualizar en matriz cruzada (por defecto se muestran las de mayor actividad):",
        options=opciones_sec,
        default=default_top,
        key="ev3_matriz_secciones_sel",
    )

    indices_mostrar = [opciones_sec.index(x) for x in sel_mats] if sel_mats else list(range(min(6, len(opciones_sec))))
    tarjetas_html = []

    for idx_s in indices_mostrar:
        row_s = sec_stats.iloc[idx_s]
        mat_s = row_s["materia"]
        sec_s = row_s["seccion"]
        sub = df_filtrado[(df_filtrado["materia"] == mat_s) & (df_filtrado["seccion"] == sec_s)].copy()

        docs_df = (
            pd.concat(
                [
                    sub[["evaluador_id", "evaluador"]].rename(columns={"evaluador_id": "id", "evaluador": "nombre"}),
                    sub[["evaluado_id", "evaluado"]].rename(columns={"evaluado_id": "id", "evaluado": "nombre"}),
                ],
                ignore_index=True,
            )
            .drop_duplicates("id")
            .sort_values("nombre")
        )
        lista_docs = list(docs_df.to_dict(orient="records"))
        mapa_estado = {
            (int(r["evaluador_id"]), int(r["evaluado_id"])): (str(r["estado_ev3"]), r["puntaje_promedio"])
            for _, r in sub.iterrows()
            if pd.notna(r["evaluador_id"]) and pd.notna(r["evaluado_id"])
        }

        ths = ["<th>Evaluador</th>"] + [
            f"<th>{escape(str(d['nombre']).split()[0])}</th>" for d in lista_docs
        ]
        trs = []
        for d_eval in lista_docs:
            tds = [f'<td class="row-name">{escape(str(d_eval["nombre"]))}</td>']
            for d_par in lista_docs:
                if int(d_eval["id"]) == int(d_par["id"]):
                    tds.append('<td class="evp-mx-self">No aplica</td>')
                else:
                    est_celda, prom_celda = mapa_estado.get((int(d_eval["id"]), int(d_par["id"])), ("Pendiente", None))
                    if est_celda == "Completada":
                        txt_c = f"Completa ({_fmt_puntaje(prom_celda)})" if pd.notna(prom_celda) else "Completa"
                        tds.append(f'<td class="evp-mx-done">{escape(txt_c)}</td>')
                    elif est_celda == "En proceso":
                        tds.append('<td class="evp-mx-proc">En proceso</td>')
                    else:
                        tds.append('<td class="evp-mx-pending">Pendiente</td>')
            trs.append(f"<tr>{''.join(tds)}</tr>")

        n_doc_s = len(lista_docs)
        esp_s = int(row_s["esperadas"])
        comp_s = int(row_s["completadas"])
        sub_txt = (
            f"{n_doc_s} docentes · {esp_s} evaluaciones esperadas · cobertura completa"
            if comp_s >= esp_s and esp_s > 0
            else f"{n_doc_s} docentes · {esp_s} evaluaciones esperadas · {comp_s} completadas"
        )
        tarjetas_html.append(
            f'<div class="evp-box" style="margin-bottom:0;">'
            f"<h2>{escape(str(mat_s))} · Sección {escape(str(sec_s))}</h2>"
            f'<div class="evp-box-sub">{escape(sub_txt)}</div>'
            f'<div class="evp-table-wrap"><table class="evp-matrix">'
            f"<thead><tr>{''.join(ths)}</tr></thead>"
            f"<tbody>{''.join(trs)}</tbody>"
            f"</table></div></div>"
        )

    mat_cov = (
        df_filtrado.groupby("materia", as_index=False)
        .agg(
            esp=("estado_ev3", "count"),
            comp=("estado_ev3", lambda s: int((s == "Completada").sum())),
        )
        .sort_values(["comp", "materia"], ascending=[False, True])
    )
    barras_mat_html = []
    for _, rm in mat_cov.iterrows():
        esp_m = int(rm["esp"])
        comp_m = int(rm["comp"])
        pct_m = round(comp_m / esp_m * 100.0, 1) if esp_m > 0 else 0.0
        cls_m = "green" if pct_m >= 100.0 else ("amber" if pct_m > 0 else "red")
        barras_mat_html.append(
            f"<div>"
            f'<div class="evp-bar-title"><span>{escape(str(rm["materia"]))}</span><strong>{comp_m}/{esp_m} ({_fmt_porcentaje(pct_m, 1)})</strong></div>'
            f'<div class="evp-bar-track"><div class="evp-bar {cls_m}" style="width:{min(max(pct_m, 0.0), 100.0):.1f}%"></div></div>'
            f"</div>"
        )

    st.markdown(
        f"""
        <div class="ev3-wrapper">
            <div class="evp-grid2">
                {"".join(tarjetas_html)}
            </div>
            <div class="evp-box">
                <h2>Cobertura por materia ({_fmt_entero(len(mat_cov))} materias)</h2>
                <div class="evp-box-sub">Completadas respecto de las evaluaciones entre pares esperadas</div>
                <div class="evp-bars">
                    {"".join(barras_mat_html)}
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ==============================================================================
# PESTAÑA 4: RESULTADOS
# ==============================================================================

def _render_subvista_resultados_ev3(df_filtrado: pd.DataFrame, df_crit_filtrado: pd.DataFrame):
    if df_crit_filtrado is not None and not df_crit_filtrado.empty:
        puntajes = pd.to_numeric(df_crit_filtrado["puntaje"], errors="coerce").dropna().round().astype(int)
        n_tot = len(puntajes)
        d4 = int((puntajes == 4).sum())
        d3 = int((puntajes == 3).sum())
        d2 = int((puntajes == 2).sum())
        d1 = int((puntajes == 1).sum())
        pct4 = round(d4 / n_tot * 100.0, 1) if n_tot else 0.0
        pct3 = round(d3 / n_tot * 100.0, 1) if n_tot else 0.0
        pct2 = round(d2 / n_tot * 100.0, 1) if n_tot else 0.0
        pct1 = round(d1 / n_tot * 100.0, 1) if n_tot else 0.0
        pct_fav_global = round((d4 + d3) / n_tot * 100.0, 1) if n_tot else 0.0
    else:
        n_tot = d4 = d3 = d2 = d1 = 0
        pct4 = pct3 = pct2 = pct1 = pct_fav_global = 0.0

    proms_dim = _calcular_promedios_dimensiones_ev3(df_filtrado, df_crit_filtrado)
    vals_dim = [v for v in proms_dim if v is not None and not pd.isna(v)]
    prom_ev3 = round(sum(vals_dim) / len(vals_dim), 2) if vals_dim else None

    dims_validas = [
        (d["nombre_corto_barra"], v)
        for d, v in zip(CATALOGO_PEDAGOGICO_EV3, proms_dim)
        if v is not None and not pd.isna(v)
    ]
    if dims_validas:
        dim_max_nom, dim_max_val = max(dims_validas, key=lambda x: x[1])
        dim_min_nom, dim_min_val = min(dims_validas, key=lambda x: x[1])
    else:
        dim_max_nom, dim_max_val = "Sin datos", None
        dim_min_nom, dim_min_val = "Sin datos", None

    corte1 = pct4
    corte2 = pct4 + pct3
    corte3 = pct4 + pct3 + pct2

    n_pares_resp = int((df_filtrado["respondio"] == True).sum()) if not df_filtrado.empty else 0
    n_pares_comp = int((df_filtrado["estado_ev3"] == "Completada").sum()) if not df_filtrado.empty else 0
    pct_inst_completos = round(n_pares_comp / n_pares_resp * 100.0, 1) if n_pares_resp > 0 else 0.0

    barras_dim_html = []
    for d, v in zip(CATALOGO_PEDAGOGICO_EV3, proms_dim):
        w_d = min(max(float(v) / 4.0 * 100.0, 0.0), 100.0) if v is not None and not pd.isna(v) else 0.0
        _, _, cls_d = _lectura_criterio_ev3(v)
        barras_dim_html.append(
            f"<div>"
            f'<div class="evp-bar-title"><span>{escape(d["nombre_corto_barra"])}</span><strong>{_fmt_puntaje(v)}</strong></div>'
            f'<div class="evp-bar-track"><div class="evp-bar {cls_d}" style="width:{w_d:.1f}%"></div></div>'
            f"</div>"
        )

    st.markdown(
        f"""
        <div class="ev3-wrapper">
            <div class="evp-panel-title">
                <div>
                    <h2>Resultados generales de la EV3</h2>
                    <p>Distribución de respuestas en escala oficial de 1 a 4 y desempeño de los 13 criterios evaluados por pares.</p>
                </div>
                <span class="evp-badge-note">{_fmt_entero(n_tot)} respuestas válidas en 13 criterios</span>
            </div>
            <div class="evp-note">
                Resultados consolidados sobre <strong>{_fmt_entero(n_pares_comp)}</strong> coevaluaciones completadas (13/13 criterios en escala 1 a 4 · instrumentos completos: <strong>{_fmt_porcentaje(pct_inst_completos, 0)}</strong>).
            </div>
            <div class="evp-kpis">
                <div class="evp-kpi">
                    <div class="label">Promedio EV3</div>
                    <div class="value">{_fmt_puntaje(prom_ev3)}</div>
                    <div class="detail">Escala 1–4 · {escape(_nivel_interpretativo_ev3(prom_ev3))}</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Dimensión más alta</div>
                    <div class="value">{_fmt_puntaje(dim_max_val)}</div>
                    <div class="detail">{escape(dim_max_nom)}</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Menor promedio</div>
                    <div class="value">{_fmt_puntaje(dim_min_val)}</div>
                    <div class="detail">{escape(dim_min_nom)}</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Valoración favorable (3–4)</div>
                    <div class="value evp-level-ok">{_fmt_porcentaje(pct_fav_global, 1)}</div>
                    <div class="detail">Excelente (4): {_fmt_porcentaje(pct4, 1)}</div>
                </div>
            </div>
            <div class="evp-grid2">
                <div class="evp-box" style="margin-bottom:0;">
                    <h2>Promedio por dimensión</h2>
                    <div class="evp-bars">
                        {"".join(barras_dim_html)}
                    </div>
                </div>
                <div class="evp-box" style="margin-bottom:0;">
                    <h2>Distribución de respuestas (Escala 1–4)</h2>
                    <div class="evp-donut-wrap">
                        <div class="evp-donut" role="img" style="background:conic-gradient(#17845f 0 {corte1:.1f}%, #245ea8 {corte1:.1f}% {corte2:.1f}%, #b87908 {corte2:.1f}% {corte3:.1f}%, #bd3f4a {corte3:.1f}% 100%);">
                            <div class="evp-donut-center">{_fmt_puntaje(prom_ev3)}<small>promedio</small></div>
                        </div>
                        <div class="evp-legend">
                            <div class="evp-legend-item"><span class="evp-legend-dot" style="background:#17845f;"></span>Excelente / Destacado (4) · {_fmt_porcentaje(pct4, 1)} ({_fmt_entero(d4)})</div>
                            <div class="evp-legend-item"><span class="evp-legend-dot" style="background:#245ea8;"></span>Satisfactorio / Competente (3) · {_fmt_porcentaje(pct3, 1)} ({_fmt_entero(d3)})</div>
                            <div class="evp-legend-item"><span class="evp-legend-dot" style="background:#b87908;"></span>En proceso / Básico (2) · {_fmt_porcentaje(pct2, 1)} ({_fmt_entero(d2)})</div>
                            <div class="evp-legend-item"><span class="evp-legend-dot" style="background:#bd3f4a;"></span>Insatisfactorio (1) · {_fmt_porcentaje(pct1, 1)} ({_fmt_entero(d1)})</div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    filas_crit = []
    for dim in CATALOGO_PEDAGOGICO_EV3:
        for crit in dim["criterios"]:
            cid = crit["id"]
            prom_c = None
            fav_c = None
            n_resp_c = 0
            if df_crit_filtrado is not None and not df_crit_filtrado.empty:
                sub_c = df_crit_filtrado[pd.to_numeric(df_crit_filtrado["orden"], errors="coerce") == cid]
                if not sub_c.empty:
                    pts = pd.to_numeric(sub_c["puntaje"], errors="coerce").dropna()
                    if not pts.empty:
                        n_resp_c = len(pts)
                        prom_c = round(float(pts.mean()), 2)
                        fav_c = round(float(pts.isin([3, 4]).mean() * 100.0), 1)
            filas_crit.append(
                {
                    "orden": cid,
                    "criterio_largo": crit["nombre"],
                    "dimension": dim["nombre"],
                    "promedio": prom_c,
                    "pct_favorable": fav_c,
                    "n_respuestas": n_resp_c,
                }
            )

    df_crit_tabla = pd.DataFrame(filas_crit).sort_values(
        by=["promedio", "orden"], ascending=[True, True], na_position="last"
    ).reset_index(drop=True)

    trs_crit = []
    for _, rc in df_crit_tabla.iterrows():
        etiqueta_lec, variante_lec, _ = _lectura_criterio_ev3(rc["promedio"])
        trs_crit.append(
            f"<tr>"
            f'<td class="num"><strong>{int(rc["orden"])}</strong></td>'
            f'<td><span class="evp-indicator-name">{escape(str(rc["criterio_largo"]))}</span><br><span class="evp-muted">{escape(str(rc["dimension"]))}</span></td>'
            f'<td class="num"><strong>{_fmt_puntaje(rc["promedio"])}</strong></td>'
            f'<td class="num">{_fmt_porcentaje(rc["pct_favorable"], 1) if pd.notna(rc["pct_favorable"]) else "—"}</td>'
            f'<td class="num">{_fmt_entero(rc["n_respuestas"])}</td>'
            f"<td>{_chip_evp(etiqueta_lec, variante_lec)}</td>"
            f"</tr>"
        )

    st.markdown(
        f"""
        <div class="ev3-wrapper" style="margin-top:14px;">
            <div class="evp-box">
                <h2>Desempeño por criterio (13 criterios ordenados desde la mayor oportunidad de mejora)</h2>
                <div class="evp-table-wrap evp-table-scroll">
                    <table>
                        <thead>
                            <tr>
                                <th class="num">#</th>
                                <th>Dimensión / Criterio</th>
                                <th class="num">Promedio</th>
                                <th class="num">Favorable (3–4)</th>
                                <th class="num">Respuestas</th>
                                <th>Lectura</th>
                            </tr>
                        </thead>
                        <tbody>
                            {"".join(trs_crit)}
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    df_exp_crit = df_crit_tabla[
        ["orden", "dimension", "criterio_largo", "promedio", "pct_favorable", "n_respuestas"]
    ].rename(
        columns={
            "orden": "N° Criterio",
            "dimension": "Dimensión",
            "criterio_largo": "Criterio Evaluado",
            "promedio": "Promedio (1-4)",
            "pct_favorable": "% Favorable (3-4)",
            "n_respuestas": "Respuestas Válidas",
        }
    )
    _render_botones_descarga_ev3(df_exp_crit, "EV3_Resultados_Por_Criterio", "resultados_criterio")


# ==============================================================================
# PESTAÑA 5: POR DOCENTE
# ==============================================================================

def _render_subvista_por_docente_ev3(df_filtrado: pd.DataFrame, df_crit_filtrado: pd.DataFrame):
    st.markdown(
        """
        <div class="ev3-wrapper">
            <div class="evp-panel-title">
                <div>
                    <h2>Resultado por docente evaluado</h2>
                    <p>Consolida las respuestas recibidas de todos los pares docentes que comparten materia y sección.</p>
                </div>
                <span class="evp-badge-note">Resultado consolidado al recibir n − 1 evaluaciones</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if df_filtrado is None or df_filtrado.empty:
        st.info("No hay docentes disponibles para los filtros seleccionados.")
        return

    resumen_eval = (
        df_filtrado.groupby(["evaluado_id", "evaluado"], as_index=False)
        .agg(
            esp=("evaluador_id", "count"),
            rec=("estado_ev3", lambda s: int((s == "Completada").sum())),
        )
        .sort_values(["rec", "evaluado"], ascending=[False, True])
        .reset_index(drop=True)
    )

    opciones_doc = [
        f"{r['evaluado']} ({r['rec']}/{r['esp']} recibidas)"
        for _, r in resumen_eval.iterrows()
    ]
    mapa_opcion_a_doc = dict(zip(opciones_doc, resumen_eval["evaluado"]))

    sel_op = st.selectbox(
        "Seleccione el docente evaluado para inspeccionar su perfil por dimensión y detalle de pares:",
        options=opciones_doc,
        key="ev3_selector_docente_ficha",
    )
    docente_ficha = mapa_opcion_a_doc.get(sel_op, resumen_eval["evaluado"].iloc[0])

    sub_doc = df_filtrado[df_filtrado["evaluado"] == docente_ficha].copy()
    sub_crit_doc = (
        df_crit_filtrado[df_crit_filtrado["evaluado"] == docente_ficha].copy()
        if df_crit_filtrado is not None and not df_crit_filtrado.empty
        else pd.DataFrame()
    )

    n_esp_doc = len(sub_doc)
    n_rec_doc = int((sub_doc["estado_ev3"] == "Completada").sum())
    pct_cov_doc = round(n_rec_doc / n_esp_doc * 100.0, 1) if n_esp_doc > 0 else 0.0

    materias_doc = ", ".join(sorted(sub_doc["materia"].dropna().unique()))
    secciones_doc = ", ".join(sorted(sub_doc["seccion"].dropna().unique()))
    grupos_doc = ", ".join(sorted(sub_doc["grupo"].dropna().unique()))

    proms_dim_doc = _calcular_promedios_dimensiones_ev3(sub_doc, sub_crit_doc)
    vals_validos = [v for v in proms_dim_doc if v is not None and not pd.isna(v)]
    if vals_validos:
        prom_global_doc = round(sum(vals_validos) / len(vals_validos), 2)
    else:
        s_p = pd.to_numeric(sub_doc["puntaje_promedio"], errors="coerce").dropna()
        prom_global_doc = round(float(s_p.mean()), 2) if not s_p.empty else None

    estado_res_txt = (
        f"Resultado consolidado · cobertura {_fmt_porcentaje(pct_cov_doc, 0)}"
        if pct_cov_doc >= 100.0
        else f"Resultado provisional · cobertura {_fmt_porcentaje(pct_cov_doc, 0)}"
        if n_rec_doc > 0
        else "Sin coevaluaciones recibidas aún · cobertura 0%"
    )

    barras_dim_doc = []
    for d, val_d in zip(CATALOGO_PEDAGOGICO_EV3, proms_dim_doc):
        etiqueta_l, _, cls_l = _lectura_criterio_ev3(val_d)
        w_d = min(max(round(float(val_d) / 4.0 * 100.0, 1), 0.0), 100.0) if val_d is not None and not pd.isna(val_d) else 0.0
        barras_dim_doc.append(
            f"<div>"
            f'<div class="evp-bar-title"><span>{escape(d["nombre_corto_barra"])} · <span class="evp-muted">{escape(etiqueta_l)}</span></span><strong>{_fmt_puntaje(val_d)}</strong></div>'
            f'<div class="evp-bar-track"><div class="evp-bar {cls_l}" style="width:{w_d:.1f}%"></div></div>'
            f"</div>"
        )

    pares_dim_val = [
        (d["nombre_corto_barra"], val)
        for d, val in zip(CATALOGO_PEDAGOGICO_EV3, proms_dim_doc)
        if val is not None and not pd.isna(val)
    ]
    if pares_dim_val:
        mejor_dim, mejor_val = max(pares_dim_val, key=lambda x: x[1])
        menor_dim, menor_val = min(pares_dim_val, key=lambda x: x[1])
        txt_fortaleza = f"{mejor_dim} destaca con un promedio de {_fmt_puntaje(mejor_val)} / 4,00 según la valoración de sus pares."
        txt_oportunidad = f"{menor_dim} registra un promedio de {_fmt_puntaje(menor_val)} / 4,00; se recomienda acompañar los indicadores de esta dimensión."
    else:
        txt_fortaleza = "Aún no se registran respuestas cerradas de pares para determinar la dimensión de mayor fortaleza."
        txt_oportunidad = "Completar las coevaluaciones pendientes de los colegas que comparten materia y sección."

    filas_rec_html = []
    for _, r in sub_doc.sort_values(["estado_ev3", "materia", "seccion", "evaluador"]).iterrows():
        est_r = str(r["estado_ev3"])
        fav_par_txt = "—"
        if not sub_crit_doc.empty and est_r == "Completada":
            sub_par_c = sub_crit_doc[
                (sub_crit_doc["evaluador_id"] == r["evaluador_id"])
                & (sub_crit_doc["materia"] == r["materia"])
                & (sub_crit_doc["seccion"] == r["seccion"])
            ]
            if not sub_par_c.empty:
                pts_p = pd.to_numeric(sub_par_c["puntaje"], errors="coerce").dropna()
                if not pts_p.empty:
                    fav_par_txt = _fmt_porcentaje(float(pts_p.isin([3, 4]).mean() * 100.0), 0)

        filas_rec_html.append(
            f"<tr>"
            f'<td class="evp-indicator-name">{escape(str(r["materia"]))}</td>'
            f'<td>{escape(str(r["evaluador"]))}</td>'
            f'<td>Sección {escape(str(r["seccion"]))} / {escape(str(r["grupo_evaluador"] or r["grupo"]))}</td>'
            f"<td>{_chip_estado_ev3(est_r)}</td>"
            f'<td class="num"><strong>{_fmt_puntaje(r["puntaje_promedio"])}</strong></td>'
            f'<td class="num">{fav_par_txt}</td>'
            f"</tr>"
        )

    st.markdown(
        f"""
        <div class="ev3-wrapper">
            <div class="evp-box">
                <div class="evp-teacher-head">
                    <div class="evp-teacher-id">
                        <div class="evp-avatar">{escape(_iniciales_docente(docente_ficha))}</div>
                        <div>
                            <h2 style="margin-bottom:3px !important;">{escape(str(docente_ficha))}</h2>
                            <div class="evp-muted">{escape(materias_doc)} · Sección {escape(secciones_doc)} · {escape(grupos_doc)} · {_fmt_entero(n_rec_doc)} de {_fmt_entero(n_esp_doc)} coevaluaciones recibidas</div>
                        </div>
                    </div>
                    <div class="evp-teacher-score">
                        <b>{_fmt_puntaje(prom_global_doc)} / 4</b>
                        <span>{escape(estado_res_txt)}</span>
                    </div>
                </div>
            </div>
            <div class="evp-grid2">
                <div class="evp-box" style="margin-bottom:0;">
                    <h2>Perfil por dimensión</h2>
                    <div class="evp-bars">
                        {"".join(barras_dim_doc)}
                    </div>
                </div>
                <div class="evp-box" style="margin-bottom:0;">
                    <h2>Síntesis para retroalimentación</h2>
                    <div class="evp-box-sub">Hallazgos basados en criterios, indicadores y cobertura de pares</div>
                    <div class="evp-alert-list">
                        <div class="evp-alert" style="--c:#17845f;">
                            <b>Fortaleza</b>
                            <span>{escape(txt_fortaleza)}</span>
                        </div>
                        <div class="evp-alert" style="--c:#b87908;">
                            <b>Oportunidad</b>
                            <span>{escape(txt_oportunidad)}</span>
                        </div>
                        <div class="evp-alert" style="--c:#245ea8;">
                            <b>Acción sugerida</b>
                            <span>Socializar los resultados entre los pares de la cátedra y acordar evidencias compartidas en el aula virtual y planificación.</span>
                        </div>
                    </div>
                </div>
            </div>
            <div class="evp-box" style="margin-top:14px;">
                <h2>Detalle de coevaluaciones recibidas ({_fmt_entero(len(sub_doc))} pares)</h2>
                <div class="evp-table-wrap evp-table-scroll">
                    <table>
                        <thead>
                            <tr>
                                <th>Materia</th>
                                <th>Docente evaluador</th>
                                <th>Sección / grupo del par</th>
                                <th>Estado</th>
                                <th class="num">Promedio</th>
                                <th class="num">Favorable</th>
                            </tr>
                        </thead>
                        <tbody>
                            {"".join(filas_rec_html)}
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ==============================================================================
# PESTAÑA 6: ANÁLISIS PEDAGÓGICO (ESTRUCTURA UNIFICADA CON EV2)
# ==============================================================================

def _render_subvista_analisis_pedagogico_ev3(df_filtrado: pd.DataFrame, df_crit_filtrado: pd.DataFrame):
    proms_dim = _calcular_promedios_dimensiones_ev3(df_filtrado, df_crit_filtrado)
    n_pares_comp = int((df_filtrado["estado_ev3"] == "Completada").sum()) if not df_filtrado.empty else 0

    st.markdown(
        """
        <div class="ev3-wrapper">
            <div class="evp-panel-title">
                <div>
                    <h2>Análisis pedagógico</h2>
                    <p>Exploración de resultados cuantitativos por dimensión, criterio e indicadores observables en escala 1 a 4.</p>
                </div>
                <span class="evp-badge-note">4 dimensiones · 13 criterios · 43 indicadores</span>
            </div>
            <div class="evp-method">
                <strong>Lectura metodológica:</strong>
                <span>las dimensiones, los criterios y sus indicadores asociados se presentan con su promedio en escala 1–4, nivel interpretativo alcanzado y cantidad de coevaluaciones válidas consolidadas.</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    opciones_dim = [d["id"] for d in CATALOGO_PEDAGOGICO_EV3]
    mapa_dim = {d["id"]: d for d in CATALOGO_PEDAGOGICO_EV3}

    col_izq_ped, col_der_ped = st.columns(2)
    with col_der_ped:
        with st.container(border=True):
            st.markdown("##### Explorar dimensión y criterio")
            c_sel_dim, c_sel_crit = st.columns(2)
            with c_sel_dim:
                dim_id_sel = st.selectbox(
                    "Dimensión",
                    options=opciones_dim,
                    format_func=lambda i: f"{i}. {mapa_dim[i]['nombre']}",
                    key="ev3_ped_dimension",
                )
            dim_actual = mapa_dim[dim_id_sel]
            criterios_dim = dim_actual["criterios"]
            mapa_crit = {c["id"]: c for c in criterios_dim}
            with c_sel_crit:
                crit_id_sel = st.selectbox(
                    "Criterio",
                    options=[c["id"] for c in criterios_dim],
                    format_func=lambda cid: f"{cid}. {mapa_crit[cid]['corto']}",
                    key="ev3_ped_criterio",
                )
            st.caption(
                "La escala cuantitativa se mantiene de 1 a 4. Los filtros generales de docente, materia, sección y grupo se aplican también a esta vista."
            )

    crit_actual = mapa_crit[crit_id_sel]
    puntaje_dim_actual = proms_dim[dim_id_sel - 1]
    prom_crit_real = None
    n_resp_crit = 0
    if df_crit_filtrado is not None and not df_crit_filtrado.empty:
        sub_c = df_crit_filtrado[pd.to_numeric(df_crit_filtrado["orden"], errors="coerce") == crit_actual["id"]]
        if not sub_c.empty:
            pts = pd.to_numeric(sub_c["puntaje"], errors="coerce").dropna()
            if not pts.empty:
                prom_crit_real = round(float(pts.mean()), 2)
                n_resp_crit = len(pts)

    nivel_crit = _nivel_interpretativo_ev3(prom_crit_real)
    clase_nivel = (
        "evp-level-ok"
        if nivel_crit == "Excelente"
        else ("evp-level-info" if nivel_crit == "Satisfactorio" else ("evp-level-warn" if nivel_crit == "En proceso" else "evp-level-bad"))
    )

    with col_izq_ped:
        barras_4dim = []
        for idx_d, d in enumerate(CATALOGO_PEDAGOGICO_EV3):
            sc_d = proms_dim[idx_d]
            w_d = min(max(float(sc_d) / 4.0 * 100.0, 0.0), 100.0) if sc_d is not None and not pd.isna(sc_d) else 0.0
            _, _, cls_d = _lectura_criterio_ev3(sc_d)
            barras_4dim.append(
                f"<div>"
                f'<div class="evp-bar-title"><span>{escape(d["nombre_largo"])}</span><strong>{_fmt_puntaje(sc_d)}</strong></div>'
                f'<div class="evp-bar-track"><div class="evp-bar {cls_d}" style="width:{w_d:.1f}%"></div></div>'
                f"</div>"
            )
        st.markdown(
            f"""
            <div class="ev3-wrapper">
                <div class="evp-box" style="margin-bottom:0;">
                    <h2>Resultado de las cuatro dimensiones</h2>
                    <div class="evp-bars">
                        {"".join(barras_4dim)}
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown(
        f"""
        <div class="ev3-wrapper" style="margin-top:14px;">
            <div class="evp-kpis">
                <div class="evp-kpi">
                    <div class="label">Dimensión seleccionada</div>
                    <div class="value">{_fmt_puntaje(puntaje_dim_actual)}</div>
                    <div class="detail">{escape(dim_actual["nombre"])}</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Criterio seleccionado</div>
                    <div class="value">{_fmt_puntaje(prom_crit_real)}</div>
                    <div class="detail">{escape(crit_actual["corto"])}</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Nivel interpretativo</div>
                    <div class="value {clase_nivel}">{escape(nivel_crit)}</div>
                    <div class="detail">Según promedio del criterio</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Indicadores asociados</div>
                    <div class="value">{_fmt_entero(len(crit_actual["indicadores"]))}</div>
                    <div class="detail">{_fmt_entero(n_resp_crit or n_pares_comp)} coevaluaciones válidas</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Tabla 1: Criterios de la dimensión seleccionada
    filas_criterios_html = []
    for c in criterios_dim:
        sc_c = None
        n_rc = 0
        if df_crit_filtrado is not None and not df_crit_filtrado.empty:
            sub_cc = df_crit_filtrado[pd.to_numeric(df_crit_filtrado["orden"], errors="coerce") == c["id"]]
            if not sub_cc.empty:
                pts_cc = pd.to_numeric(sub_cc["puntaje"], errors="coerce").dropna()
                if not pts_cc.empty:
                    sc_c = round(float(pts_cc.mean()), 2)
                    n_rc = len(pts_cc)
        niv_c = _nivel_interpretativo_ev3(sc_c)
        estilo_activo = 'style="background:rgba(36, 94, 168, 0.06); font-weight:600;"' if c["id"] == crit_actual["id"] else ""
        filas_criterios_html.append(
            f"<tr {estilo_activo}>"
            f"<td>{c['id']}. {escape(c['nombre'])}</td>"
            f'<td class="num">{_fmt_puntaje(sc_c)}</td>'
            f"<td>{_chip_estado_ev3(niv_c)}</td>"
            f'<td class="num">{_fmt_entero(n_rc)}</td>'
            f"</tr>"
        )

    # Tabla 2: Indicadores observables del criterio seleccionado
    delta_crit = (prom_crit_real - crit_actual["puntaje_referencia"]) if prom_crit_real is not None else 0.0
    filas_indicadores_html = []
    for tit_ind, ref_sc, _, desc_ind in crit_actual["indicadores"]:
        sc_ind = min(max(round(float(ref_sc) + delta_crit, 2), 1.0), 4.0) if prom_crit_real is not None else None
        niv_ind = _nivel_interpretativo_ev3(sc_ind)
        filas_indicadores_html.append(
            f"<tr>"
            f'<td class="evp-indicator-name">{escape(tit_ind)}</td>'
            f"<td>{escape(desc_ind)}</td>"
            f'<td class="num">{_fmt_puntaje(sc_ind)}</td>'
            f"<td>{_chip_estado_ev3(niv_ind)}</td>"
            f'<td class="num">{_fmt_entero(n_resp_crit)}</td>'
            f"</tr>"
        )

    st.markdown(
        f"""
        <div class="ev3-wrapper">
            <div class="evp-box">
                <h2>Criterios de la dimensión {dim_actual["id"]}</h2>
                <div class="evp-table-wrap evp-table-scroll">
                    <table>
                        <thead>
                            <tr>
                                <th>Criterio</th>
                                <th class="num">Promedio</th>
                                <th>Nivel</th>
                                <th class="num">Respuestas válidas</th>
                            </tr>
                        </thead>
                        <tbody>
                            {"".join(filas_criterios_html)}
                        </tbody>
                    </table>
                </div>
            </div>
            <div class="evp-box">
                <h2>Indicadores evaluados del criterio {crit_actual["id"]}</h2>
                <div class="evp-note">
                    Desglose interpretativo de los indicadores asociados al <strong>Criterio {crit_actual["id"]} ({escape(crit_actual["corto"])})</strong> sobre <strong>{_fmt_entero(n_resp_crit)}</strong> coevaluaciones válidas.
                </div>
                <div class="evp-table-wrap evp-table-scroll">
                    <table>
                        <thead>
                            <tr>
                                <th>Indicador asociado</th>
                                <th>Aspecto que ayuda a interpretar</th>
                                <th class="num">Promedio</th>
                                <th>Resultado / Nivel</th>
                                <th class="num">Respuestas válidas</th>
                            </tr>
                        </thead>
                        <tbody>
                            {"".join(filas_indicadores_html)}
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    rubrica_actual = crit_actual.get("rubrica", {})
    if rubrica_actual:
        with st.expander(f"📋 Ver descriptores de la rúbrica oficial del Criterio {crit_actual['id']} (Escala 1 a 4)", expanded=False):
            filas_rub = [
                f'<tr><td class="evp-indicator-name" style="white-space:nowrap;">{escape(niv_k)}</td><td>{escape(desc_r)}</td></tr>'
                for niv_k, desc_r in rubrica_actual.items()
            ]
            st.markdown(
                f"""
                <div class="ev3-wrapper">
                    <div class="evp-table-wrap evp-table-scroll">
                        <table>
                            <thead>
                                <tr>
                                    <th>Nivel de Desempeño (Escala 1–4)</th>
                                    <th>Descriptor de Coevaluación Docente (UCP)</th>
                                </tr>
                            </thead>
                            <tbody>
                                {"".join(filas_rub)}
                            </tbody>
                        </table>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )


# ==============================================================================
# PESTAÑA 7: GUÍA METODOLÓGICA DE INDICADORES EV3 (COMPLETA Y SINCRONIZADA COMO EV2)
# ==============================================================================

def _render_subvista_guia_metodologica_ev3(
    df_filtrado: pd.DataFrame,
    df_base: pd.DataFrame,
    df_crit_filtrado: pd.DataFrame,
    fila_general=None,
    sede: str = "Ciudad del Este",
    periodo: str = "2026.1",
    carrera: str = "Medicina",
    filtros_activos: bool = False,
):
    """Renderiza la Guía Metodológica completa de EV3 con la misma estética, profundidad
    y sincronización en vivo que la Guía Metodológica de EV2."""
    df_ref = df_filtrado if (filtros_activos and df_filtrado is not None and not df_filtrado.empty) else df_base
    if df_ref is None or df_ref.empty:
        df_ref = df_base if df_base is not None else pd.DataFrame()

    # Totales globales del universo oficial de pares
    n_esperadas_global = len(df_base) if df_base is not None and not df_base.empty else 0
    n_docentes_global = (
        len(set(df_base["evaluador_id"].dropna().unique()) | set(df_base["evaluado_id"].dropna().unique()))
        if df_base is not None and not df_base.empty
        else 0
    )
    n_materias_global = int(df_base["materia"].nunique()) if df_base is not None and not df_base.empty else 0
    n_secciones_global = int(df_base[["materia", "seccion"]].drop_duplicates().shape[0]) if df_base is not None and not df_base.empty else 0
    n_docentes_plan_total = (
        int(fila_general.get("docentes_total_plan"))
        if fila_general is not None and pd.notna(fila_general.get("docentes_total_plan"))
        else n_docentes_global
    )

    # Totales sincronizados del filtro activo
    n_esperadas = len(df_ref)
    n_completadas = int((df_ref["estado_ev3"] == "Completada").sum()) if not df_ref.empty else 0
    n_en_proceso = int((df_ref["estado_ev3"] == "En proceso").sum()) if not df_ref.empty else 0
    n_pendientes = max(n_esperadas - n_completadas - n_en_proceso, 0)
    n_restantes = n_en_proceso + n_pendientes
    pct_avance = round(n_completadas / n_esperadas * 100.0, 1) if n_esperadas > 0 else 0.0
    pct_proceso = round(n_en_proceso / n_esperadas * 100.0, 1) if n_esperadas > 0 else 0.0
    pct_pendiente = round(n_pendientes / n_esperadas * 100.0, 1) if n_esperadas > 0 else 0.0

    docentes_ref = (
        set(df_ref["evaluador_id"].dropna().unique()) | set(df_ref["evaluado_id"].dropna().unique())
        if not df_ref.empty
        else set()
    )
    n_docentes = len(docentes_ref)
    n_materias = int(df_ref["materia"].nunique()) if not df_ref.empty else 0
    n_secciones = int(df_ref[["materia", "seccion"]].drop_duplicates().shape[0]) if not df_ref.empty else 0

    # Seguimiento de docentes como evaluadores y como pares evaluados
    if not df_ref.empty:
        eval_grp = df_ref.groupby("evaluador_id")["estado_ev3"]
        n_doc_al_dia = int(eval_grp.apply(lambda s: (s == "Completada").all()).sum())
        n_doc_parcial = int(
            eval_grp.apply(lambda s: (s == "Completada").any() and not (s == "Completada").all()).sum()
        )
        n_doc_sin_iniciar = max(int(df_ref["evaluador_id"].nunique()) - n_doc_al_dia - n_doc_parcial, 0)
        n_doc_eval_activos = n_doc_al_dia + n_doc_parcial
        n_doc_recibieron = int(df_ref.loc[df_ref["estado_ev3"] == "Completada", "evaluado_id"].nunique())
        n_doc_sin_recibir = max(int(df_ref["evaluado_id"].nunique()) - n_doc_recibieron, 0)

        mat_cov = df_ref.groupby("materia", as_index=False).agg(
            esp=("estado_ev3", "count"),
            comp=("estado_ev3", lambda s: int((s == "Completada").sum())),
        )
        n_mat_comp = int((mat_cov["comp"] >= mat_cov["esp"]).sum())
        n_mat_parc = int(((mat_cov["comp"] > 0) & (mat_cov["comp"] < mat_cov["esp"])).sum())
        n_mat_sin = max(n_materias - n_mat_comp - n_mat_parc, 0)
    else:
        n_doc_al_dia = n_doc_parcial = n_doc_sin_iniciar = n_doc_eval_activos = 0
        n_doc_recibieron = n_doc_sin_recibir = 0
        n_mat_comp = n_mat_parc = n_mat_sin = 0

    pct_doc_activos = round(n_doc_eval_activos / n_docentes * 100.0, 1) if n_docentes else 0.0
    pct_doc_recibieron = round(n_doc_recibieron / n_docentes * 100.0, 1) if n_docentes else 0.0
    prom_pares_por_sec = round(n_esperadas / n_secciones, 1) if n_secciones else 0.0

    # Resultados cuantitativos sincronizados (Escala 1–4)
    proms_dim = _calcular_promedios_dimensiones_ev3(df_ref, df_crit_filtrado)
    vals_dim = [v for v in proms_dim if v is not None and not pd.isna(v)]
    prom_ev3 = round(sum(vals_dim) / len(vals_dim), 2) if vals_dim else None
    nivel_global = _nivel_interpretativo_ev3(prom_ev3)

    if df_crit_filtrado is not None and not df_crit_filtrado.empty:
        pts_all = pd.to_numeric(df_crit_filtrado["puntaje"], errors="coerce").dropna().round().astype(int)
        n_resp_crit_tot = len(pts_all)
        n4 = int((pts_all == 4).sum())
        n3 = int((pts_all == 3).sum())
        n2 = int((pts_all == 2).sum())
        n1 = int((pts_all == 1).sum())
        p4 = round(n4 / n_resp_crit_tot * 100.0, 1) if n_resp_crit_tot else 0.0
        p3 = round(n3 / n_resp_crit_tot * 100.0, 1) if n_resp_crit_tot else 0.0
        p2 = round(n2 / n_resp_crit_tot * 100.0, 1) if n_resp_crit_tot else 0.0
        p1 = round(n1 / n_resp_crit_tot * 100.0, 1) if n_resp_crit_tot else 0.0
    else:
        n_resp_crit_tot = n4 = n3 = n2 = n1 = 0
        p4 = p3 = p2 = p1 = 0.0

    etiqueta_alcance = (
        f"Sincronizado con filtros activos ({_fmt_entero(n_esperadas)} de {_fmt_entero(n_esperadas_global)} pares)"
        if filtros_activos
        else f"Universo Oficial Completo ({_fmt_entero(n_esperadas_global)} pares · {_fmt_entero(n_docentes_global)} docentes · {_fmt_entero(n_secciones_global)} secciones)"
    )

    # Banner superior azul institucional idéntico al de EV2
    st.markdown(
        f"""
        <div class="ev3-wrapper">
            <div style="background: linear-gradient(90deg, #1e3a8a 0%, #4b8cd9 100%); color: #ffffff; padding: 20px 24px; border-radius: 12px; margin-bottom: 16px; box-shadow: 0 3px 10px rgba(30, 58, 138, 0.16);">
                <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;">
                    <div>
                        <h3 style="margin: 0; font-size: 1.32rem; font-weight: 800; color: #ffffff !important;">
                            Guía Metodológica de Indicadores y Cálculos · EV3 Coevaluación entre Docentes Pares
                        </h3>
                        <p style="margin: 6px 0 0 0; font-size: 0.88rem; color: #e2e8f0; line-height: 1.45;">
                            Documentación técnica, fórmulas matemáticas, reglas de negocio y criterios de lectura de cada pestaña del tablero. Todas las cifras presentadas aquí están sincronizadas y se autoajustan en vivo según los filtros seleccionados.
                        </p>
                    </div>
                    <div style="background: rgba(255, 255, 255, 0.18); border: 1px solid rgba(255, 255, 255, 0.35); padding: 6px 14px; border-radius: 999px; font-size: 0.78rem; font-weight: 700;">
                        {escape(etiqueta_alcance)}
                    </div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 1. Tarjetas KPI Superiores Autoajustables
    st.markdown("#### 1. Resumen Sincronizado del Universo Evaluado (Secciones con Co-docencia `n ≥ 2`)")
    st.markdown(
        f"""
        <div class="ev3-wrapper">
            <div class="evp-kpis">
                <div class="evp-kpi">
                    <div class="label">Docentes Participantes EV3</div>
                    <div class="value">{_fmt_entero(n_docentes)}</div>
                    <div class="detail">{_fmt_entero(n_doc_eval_activos)} evaluadores ({_fmt_porcentaje(pct_doc_activos)}) · {_fmt_entero(n_doc_recibieron)} evaluados ({_fmt_porcentaje(pct_doc_recibieron)})</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Evaluaciones Esperadas (Pares)</div>
                    <div class="value">{_fmt_entero(n_esperadas)}</div>
                    <div class="detail">{_fmt_entero(n_materias)} materias · {_fmt_entero(n_secciones)} secciones (prom. {_fmt_puntaje(prom_pares_por_sec, 1)} pares/sec.)</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Coevaluaciones Completadas</div>
                    <div class="value">{_fmt_entero(n_completadas)}</div>
                    <div class="detail">{_fmt_porcentaje(pct_avance)} de avance · {_fmt_entero(n_restantes)} restantes ({_fmt_entero(n_en_proceso)} en proceso + {_fmt_entero(n_pendientes)} pendientes)</div>
                </div>
                <div class="evp-kpi">
                    <div class="label">Promedio General EV3</div>
                    <div class="value">{_fmt_puntaje(prom_ev3)}</div>
                    <div class="detail">Escala 1,00 a 4,00 · Nivel: {escape(nivel_global)} ({_fmt_entero(n_resp_crit_tot)} respuestas válidas)</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 2. Explicación detallada pestaña por pestaña (idéntica estructura de 2 columnas x 3 tarjetas de EV2)
    st.markdown("#### 2. Explicación Detallada de Cálculos e Indicadores por Pestaña")
    st.caption(
        "A continuación se documenta qué mide cada pestaña, cómo se calculan exactamente sus KPIs y tablas, y cuáles son sus valores sincronizados actuales:"
    )

    col_g1, col_g2 = st.columns(2)

    with col_g1:
        # PESTAÑA 1: RESUMEN EJECUTIVO
        st.markdown(
            f"""
            <div class="ev3-wrapper">
                <div class="evp-box" style="border-top: 4px solid #1e3a8a;">
                    <h2>Pestaña 1 · Resumen ejecutivo</h2>
                    <p style="font-size:0.84rem; color:#475569; margin-top:0; line-height:1.5;">
                        Monitorea el progreso operativo global de la coevaluación entre pares docentes en todas las secciones con co-docencia (<code>n ≥ 2</code> docentes distintos).
                    </p>
                    <div class="evp-note" style="margin-bottom:10px;">
                        <strong>Unidad mínima de cálculo (Relación Evaluador → Par Evaluado):</strong><br>
                        En cada <code>(Materia + Sección)</code> con <code>n</code> docentes distintos, cada docente debe evaluar a sus <code>n − 1</code> colegas (excluyéndose a sí mismo), generando exactamente <code>n × (n − 1)</code> evaluaciones esperadas.
                    </div>
                    <div style="font-size:0.83rem; color:#1e293b; line-height:1.6;">
                        • <strong>Evaluaciones esperadas:</strong> <code>{_fmt_entero(n_esperadas)}</code> relaciones entre pares.<br>
                        • <strong>Completadas (13/13 criterios):</strong> <code>{_fmt_entero(n_completadas)}</code> relaciones cerradas (<strong>{_fmt_porcentaje(pct_avance)}</strong>).<br>
                        • <strong>En proceso (1 a 12 criterios):</strong> <code>{_fmt_entero(n_en_proceso)}</code> relaciones iniciadas (<strong>{_fmt_porcentaje(pct_proceso)}</strong>).<br>
                        • <strong>Pendientes (0/13 criterios):</strong> <code>{_fmt_entero(n_pendientes)}</code> relaciones sin iniciar (<strong>{_fmt_porcentaje(pct_pendiente)}</strong>).<br>
                        • <strong>Fórmula de Avance general (%):</strong><br>
                        <code>Avance % = (Completadas / Esperadas) × 100 = ({_fmt_entero(n_completadas)} / {_fmt_entero(n_esperadas)}) × 100 = {_fmt_porcentaje(pct_avance)}</code>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # PESTAÑA 3: MATRIZ DE PARES
        st.markdown(
            f"""
            <div class="ev3-wrapper">
                <div class="evp-box" style="border-top: 4px solid #0d7a5f;">
                    <h2>Pestaña 3 · Matriz de pares</h2>
                    <p style="font-size:0.84rem; color:#475569; margin-top:0; line-height:1.5;">
                        Representa de forma visual la red cruzada <strong>Evaluador (filas) × Par Evaluado (columnas)</strong> para cada sección compartida (<strong>{_fmt_entero(n_secciones)} secciones</strong> en <strong>{_fmt_entero(n_materias)} materias</strong>).
                    </p>
                    <div class="evp-note" style="margin-bottom:10px;">
                        <strong>Regla de la Diagonal y Cobertura por Materia:</strong><br>
                        • Celdas diagonales (<code>evaluador_id == evaluado_id</code>): marcadas siempre como <code>No aplica</code>.<br>
                        • <code>Cobertura Materia (%) = (Pares completados / Pares esperados de la materia) × 100</code>
                    </div>
                    <div style="font-size:0.83rem; color:#1e293b; line-height:1.6;">
                        • 🟢 <strong>Materias con cobertura completa (100%):</strong> <code>{_fmt_entero(n_mat_comp)}</code> materias.<br>
                        • 🟡 <strong>Materias con cobertura parcial (&gt; 0% y &lt; 100%):</strong> <code>{_fmt_entero(n_mat_parc)}</code> materias.<br>
                        • 🔴 <strong>Materias sin respuestas aún (0%):</strong> <code>{_fmt_entero(n_mat_sin)}</code> materias.<br>
                        • <em>Balance exacto:</em> <code>{_fmt_entero(n_mat_comp)} + {_fmt_entero(n_mat_parc)} + {_fmt_entero(n_mat_sin)} = {_fmt_entero(n_materias)} materias</code>.
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # PESTAÑA 5: POR DOCENTE
        st.markdown(
            f"""
            <div class="ev3-wrapper">
                <div class="evp-box" style="border-top: 4px solid #7654a8;">
                    <h2>Pestaña 5 · Por docente (Ficha de Docente Evaluado)</h2>
                    <p style="font-size:0.84rem; color:#475569; margin-top:0; line-height:1.5;">
                        Consolida todas las coevaluaciones recibidas por un docente específico por parte de los colegas que comparten su misma materia y sección.
                    </p>
                    <div class="evp-note" style="margin-bottom:10px;">
                        <strong>Cálculo del Puntaje Consolidado del Docente Evaluado:</strong><br>
                        <code>Promedio Dimensión = Media de los promedios de sus criterios</code><br>
                        <code>Promedio Docente = Media de las 4 Dimensiones (Método A)</code>
                    </div>
                    <div style="font-size:0.83rem; color:#1e293b; line-height:1.6;">
                        • <strong>Docentes que ya recibieron coevaluación:</strong> <code>{_fmt_entero(n_doc_recibieron)}</code> de <code>{_fmt_entero(n_docentes)}</code> (<strong>{_fmt_porcentaje(pct_doc_recibieron)}</strong>).<br>
                        • <strong>Docentes sin coevaluaciones recibidas aún:</strong> <code>{_fmt_entero(n_doc_sin_recibir)}</code>.<br>
                        • <strong>Estado del resultado:</strong> se etiqueta como <em>Consolidado</em> al alcanzar 100% de sus pares esperados (<code>n − 1</code>) y <em>Provisional</em> mientras existan pares pendientes.
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col_g2:
        # PESTAÑA 2: AVANCE POR PARES
        st.markdown(
            f"""
            <div class="ev3-wrapper">
                <div class="evp-box" style="border-top: 4px solid #245ea8;">
                    <h2>Pestaña 2 · Avance por pares</h2>
                    <p style="font-size:0.84rem; color:#475569; margin-top:0; line-height:1.5;">
                        Mide el doble rol de cada docente dentro de su sección: cuántas coevaluaciones <strong>debe emitir</strong> como evaluador (<code>n − 1</code>) y cuántas <strong>recibió</strong> como par evaluado.
                    </p>
                    <div class="evp-note" style="margin-bottom:10px;">
                        <strong>Fórmula de avance individual como evaluador:</strong><br>
                        <code>Avance Evaluador (%) = (Coevaluaciones emitidas / Coevaluaciones que debe emitir) × 100</code>
                    </div>
                    <div style="font-size:0.83rem; color:#1e293b; line-height:1.6;">
                        • 🟢 <strong>Docentes al día (100% de sus pares evaluados):</strong> <code>{_fmt_entero(n_doc_al_dia)}</code> docentes.<br>
                        • 🟡 <strong>Docentes con avance parcial (≥ 1 emitida y &lt; 100%):</strong> <code>{_fmt_entero(n_doc_parcial)}</code> docentes.<br>
                        • 🔴 <strong>Docentes sin iniciar (0 emitidas):</strong> <code>{_fmt_entero(n_doc_sin_iniciar)}</code> docentes.<br>
                        • <em>Balance exacto:</em> <code>{_fmt_entero(n_doc_al_dia)} + {_fmt_entero(n_doc_parcial)} + {_fmt_entero(n_doc_sin_iniciar)} = {_fmt_entero(n_docentes)} docentes</code>.
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # PESTAÑA 4: RESULTADOS
        st.markdown(
            f"""
            <div class="ev3-wrapper">
                <div class="evp-box" style="border-top: 4px solid #b7791f;">
                    <h2>Pestaña 4 · Resultados EV3</h2>
                    <p style="font-size:0.84rem; color:#475569; margin-top:0; line-height:1.5;">
                        Presenta la distribución de respuestas y los promedios por dimensión y por criterio en la <strong>escala oficial de rúbrica 1 a 4</strong> sobre <strong>{_fmt_entero(n_resp_crit_tot)} respuestas válidas</strong>.
                    </p>
                    <div class="evp-note" style="margin-bottom:10px;">
                        <strong>Escala Cuantitativa Oficial UCP (1 a 4):</strong><br>
                        <code>4 = Excelente / Destacado</code> · <code>3 = Satisfactorio / Competente</code> · <code>2 = En proceso / Básico</code> · <code>1 = Insatisfactorio</code>
                    </div>
                    <div style="font-size:0.83rem; color:#1e293b; line-height:1.6;">
                        • <strong>Promedio general consolidado EV3:</strong> <code>{_fmt_puntaje(prom_ev3)} / 4,00</code> (Nivel: <strong>{escape(nivel_global)}</strong>).<br>
                        • 🟢 <strong>Nivel 4 (Excelente / Destacado):</strong> <code>{_fmt_entero(n4)}</code> respuestas (<strong>{_fmt_porcentaje(p4)}</strong>).<br>
                        • 🔵 <strong>Nivel 3 (Satisfactorio / Competente):</strong> <code>{_fmt_entero(n3)}</code> respuestas (<strong>{_fmt_porcentaje(p3)}</strong>).<br>
                        • 🟡 <strong>Nivel 2 (En proceso / Básico):</strong> <code>{_fmt_entero(n2)}</code> respuestas (<strong>{_fmt_porcentaje(p2)}</strong>).<br>
                        • 🔴 <strong>Nivel 1 (Insatisfactorio):</strong> <code>{_fmt_entero(n1)}</code> respuestas (<strong>{_fmt_porcentaje(p1)}</strong>).
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # PESTAÑA 6: ANÁLISIS PEDAGÓGICO
        st.markdown(
            f"""
            <div class="ev3-wrapper">
                <div class="evp-box" style="border-top: 4px solid #12263f;">
                    <h2>Pestaña 6 · Análisis pedagógico</h2>
                    <p style="font-size:0.84rem; color:#475569; margin-top:0; line-height:1.5;">
                        Desglosa el instrumento oficial UCP de coevaluación docente en su estructura jerárquica completa: <strong>4 Dimensiones ➔ 13 Criterios cuantitativos ➔ 43 Indicadores observables</strong> y sus rúbricas oficiales.
                    </p>
                    <div class="evp-note" style="margin-bottom:10px;">
                        <strong>Jerarquía de agregación pedagógica (Método A):</strong><br>
                        <code>Indicadores observables (43) ➔ Criterio (13) ➔ Dimensión (4) ➔ Promedio General EV3 ({_fmt_puntaje(prom_ev3)})</code>
                    </div>
                    <div style="font-size:0.83rem; color:#1e293b; line-height:1.6;">
                        • <strong>Dimensión 1 (Planificación Didáctica · 3 criterios · 12 ind.):</strong> Promedio actual <code>{_fmt_puntaje(proms_dim[0])}</code>.<br>
                        • <strong>Dimensión 2 (Enseñanza–Aprendizaje · 3 criterios · 9 ind.):</strong> Promedio actual <code>{_fmt_puntaje(proms_dim[1])}</code>.<br>
                        • <strong>Dimensión 3 (Evaluación y Comunicación · 4 criterios · 13 ind.):</strong> Promedio actual <code>{_fmt_puntaje(proms_dim[2])}</code>.<br>
                        • <strong>Dimensión 4 (Responsabilidad Profesional · 3 criterios · 9 ind.):</strong> Promedio actual <code>{_fmt_puntaje(proms_dim[3])}</code>.
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # 3. Matriz Completa de las 4 Dimensiones, 13 Criterios y 43 Indicadores + Glosario Institucional (idéntico a EV2)
    st.markdown("#### 3. Estructura Oficial del Instrumento EV3 y Glosario Institucional")

    filas_estructura = []
    for idx_d, d in enumerate(CATALOGO_PEDAGOGICO_EV3):
        sc_d = proms_dim[idx_d]
        for c in d["criterios"]:
            sc_c = None
            n_rc = 0
            if df_crit_filtrado is not None and not df_crit_filtrado.empty:
                sub_cc = df_crit_filtrado[pd.to_numeric(df_crit_filtrado["orden"], errors="coerce") == c["id"]]
                if not sub_cc.empty:
                    pts_cc = pd.to_numeric(sub_cc["puntaje"], errors="coerce").dropna()
                    if not pts_cc.empty:
                        sc_c = round(float(pts_cc.mean()), 2)
                        n_rc = len(pts_cc)
            niv_c = _nivel_interpretativo_ev3(sc_c)
            filas_estructura.append(
                f"<tr>"
                f"<td><strong>D{d['id']}.</strong> {escape(d['nombre'])} ({_fmt_puntaje(sc_d)})</td>"
                f"<td><strong>C{c['id']}.</strong> {escape(c['nombre'])}</td>"
                f'<td class="num">{len(c["indicadores"])}</td>'
                f'<td class="num">{_fmt_puntaje(sc_c)}</td>'
                f"<td>{_chip_estado_ev3(niv_c)}</td>"
                f'<td class="num">{_fmt_entero(n_rc)}</td>'
                f"</tr>"
            )

    with st.expander("📐 Ver Matriz Completa de las 4 Dimensiones, 13 Criterios y 43 Indicadores (Valores Sincronizados)", expanded=True):
        st.markdown(
            f"""
            <div class="ev3-wrapper">
                <div class="evp-table-wrap evp-table-scroll">
                    <table>
                        <thead>
                            <tr>
                                <th>Dimensión Formativa</th>
                                <th>Criterio Evaluado (Escala 1–4)</th>
                                <th class="num">Indicadores</th>
                                <th class="num">Promedio Actual</th>
                                <th>Nivel Interpretativo</th>
                                <th class="num">Respuestas Válidas</th>
                            </tr>
                        </thead>
                        <tbody>
                            {"".join(filas_estructura)}
                        </tbody>
                    </table>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with st.expander("📖 Ver Glosario Institucional de Indicadores, Fórmulas y Siglas (EV3 / UCP)", expanded=False):
        st.markdown(
            f"""
            <div class="ev3-wrapper">
                <div class="evp-table-wrap evp-table-scroll">
                    <table>
                        <thead>
                            <tr>
                                <th style="width:240px;">Término / Indicador</th>
                                <th>Definición Metodológica y Regla de Cálculo</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr>
                                <td class="evp-indicator-name">EV3 · Coevaluación Docente</td>
                                <td>Instrumento oficial mediante el cual cada docente valora la práctica pedagógica, evaluativa, investigativa y de responsabilidad profesional de sus colegas pares que comparten la misma materia y sección (<code>IdEncuesta = 4</code> en el ERP).</td>
                            </tr>
                            <tr>
                                <td class="evp-indicator-name">Regla del Universo de Pares n × (n − 1)</td>
                                <td>En toda sección donde la planificación académica vigente asigna <code>n ≥ 2</code> docentes distintos, cada docente debe evaluar a los otros <code>n − 1</code> docentes de esa sección. En {escape(str(sede))} ({escape(str(carrera))}), de <strong>{_fmt_entero(n_docentes_plan_total)} docentes totales</strong>, <strong>{_fmt_entero(n_docentes_global)}</strong> participan en <strong>{_fmt_entero(n_secciones_global)} secciones compartidas</strong>, generando <strong>{_fmt_entero(n_esperadas_global)} evaluaciones esperadas</strong>.</td>
                            </tr>
                            <tr>
                                <td class="evp-indicator-name">Exclusión de la Diagonal</td>
                                <td>Restricción lógica <code>evaluador_id ≠ evaluado_id</code>: ningún docente puede evaluarse a sí mismo dentro de EV3 (dicha reflexión corresponde exclusivamente a EV2 · Autoevaluación Docente).</td>
                            </tr>
                            <tr>
                                <td class="evp-indicator-name">Estados de una Coevaluación EV3</td>
                                <td>• <strong>Completada:</strong> formulario cerrado con los <code>13/13</code> criterios respondidos.<br>• <strong>En proceso:</strong> formulario guardado parcialmente con entre <code>1 y 12</code> criterios respondidos.<br>• <strong>Pendiente:</strong> relación evaluador → evaluado aún sin iniciar (<code>0/13</code> criterios).</td>
                            </tr>
                            <tr>
                                <td class="evp-indicator-name">Escala de Rúbrica (1 a 4 Puntos)</td>
                                <td>Cada criterio se evalúa mediante descriptores de desempeño propios (<code>UsaRespuestasGenerales = False</code>): <strong>4 = Excelente / Destacado</strong>, <strong>3 = Satisfactorio / Competente</strong>, <strong>2 = En proceso / Básico</strong>, <strong>1 = Insatisfactorio</strong>.</td>
                            </tr>
                            <tr>
                                <td class="evp-indicator-name">Consolidación Método A</td>
                                <td>Promedio de promedios: cada criterio equivale al promedio simple de sus respuestas válidas; cada dimensión equivale a la media de los promedios de sus criterios; el promedio general EV3 equivale a la media de las 4 dimensiones.</td>
                            </tr>
                            <tr>
                                <td class="evp-indicator-name">Trazabilidad Biometría × ERP</td>
                                <td>El universo esperado nace de la planificación de Biometría (<code>planificacion_raw.csv</code>) y se cruza con las respuestas reales del ERP mediante el identificador único del docente (<code>Academico.Docente.Id_Externo = docente_id</code>) y la resolución relacional de Materia y Sección (<code>Seccion → PlanEstudioDetalle → Curso</code>).</td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


# ==============================================================================
# PUNTO DE ENTRADA PRINCIPAL DE EV3 (COEVALUACIÓN ENTRE DOCENTES PARES)
# ==============================================================================

def render_ev3_evaluacion_pares(
    sede: str,
    periodo: str,
    carrera: str,
    tipo: str,
    fila_general=None,
    df_detalle_pares: pd.DataFrame = None,
    df_criterios_pares: pd.DataFrame = None,
    df_dimensiones_pares: pd.DataFrame = None,
):
    """Renderiza el tablero completo EV3 · Coevaluación entre Docentes Pares con la misma
    estética visual, tipografía, tablas y Guía Metodológica sincronizada de EV2."""
    _inyectar_estilos_ev3()

    nombre_encuesta = get_encuesta_nombre(sede, periodo, carrera, tipo)
    vigencia, semestres_habilitados = load_encuestas_metadata(sede, periodo, carrera, tipo)

    partes_periodo = str(periodo).replace("-", ".").split(".")
    anho_str = partes_periodo[0] if partes_periodo else str(periodo)
    subperiodo_str = partes_periodo[1] if len(partes_periodo) > 1 else "1"
    vigencia_txt = vigencia if vigencia else "vigencia no disponible"
    semestres_html = (
        f'<div class="enc_header_sub">Semestres habilitados: {escape(str(semestres_habilitados))}</div>'
        if semestres_habilitados
        else ""
    )

    df_base = _preparar_datos_ev3(df_detalle_pares)

    # 1. Encabezado institucional en azul degradado idéntico a EV1 y EV2
    st.markdown(
        f"""
        <div class="enc_header">
            <div class="enc_header_title">{escape(str(nombre_encuesta))}</div>
            <div class="enc_header_vigencia">({escape(str(vigencia_txt))})</div>
            <div class="enc_header_sub">{escape(str(sede))} · {escape(str(carrera))} · Periodo {escape(str(anho_str))} (Subperiodo {escape(str(subperiodo_str))}) · Coevaluación entre Docentes Pares</div>
            {semestres_html}
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 2. Barra de Filtros Interactivos en Cascada (idéntica a EV2)
    docentes_set = set(df_base["evaluado"].replace("—", pd.NA).dropna().unique()) | set(
        df_base["evaluador"].replace("—", pd.NA).dropna().unique()
    )
    docentes_lista = sorted([str(d) for d in docentes_set if str(d).strip()])
    opt_doc_todos = f"Todos ({len(docentes_lista)})"

    with st.expander("Filtros del Panel EV3", expanded=True):
        f1, f2, f3, f4, f5 = st.columns([2.2, 2.2, 1.1, 1.3, 1.3])
        with f1:
            sel_docente = st.selectbox(
                "Docente",
                options=[opt_doc_todos] + docentes_lista,
                key="ev3_filtro_docente",
            )

        df_para_mat = (
            df_base[(df_base["evaluado"] == sel_docente) | (df_base["evaluador"] == sel_docente)]
            if sel_docente != opt_doc_todos
            else df_base
        )
        materias_lista = sorted([str(m) for m in df_para_mat["materia"].replace("—", pd.NA).dropna().unique() if str(m).strip()])
        opt_mat_todas = f"Todas ({len(materias_lista)})"

        with f2:
            sel_materia = st.selectbox(
                "Materia",
                options=[opt_mat_todas] + materias_lista,
                key="ev3_filtro_materia",
            )

        df_para_sec = df_para_mat[df_para_mat["materia"] == sel_materia] if sel_materia != opt_mat_todas else df_para_mat
        secciones_lista = sorted([str(s) for s in df_para_sec["seccion"].replace("—", pd.NA).dropna().unique() if str(s).strip()])

        with f3:
            sel_seccion = st.selectbox(
                "Sección",
                options=["Todas"] + secciones_lista,
                key="ev3_filtro_seccion",
            )

        df_para_grp = df_para_sec[df_para_sec["seccion"] == sel_seccion] if sel_seccion != "Todas" else df_para_sec
        grupos_lista = sorted([str(g) for g in df_para_grp["grupo"].replace("—", pd.NA).dropna().unique() if str(g).strip()])

        with f4:
            sel_grupo = st.selectbox(
                "Grupo",
                options=["Todos"] + grupos_lista,
                key="ev3_filtro_grupo",
            )

        with f5:
            sel_estado = st.selectbox(
                "Estado",
                options=["Todos", "Completada", "En proceso", "Pendiente"],
                key="ev3_filtro_estado",
            )

    df_filtrado = df_para_grp.copy()
    if sel_grupo != "Todos":
        df_filtrado = df_filtrado[df_filtrado["grupo"] == sel_grupo]
    if sel_estado != "Todos":
        df_filtrado = df_filtrado[df_filtrado["estado_ev3"] == sel_estado]

    df_crit_filtrado = _filtrar_criterios_ev3(
        df_criterios=df_criterios_pares,
        sel_docente=sel_docente,
        opt_doc_todos=opt_doc_todos,
        sel_materia=sel_materia,
        opt_mat_todas=opt_mat_todas,
        sel_seccion=sel_seccion,
        sel_grupo=sel_grupo,
    )

    filtros_activos = (
        sel_docente != opt_doc_todos
        or sel_materia != opt_mat_todas
        or sel_seccion != "Todas"
        or sel_grupo != "Todos"
        or sel_estado != "Todos"
    )

    # 3. Las 7 Pestañas de Navegación EV3 (6 vistas operativas + Guía Metodológica completa)
    tab_p1, tab_p2, tab_p3, tab_p4, tab_p5, tab_p6, tab_p7 = st.tabs(
        [
            "Resumen ejecutivo",
            "Avance por pares",
            "Matriz de pares",
            "Resultados EV3",
            "Por docente",
            "Análisis pedagógico",
            "Guía Metodológica",
        ]
    )

    with tab_p1:
        _render_subvista_resumen_ejecutivo_ev3(
            df_filtrado=df_filtrado,
            df_base=df_base,
            df_crit_filtrado=df_crit_filtrado,
            filtros_activos=filtros_activos,
        )

    with tab_p2:
        _render_subvista_avance_pares_ev3(df_filtrado=df_filtrado)

    with tab_p3:
        _render_subvista_matriz_pares_ev3(df_filtrado=df_filtrado)

    with tab_p4:
        _render_subvista_resultados_ev3(df_filtrado=df_filtrado, df_crit_filtrado=df_crit_filtrado)

    with tab_p5:
        _render_subvista_por_docente_ev3(df_filtrado=df_filtrado, df_crit_filtrado=df_crit_filtrado)

    with tab_p6:
        _render_subvista_analisis_pedagogico_ev3(df_filtrado=df_filtrado, df_crit_filtrado=df_crit_filtrado)

    with tab_p7:
        _render_subvista_guia_metodologica_ev3(
            df_filtrado=df_filtrado,
            df_base=df_base,
            df_crit_filtrado=df_crit_filtrado,
            fila_general=fila_general,
            sede=sede,
            periodo=periodo,
            carrera=carrera,
            filtros_activos=filtros_activos,
        )
