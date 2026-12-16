import pandas as pd


COL_RES_PERIODO = "ano_periodo_letivo"
COL_RES_SUBPERIODO = "periodo_anual_periodo_letivo"
COL_RES_SEMESTRE_ALUMNO = "semestre_alumno"
COL_RES_SEMESTRE_DISCIPLINA = "semestre_disciplina"
COL_RES_DISCIPLINA = "disciplina"
COL_RES_SECCION = "turma"
COL_RES_DOCENTE = "docente"
COL_RES_CALIFICACION = "calificacion_final_1a5"
COL_RES_ID_ALUMNO = "usuarios_id"
COL_RES_CATRACA = "numero_catraca"
COL_RES_NOMBRE = "nome_sobrenome"

COL_ASIS_PERIODO = "anho"
COL_ASIS_SUBPERIODO = "periodo_anual"
COL_ASIS_SEMESTRE_DISCIPLINA = "semestre_asignatura"
COL_ASIS_DISCIPLINA = "asignatura"
COL_ASIS_SECCION = "seccion"
COL_ASIS_DOCENTE = "docente"
COL_ASIS_MATRICULADOS = "matriculados"
COL_ASIS_PRESENTES = "presentes"
COL_ASIS_AUSENTES = "ausentes"
COL_ASIS_PORC_PRESENCIA = "porc_presencia"
COL_ASIS_TIPO_CLASE = "tipo_clase"
COL_ASIS_FECHA = "fecha"
COL_ASIS_MES = "mes_nombre"
COL_ASIS_MES_NUM = "mes_num"
COL_ASIS_AL_ID = "usuarios_id"
COL_ASIS_AL_CATRACA = "numero_catraca"
COL_ASIS_AL_NOMBRE = "alumno"
COL_ASIS_AL_AULAS = "aulas"

MESES_ES = {
    1: "Enero",
    2: "Febrero",
    3: "Marzo",
    4: "Abril",
    5: "Mayo",
    6: "Junio",
    7: "Julio",
    8: "Agosto",
    9: "Septiembre",
    10: "Octubre",
    11: "Noviembre",
    12: "Diciembre",
}


def prepare_panel_resumen_source(df):
    required_cols = [
        COL_RES_PERIODO,
        COL_RES_SUBPERIODO,
        COL_RES_SEMESTRE_ALUMNO,
        COL_RES_SEMESTRE_DISCIPLINA,
        COL_RES_DISCIPLINA,
        COL_RES_SECCION,
        COL_RES_DOCENTE,
        COL_RES_CALIFICACION,
        COL_RES_ID_ALUMNO,
        COL_RES_CATRACA,
        COL_RES_NOMBRE,
    ]
    missing_cols = [col for col in required_cols if col not in df.columns]
    if missing_cols:
        return pd.DataFrame(), missing_cols

    prepared = df.copy()
    prepared[COL_RES_SEMESTRE_DISCIPLINA] = pd.to_numeric(
        prepared[COL_RES_SEMESTRE_DISCIPLINA], errors="coerce"
    )
    prepared[COL_RES_CALIFICACION] = pd.to_numeric(prepared[COL_RES_CALIFICACION], errors="coerce")
    return prepared, []


def calculate_panel_resumen(df):
    group_cols = [COL_RES_DISCIPLINA, COL_RES_SEMESTRE_DISCIPLINA, COL_RES_SECCION, COL_RES_DOCENTE]
    missing_cols = [col for col in group_cols + [COL_RES_ID_ALUMNO, COL_RES_CALIFICACION] if col not in df.columns]
    if missing_cols:
        return pd.DataFrame(), missing_cols

    df_res = (
        df.groupby(group_cols)
        .agg(
            Total_Matriculados=(COL_RES_ID_ALUMNO, "count"),
            Promedio=(COL_RES_CALIFICACION, "mean"),
        )
        .reset_index()
    )

    df_grades = (
        df.pivot_table(
            index=group_cols,
            columns=COL_RES_CALIFICACION,
            values=COL_RES_ID_ALUMNO,
            aggfunc="count",
            fill_value=0,
        )
        .reset_index()
    )

    for grade in range(1, 6):
        if grade not in df_grades.columns:
            df_grades[grade] = 0

    df_grades = df_grades.rename(columns={grade: f"Calificación {grade}" for grade in range(1, 6)})
    df_final = pd.merge(df_res, df_grades, on=group_cols, how="left")

    df_final["Aprobados"] = (
        df_final["Calificación 2"]
        + df_final["Calificación 3"]
        + df_final["Calificación 4"]
        + df_final["Calificación 5"]
    )
    df_final["Reprobados"] = df_final["Calificación 1"]
    df_final["% de Aprobación"] = df_final.apply(
        lambda row: (row["Aprobados"] / row["Total_Matriculados"]) * 100
        if row["Total_Matriculados"] > 0
        else 0,
        axis=1,
    )
    df_final["% de Reprobación"] = df_final.apply(
        lambda row: (row["Reprobados"] / row["Total_Matriculados"]) * 100
        if row["Total_Matriculados"] > 0
        else 0,
        axis=1,
    )
    return df_final, []


