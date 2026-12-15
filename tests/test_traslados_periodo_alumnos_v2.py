import logging
import unittest
from unittest.mock import patch

import pandas as pd

with patch("utils.system_logging.get_logger", return_value=logging.getLogger(__name__)):
    from services.etl import alumnos_etl as etl


MOVIMIENTOS_ESPERADOS = [
    ("2020.2", 7, "2021.1"),
    ("2021.1", 8, "2021.2"),
    ("2021.2", 9, "2022.1"),
    ("2022.1", 10, "2022.2"),
    ("2022.2", 11, "2023.1"),
    ("2023.1", 12, "2023.2"),
]
ALUMNO_CONVALIDADO = 9434


def fila(usuario, periodo, semestre, matricula, nota=75):
    ano, subperiodo = map(int, periodo.split("."))
    return {
        "usuarios_id": usuario,
        "ano_periodo_letivo": ano,
        "periodo_anual_periodo_letivo": subperiodo,
        "semestre_alumno": semestre,
        "id_periodo_letivo": 100000 + matricula,
        "id_matricula_disciplina": matricula,
        "disciplina": f"Asignatura {matricula}",
        "semestre_disciplina": semestre,
        "calificacion_final": nota,
        "resultado_final": "APROBADO",
        "turma": "A",
    }


class TestTrasladosPeriodoAlumnosV2(unittest.TestCase):
    def setUp(self):
        registros = []
        for indice, (origen, semestre, destino) in enumerate(MOVIMIENTOS_ESPERADOS):
            registros.append(fila(ALUMNO_CONVALIDADO, origen, semestre, indice))
            registros.append(fila(900000 + indice, destino, semestre, 100 + indice))
        self.datos = pd.DataFrame(registros)

    def test_traslada_las_seis_celdas_y_conserva_asignaturas_y_notas(self):
        original = self.datos.copy(deep=True)
        resultado = etl.aplicar_traslados_periodo_v2(self.datos)
        for indice, (_, semestre, destino) in enumerate(MOVIMIENTOS_ESPERADOS):
            alumno = resultado.loc[resultado["id_matricula_disciplina"].eq(indice)].iloc[0]
            ano, subperiodo = map(int, destino.split("."))
            self.assertEqual(alumno["ano_periodo_letivo"], ano)
            self.assertEqual(alumno["periodo_anual_periodo_letivo"], subperiodo)
            self.assertEqual(alumno["semestre_alumno"], semestre)

        columnas = original.columns.drop(["ano_periodo_letivo", "periodo_anual_periodo_letivo"])
        pd.testing.assert_frame_equal(original[columnas], resultado[columnas])
        pd.testing.assert_frame_equal(original, self.datos)
        self.assertEqual(len(original), len(resultado))

    def test_reaplicar_conserva_el_resultado(self):
        resultado = etl.aplicar_traslados_periodo_v2(self.datos)
        pd.testing.assert_frame_equal(resultado, etl.aplicar_traslados_periodo_v2(resultado))

    def test_alumno_ya_presente_en_el_mismo_semestre_cuenta_una_vez(self):
        datos = pd.DataFrame([
            fila(ALUMNO_CONVALIDADO, "2021.1", 8, 1, 70),
            fila(ALUMNO_CONVALIDADO, "2021.2", 8, 2, 85),
        ])
        resultado = etl.aplicar_traslados_periodo_v2(datos)
        self.assertTrue(resultado["periodo_anual_periodo_letivo"].eq(2).all())
        self.assertEqual(resultado["usuarios_id"].nunique(), 1)
        self.assertEqual(len(resultado), 2)
        self.assertEqual(resultado["calificacion_final"].to_list(), [70, 85])

    def test_alumno_ya_presente_en_otro_semestre_queda_en_el_solicitado(self):
        datos = pd.DataFrame([
            fila(ALUMNO_CONVALIDADO, "2020.2", 7, 1, 70),
            fila(ALUMNO_CONVALIDADO, "2021.1", 5, 2, 85),
        ])
        resultado = etl.aplicar_traslados_periodo_v2(datos)
        self.assertTrue(resultado["ano_periodo_letivo"].eq(2021).all())
        self.assertTrue(resultado["periodo_anual_periodo_letivo"].eq(1).all())
        self.assertTrue(resultado["semestre_alumno"].eq(7).all())
        self.assertEqual(resultado["calificacion_final"].to_list(), [70, 85])
        self.assertEqual(resultado["semestre_disciplina"].to_list(), [7, 5])
        grupos = ["usuarios_id", "ano_periodo_letivo", "periodo_anual_periodo_letivo"]
        self.assertEqual(resultado.groupby(grupos)["semestre_alumno"].nunique().max(), 1)

    def test_otros_alumnos_y_periodos_conservan_sus_registros(self):
        datos = pd.DataFrame([
            fila(900000, "2020.2", 7, 1),
            fila(ALUMNO_CONVALIDADO, "2026.1", 7, 2),
            fila(ALUMNO_CONVALIDADO, "2020.2", 6, 3),
        ])
        pd.testing.assert_frame_equal(datos, etl.aplicar_traslados_periodo_v2(datos))

    def test_los_totales_por_semestre_cierran_con_alumnos_unicos(self):
        resultado = etl.aplicar_traslados_periodo_v2(self.datos)
        periodo = ["ano_periodo_letivo", "periodo_anual_periodo_letivo"]
        por_semestre = resultado.groupby([*periodo, "semestre_alumno"])["usuarios_id"].nunique()
        por_periodo = resultado.groupby(periodo)["usuarios_id"].nunique()
        pd.testing.assert_series_equal(
            por_semestre.groupby(level=[0, 1]).sum(), por_periodo,
        )

    def test_la_entrada_normal_de_v2_aplica_el_traslado_despues_del_corte(self):
        registros = []
        pares = {}
        for indice, (origen_crudo, semestre, periodo_poblacion) in enumerate(etl.CELDAS_AJUSTE_CONVALIDADOS):
            registros.append(fila(ALUMNO_CONVALIDADO, origen_crudo, semestre, indice))
            pares[(ALUMNO_CONVALIDADO, periodo_poblacion)] = semestre
        with patch.object(etl, "aplicar_ajustes_direccion_v2", side_effect=lambda df: df.copy()):
            resultado = etl.generar_alumnos_v2(
                pd.DataFrame(registros), {ALUMNO_CONVALIDADO}, pares_activos=pares,
            )
        self.assertEqual(len(resultado), 6)
        for indice, (_, semestre, destino) in enumerate(MOVIMIENTOS_ESPERADOS):
            alumno = resultado.loc[resultado["id_matricula_disciplina"].eq(indice)].iloc[0]
            ano, subperiodo = map(int, destino.split("."))
            self.assertEqual(alumno["ano_periodo_letivo"], ano)
            self.assertEqual(alumno["periodo_anual_periodo_letivo"], subperiodo)
            self.assertEqual(alumno["semestre_alumno"], semestre)

    def test_dataframe_vacio(self):
        datos = self.datos.iloc[0:0]
        pd.testing.assert_frame_equal(datos, etl.aplicar_traslados_periodo_v2(datos))


if __name__ == "__main__":
    unittest.main()