def build_panel_resumen_view(df):
    rename_map = {
        COL_RES_DISCIPLINA: "Asignatura",
        COL_RES_SEMESTRE_DISCIPLINA: "Semestre de la Asignatura",
        COL_RES_SECCION: "Sección",
        COL_RES_DOCENTE: "Docente",
        "Total_Matriculados": "Cantidad de Matriculados",
    }
    cols_order = [
        "Asignatura",
        "Semestre de la Asignatura",
        "Sección",
        "Docente",
        "Cantidad de Matriculados",
        "Calificación 1",
        "Calificación 2",
        "Calificación 3",
        "Calificación 4",
        "Calificación 5",
        "Promedio",
        "% de Aprobación",
        "% de Reprobación",
    ]
    df_view = df.rename(columns=rename_map)
    final_cols = [col for col in cols_order if col in df_view.columns]
    return df_view[final_cols].sort_values(["Asignatura", "Sección"])


def build_panel_alumnos_detail(df):
    cols_detail = [
        COL_RES_CATRACA,
        COL_RES_NOMBRE,
        COL_RES_SEMESTRE_ALUMNO,
        COL_RES_DISCIPLINA,
        COL_RES_SECCION,
        COL_RES_CALIFICACION,
        COL_RES_SEMESTRE_DISCIPLINA,
    ]
    missing_cols = [col for col in cols_detail if col not in df.columns]
    if missing_cols:
        return pd.DataFrame(), missing_cols

    cols_map = {
        COL_RES_CATRACA: "Número de Matrícula",
        COL_RES_NOMBRE: "Nombre y Apellido",
        COL_RES_SEMESTRE_ALUMNO: "Semestre del Alumno",
        COL_RES_DISCIPLINA: "Asignatura",
        COL_RES_SECCION: "Sección",
        COL_RES_CALIFICACION: "Calificación",
        COL_RES_SEMESTRE_DISCIPLINA: "Semestre de la Asignatura",
    }
    detail = df[cols_detail].rename(columns=cols_map)
    return detail.sort_values(["Asignatura", "Sección", "Nombre y Apellido"]), []


def _normalizar_texto(serie):
    """Normaliza una serie de texto a minúsculas sin acentos para filtros y comparaciones."""
    return (
        serie.fillna("")
        .astype(str)
        .str.strip()
        .str.lower()
        .str.normalize("NFKD")
        .str.encode("ascii", errors="ignore")
        .str.decode("ascii")
    )


def _filtrar_practicas_historicas(df):
    """Excluye registros marcados como 'Práctica' previos a 2025.2 (inicio de Biometría)."""
    tipo_clase_norm = _normalizar_texto(df[COL_ASIS_TIPO_CLASE])
    antes_biometria = (df[COL_ASIS_PERIODO] < 2025) | (
        (df[COL_ASIS_PERIODO] == 2025) & (df[COL_ASIS_SUBPERIODO] < 2)
    )
    return df[~(antes_biometria & tipo_clase_norm.eq("practica"))].copy()


def prepare_asistencia_source(df):
    required_cols = [
        COL_ASIS_PERIODO,
        COL_ASIS_SUBPERIODO,
        COL_ASIS_SEMESTRE_DISCIPLINA,
        COL_ASIS_DISCIPLINA,
        COL_ASIS_SECCION,
        COL_ASIS_DOCENTE,
        COL_ASIS_MATRICULADOS,
        COL_ASIS_PRESENTES,
        COL_ASIS_AUSENTES,
        COL_ASIS_PORC_PRESENCIA,
        COL_ASIS_TIPO_CLASE,
        COL_ASIS_FECHA,
    ]
    missing_cols = [col for col in required_cols if col not in df.columns]
    if missing_cols:
        return pd.DataFrame(), missing_cols

    prepared = df.copy()
    prepared[COL_ASIS_PERIODO] = pd.to_numeric(prepared[COL_ASIS_PERIODO], errors="coerce").fillna(0).astype(int)
    prepared[COL_ASIS_SUBPERIODO] = (
        pd.to_numeric(prepared[COL_ASIS_SUBPERIODO], errors="coerce").fillna(0).astype(int)
    )
    prepared[COL_ASIS_SEMESTRE_DISCIPLINA] = (
        pd.to_numeric(prepared[COL_ASIS_SEMESTRE_DISCIPLINA], errors="coerce").fillna(0).astype(int)
    )
    prepared = _filtrar_practicas_historicas(prepared)
    # Validación flexible de fecha: conserva cierres de semestre (ej. julio en 1er periodo)
    # y ofertas trasladadas de periodo (±1 año), descartando únicamente fechas nulas o erróneas.
    prepared[COL_ASIS_FECHA] = pd.to_datetime(prepared[COL_ASIS_FECHA], dayfirst=True, errors="coerce")
    prepared = prepared[prepared[COL_ASIS_FECHA].notna()].copy()
    diferencia_anho = prepared[COL_ASIS_PERIODO] - prepared[COL_ASIS_FECHA].dt.year
    prepared = prepared[diferencia_anho.between(-1, 1)].copy()
    for col in [COL_ASIS_MATRICULADOS, COL_ASIS_PRESENTES, COL_ASIS_AUSENTES]:
        prepared[col] = pd.to_numeric(prepared[col], errors="coerce").fillna(0)
    prepared[COL_ASIS_MES] = prepared[COL_ASIS_FECHA].dt.month.map(MESES_ES)
    prepared[COL_ASIS_MES_NUM] = prepared[COL_ASIS_FECHA].dt.month
    return prepared, []


def calculate_asistencia_metrics(df):
    class_record_cols = [
        COL_ASIS_FECHA,
        COL_ASIS_DISCIPLINA,
        COL_ASIS_SECCION,
        COL_ASIS_DOCENTE,
        COL_ASIS_TIPO_CLASE,
    ]
    total_registros_clase = df[class_record_cols].drop_duplicates().shape[0]
    total_matriculados = df[COL_ASIS_MATRICULADOS].sum()
    promedio_presencia = (
        min(df[COL_ASIS_PRESENTES].sum() / total_matriculados * 100, 100.0)
        if total_matriculados > 0
        else 0
    )
    return (
        df[COL_ASIS_FECHA].nunique(),
        total_registros_clase,
        df[COL_ASIS_DISCIPLINA].nunique(),
        promedio_presencia,
    )


def calculate_asistencia_monthly_summary(df):
    group_cols = [
        COL_ASIS_MES,
        COL_ASIS_MES_NUM,
        COL_ASIS_DISCIPLINA,
        COL_ASIS_SECCION,
        COL_ASIS_DOCENTE,
        COL_ASIS_TIPO_CLASE,
    ]
    class_summary = (
        df.groupby(group_cols, dropna=False)
        .agg(
            Aulas=(COL_ASIS_FECHA, "nunique"),
            Matriculados=(COL_ASIS_MATRICULADOS, "max"),
            Presentes=(COL_ASIS_PRESENTES, "sum"),
        )
        .reset_index()
    )
    class_summary["_base_asistencia"] = class_summary["Aulas"] * class_summary["Matriculados"]

    summary = class_summary.groupby([COL_ASIS_MES, COL_ASIS_MES_NUM], dropna=False).agg(
        Presentes=("Presentes", "sum"),
        _base_asistencia=("_base_asistencia", "sum"),
    ).reset_index()
    denominator = summary["_base_asistencia"]
    summary["% Presentes"] = (summary["Presentes"] / denominator * 100).where(
        denominator > 0, 0
    ).clip(0, 100)
    summary["% Ausentes"] = 100 - summary["% Presentes"]
    summary = summary.drop(columns=["_base_asistencia"], errors="ignore")
    summary = summary.sort_values(COL_ASIS_MES_NUM)
    chart_df = summary.melt(
        id_vars=[COL_ASIS_MES, COL_ASIS_MES_NUM],
        value_vars=["% Presentes", "% Ausentes"],
        var_name="Tipo",
        value_name="Porcentaje",
    )
    return summary, chart_df


def build_asistencia_detail(df):
    group_cols = [COL_ASIS_DISCIPLINA, COL_ASIS_SECCION, COL_ASIS_DOCENTE, COL_ASIS_TIPO_CLASE]
    summary = (
        df.groupby(group_cols, dropna=False)
        .agg(
            Aulas=(COL_ASIS_FECHA, "nunique"),
            Matriculados=(COL_ASIS_MATRICULADOS, "max"),
            Presentes=(COL_ASIS_PRESENTES, "sum"),
            Ausentes=(COL_ASIS_AUSENTES, "sum"),
        )
        .reset_index()
    )

    denominator = summary["Aulas"] * summary["Matriculados"]
    summary["% Presentes"] = (summary["Presentes"] / denominator * 100).where(denominator > 0, 0).clip(0, 100)
    summary["% Ausentes"] = 100 - summary["% Presentes"]

    summary = summary.rename(
        columns={
            COL_ASIS_DISCIPLINA: "Asignatura",
            COL_ASIS_SECCION: "Sección",
            COL_ASIS_DOCENTE: "Docente",
            COL_ASIS_TIPO_CLASE: "Tipo de Clase",
        }
    )
    cols_order = [
        "Asignatura",
        "Sección",
        "Docente",
        "Aulas",
        "Matriculados",
        "% Presentes",
        "% Ausentes",
        "Tipo de Clase",
    ]
    return summary[cols_order].fillna(0).sort_values(["Asignatura", "Sección", "Docente", "Tipo de Clase"])


def build_asistencia_by_date(df):
    detail = df[
        [
        COL_ASIS_FECHA,
        COL_ASIS_DISCIPLINA,
        COL_ASIS_SECCION,
        COL_ASIS_DOCENTE,
        COL_ASIS_TIPO_CLASE,
        COL_ASIS_MATRICULADOS,
        COL_ASIS_PRESENTES,
        COL_ASIS_AUSENTES,
        ]
    ].copy()
    detail["% Presentes"] = (
        detail[COL_ASIS_PRESENTES] / detail[COL_ASIS_MATRICULADOS] * 100
    ).where(detail[COL_ASIS_MATRICULADOS] > 0, 0).clip(0, 100)
    detail["% Ausentes"] = (100 - detail["% Presentes"]).where(detail[COL_ASIS_MATRICULADOS] > 0, 0)
    detail = detail.sort_values(by=[COL_ASIS_FECHA, COL_ASIS_DISCIPLINA, COL_ASIS_SECCION])
    rename_map = {
        COL_ASIS_FECHA: "Fecha",
        COL_ASIS_DISCIPLINA: "Asignatura",
        COL_ASIS_SECCION: "Sección",
        COL_ASIS_DOCENTE: "Docente",
        COL_ASIS_TIPO_CLASE: "Tipo de Clase",
        COL_ASIS_MATRICULADOS: "Matriculados",
    }
    detail = detail.rename(columns=rename_map)
    cols_order = [
        "Fecha",
        "Asignatura",
        "Sección",
        "Docente",
        "Tipo de Clase",
        "Matriculados",
        "% Presentes",
        "% Ausentes",
    ]
    return detail[cols_order].fillna(0)


COLUMNAS_DETALLE_ASISTENCIA_ALUMNOS = [
    "Número de Matrícula",
    "Nombre y Apellido",
    "Semestre",
    "Asignatura",
    "Sección",
    "Docente",
    "Tipo de Clase",
    "Aulas",
    "Presentes",
    "Ausentes",
    "% Presentes",
    "% Ausentes",
]


def preparar_fuente_asistencia_alumnos(df):
    """Valida y normaliza tipos de la fuente de asistencia individual por alumno."""
    columnas_requeridas = [
        COL_ASIS_PERIODO,
        COL_ASIS_SUBPERIODO,
        COL_ASIS_SEMESTRE_DISCIPLINA,
        COL_ASIS_DISCIPLINA,
        COL_ASIS_SECCION,
        COL_ASIS_DOCENTE,
        COL_ASIS_TIPO_CLASE,
        COL_ASIS_AL_ID,
        COL_ASIS_AL_CATRACA,
        COL_ASIS_AL_NOMBRE,
        COL_ASIS_AL_AULAS,
        COL_ASIS_PRESENTES,
        COL_ASIS_AUSENTES,
        COL_ASIS_PORC_PRESENCIA,
    ]
    faltantes = [col for col in columnas_requeridas if col not in df.columns]
    if faltantes:
        return pd.DataFrame(), faltantes

    preparado = df.copy()
    preparado[COL_ASIS_PERIODO] = pd.to_numeric(preparado[COL_ASIS_PERIODO], errors="coerce").fillna(0).astype(int)
    preparado[COL_ASIS_SUBPERIODO] = pd.to_numeric(preparado[COL_ASIS_SUBPERIODO], errors="coerce").fillna(0).astype(int)
    preparado[COL_ASIS_SEMESTRE_DISCIPLINA] = (
        pd.to_numeric(
            preparado[COL_ASIS_SEMESTRE_DISCIPLINA].astype(str).str.extract(r"(\d+)")[0],
            errors="coerce",
        )
        .fillna(0)
        .astype(int)
    )
    for col in [COL_ASIS_AL_AULAS, COL_ASIS_PRESENTES, COL_ASIS_AUSENTES, COL_ASIS_PORC_PRESENCIA]:
        preparado[col] = pd.to_numeric(preparado[col], errors="coerce").fillna(0)
    preparado = _filtrar_practicas_historicas(preparado)
    return preparado, []


def _formatear_matricula(valor):
    """Convierte el número de catraca a entero limpio en texto, evitando sufijos '.0'."""
    if pd.isna(valor):
        return ""
    num = pd.to_numeric(valor, errors="coerce")
    if pd.isna(num):
        return str(valor).strip()
    return str(int(num))


def construir_detalle_asistencia_alumnos(df, busqueda_alumno=""):
    """Agrupa la asistencia individual por alumno, asignatura, sección, docente y tipo
    de clase, recalculando los porcentajes individuales sobre el total de aulas filtradas.
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=COLUMNAS_DETALLE_ASISTENCIA_ALUMNOS)

    cols_agrupacion = [
        COL_ASIS_AL_ID,
        COL_ASIS_AL_CATRACA,
        COL_ASIS_AL_NOMBRE,
        COL_ASIS_SEMESTRE_DISCIPLINA,
        COL_ASIS_DISCIPLINA,
        COL_ASIS_SECCION,
        COL_ASIS_DOCENTE,
        COL_ASIS_TIPO_CLASE,
    ]
    resumen = (
        df.groupby(cols_agrupacion, dropna=False)
        .agg(
            Aulas=(COL_ASIS_AL_AULAS, "sum"),
            Presentes=(COL_ASIS_PRESENTES, "sum"),
            Ausentes=(COL_ASIS_AUSENTES, "sum"),
        )
        .reset_index()
    )

    resumen["Presentes"] = resumen[["Presentes", "Aulas"]].min(axis=1).clip(lower=0)
    resumen["Ausentes"] = (resumen["Aulas"] - resumen["Presentes"]).clip(lower=0)
    resumen["% Presentes"] = (
        (resumen["Presentes"] / resumen["Aulas"] * 100)
        .where(resumen["Aulas"] > 0, 0)
        .clip(0, 100)
    )
    resumen["% Ausentes"] = (100 - resumen["% Presentes"]).where(resumen["Aulas"] > 0, 0)

    resumen["Número de Matrícula"] = resumen[COL_ASIS_AL_CATRACA].apply(_formatear_matricula)
    resumen["Nombre y Apellido"] = resumen[COL_ASIS_AL_NOMBRE].fillna("").astype(str).str.strip()

    resumen = resumen.rename(
        columns={
            COL_ASIS_SEMESTRE_DISCIPLINA: "Semestre",
            COL_ASIS_DISCIPLINA: "Asignatura",
            COL_ASIS_SECCION: "Sección",
            COL_ASIS_DOCENTE: "Docente",
            COL_ASIS_TIPO_CLASE: "Tipo de Clase",
        }
    )

    termino = _normalizar_texto(pd.Series([busqueda_alumno or ""])).iloc[0]
    if termino:
        coincide_nombre = _normalizar_texto(resumen["Nombre y Apellido"]).str.contains(termino, regex=False)
        coincide_mat = _normalizar_texto(resumen["Número de Matrícula"]).str.contains(termino, regex=False)
        resumen = resumen[coincide_nombre | coincide_mat].copy()

    if resumen.empty:
        return pd.DataFrame(columns=COLUMNAS_DETALLE_ASISTENCIA_ALUMNOS)

    return (
        resumen[COLUMNAS_DETALLE_ASISTENCIA_ALUMNOS]
        .sort_values(["Asignatura", "Sección", "Nombre y Apellido", "Tipo de Clase"])
        .reset_index(drop=True)
    )
