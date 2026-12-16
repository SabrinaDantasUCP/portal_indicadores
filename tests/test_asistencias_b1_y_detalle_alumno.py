# -*- coding: utf-8 -*-
"""
tests/test_asistencias_b1_y_detalle_alumno.py

Pruebas unitarias para:
1. Variante B1 en asistencias V2 (techo máximo igual a la población oficial por sección
   preservando el porcentaje de asistencia previo y sin inflar materias con menos alumnos).
2. Alineación del segundo traslado oficial de convalidados (PR #6) en asistencias V2 sin afectar V1.
3. Flexibilización de `prepare_asistencia_source` para conservar clases de cierre en julio
   y ofertas trasladadas (±1 año), descartando fechas nulas o fuera de rango.
4. Generación de detalle individual por alumno (`generar_asistencia_por_alumno`) y vista/cálculo
   en tablero (`preparar_fuente_asistencia_alumnos`, `construir_detalle_asistencia_alumnos`,
   `cargar_asistencia_alumnos`).
"""

import logging
import os
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

with patch("utils.system_logging.get_logger", return_value=logging.getLogger(__name__)):
    from services.etl import asistencias_etl as etl_asis
    from services.calculations import panel_academico as calc
    from services.data import asistencia as data_asis


class TestAsistenciasB1YDetalleAlumno(unittest.TestCase):
    def test_variante_b1_recorta_exceso_preservando_porcentaje_y_no_infla_menores(self):
        # Sección C oficial en 2025-1 Sem 6 tiene 93 alumnos.
        # Oferta 9423 tiene 108 alumnos (debe recortarse a 93); oferta 9425 tiene 88 (debe quedar en 88).
        filas_pool = []
        pares = {}
        for uid in range(1, 109):
            filas_pool.append(
                {
                    "oferta_disciplina_id": 9423,
                    "ano": 2025,
                    "periodo_anual": 1,
                    "usuarios_id": uid,
                    "status_matricula_curso": 1,
                    "semestre_alumno": 6,
                    "semestre_disciplina": 6,
                    "disciplinas_id": 32,
                    "disciplina": "Anatomía Patológica II",
                    "turma": "D",
                    "alumno": f"Alumno {uid}",
                    "numero_catraca": 1000 + uid,
                }
            )
            pares[(uid, "2025.1")] = 6

        for uid in range(1, 89):
            filas_pool.append(
                {
                    "oferta_disciplina_id": 9425,
                    "ano": 2025,
                    "periodo_anual": 1,
                    "usuarios_id": uid,
                    "status_matricula_curso": 1,
                    "semestre_alumno": 6,
                    "semestre_disciplina": 6,
                    "disciplinas_id": 33,
                    "disciplina": "Farmacología II",
                    "turma": "D",
                    "alumno": f"Alumno {uid}",
                    "numero_catraca": 1000 + uid,
                }
            )

        pool_base = pd.DataFrame(filas_pool)
        df_final = pd.DataFrame(
            [
                {
                    "oferta_disciplina_id": 9423,
                    "anho": 2025,
                    "periodo_anual": 1,
                    "semestre_asignatura": 6,
                    "seccion": "D",  # Se renombra a 'C' antes de evaluar el techo oficial
                    "matriculados": 108,
                    "presentes": 81,  # 75.00%
                },
                {
                    "oferta_disciplina_id": 9425,
                    "anho": 2025,
                    "periodo_anual": 1,
                    "semestre_asignatura": 6,
                    "seccion": "D",
                    "matriculados": 88,
                    "presentes": 44,  # 50.00%
                },
            ]
        )

        techos = {(2025, 1, 6, "C"): 93}
        out = etl_asis._aplicar_metricas_v2_preservando_porcentaje(
            df_final,
            pool_base,
            pares_activos=pares,
            techos_seccion_oficial=techos,
        )

        fila_recortada = out[out["oferta_disciplina_id"] == 9423].iloc[0]
        self.assertEqual(fila_recortada["seccion"], "C")
        self.assertEqual(int(fila_recortada["matriculados"]), 93)
        self.assertAlmostEqual(float(fila_recortada["porc_presencia"]), 75.00, places=2)
        self.assertGreaterEqual(int(fila_recortada["ausentes"]), 0)

        fila_menor = out[out["oferta_disciplina_id"] == 9425].iloc[0]
        self.assertEqual(fila_menor["seccion"], "C")
        self.assertEqual(int(fila_menor["matriculados"]), 88)
        self.assertEqual(int(fila_menor["presentes"]), 44)
        self.assertEqual(int(fila_menor["ausentes"]), 44)
        self.assertAlmostEqual(float(fila_menor["porc_presencia"]), 50.00, places=2)

    def test_segundo_traslado_convalidados_pr6_mueve_v2_sin_afectar_v1(self):
        # Convalidado ID 9434: SysEduca crudo 2020.1 Sem 7 -> 1er desplazamiento 2020.2 -> 2do desplazamiento PR #6 a 2021.1.
        uid_conv = 9434
        df_matriculados = pd.DataFrame(
            [
                {
                    "oferta_disciplina_id": 7777,
                    "ano_id": 10,
                    "ano": 2020,
                    "periodo_anual_id": 1,
                    "periodo_anual": 1,
                    "disciplinas_id": 42,
                    "disciplina": "Anestesiología",
                    "id_semestre_disciplina": 7,
                    "semestre_disciplina": 7,
                    "turma_id": 1,
                    "turma": "A",
                    "funcionario_id": 1,
                    "docente": "Docente Prueba",
                    "sala_id": 1,
                    "sala": "Aula 1",
                    "p_local_id": 1,
                    "local": "CDE",
                    "usuarios_id": uid_conv,
                    "status_matricula_curso": 1,
                    "semestre_alumno": 7,
                    "alumno": "Alumno Convalidado",
                    "numero_catraca": 5555,
                },
                {
                    "oferta_disciplina_id": 7777,
                    "ano_id": 10,
                    "ano": 2020,
                    "periodo_anual_id": 1,
                    "periodo_anual": 1,
                    "disciplinas_id": 42,
                    "disciplina": "Anestesiología",
                    "id_semestre_disciplina": 7,
                    "semestre_disciplina": 7,
                    "turma_id": 1,
                    "turma": "A",
                    "funcionario_id": 1,
                    "docente": "Docente Prueba",
                    "sala_id": 1,
                    "sala": "Aula 1",
                    "p_local_id": 1,
                    "local": "CDE",
                    "usuarios_id": 999991,  # Segundo convalidado en misma oferta
                    "status_matricula_curso": 1,
                    "semestre_alumno": 7,
                    "alumno": "Otro Alumno",
                    "numero_catraca": 5556,
                },
            ]
        )
        # Reemplazar temporalmente el segundo ID como convalidado también o incluirlo en pares solo para 9434:
        # En V1 ambos quedan en 2020-1; en V2 solo 9434 entra por pares_activos y se mueve a 2021-1.
        detalle_sys = pd.DataFrame(
            [
                {
                    "clase_id": 1,
                    "oferta_disciplina_id": 7777,
                    "fecha": "2020-04-15",
                    "usuarios_id": uid_conv,
                    "presente": True,
                }
            ]
        )
        pares = {(uid_conv, "2020.2"): 7}

        # V1 no debe desplazarse (conserva 2020-1)
        out_v1 = etl_asis.agregar_syseduca(detalle_sys, df_matriculados, ids_activos=None)
        self.assertEqual(int(out_v1.iloc[0]["anho"]), 2020)
        self.assertEqual(int(out_v1.iloc[0]["periodo_anual"]), 1)

        # V2 debe desplazarse a 2021-1 tras aplicar CELDAS_AJUSTE_CONVALIDADOS + CELDAS_TRASLADO_ALUMNOS_V2
        with patch.object(etl_asis, "_cargar_techos_seccion_oficial_v2", return_value={}):
            out_v2 = etl_asis.agregar_syseduca(
                detalle_sys,
                df_matriculados,
                ids_activos={uid_conv},
                pares_activos=pares,
            )
        self.assertEqual(int(out_v2.iloc[0]["anho"]), 2021)
        self.assertEqual(int(out_v2.iloc[0]["periodo_anual"]), 1)
        self.assertEqual(int(out_v2.iloc[0]["matriculados"]), 1)

    def test_prepare_asistencia_source_conserva_julio_y_traslados_y_descarta_corruptas(self):
        df = pd.DataFrame(
            [
                # Clase de cierre en julio en 1er subperiodo (debe conservarse)
                {
                    "anho": 2025,
                    "periodo_anual": 1,
                    "semestre_asignatura": 3,
                    "asignatura": "Fisiología I",
                    "seccion": "A",
                    "docente": "Doc 1",
                    "matriculados": 80,
                    "presentes": 72,
                    "ausentes": 8,
                    "porc_presencia": 90.0,
                    "tipo_clase": "Teórica",
                    "fecha": "10/07/2025",
                },
                # Oferta trasladada +1 periodo/año (debe conservarse)
                {
                    "anho": 2021,
                    "periodo_anual": 1,
                    "semestre_asignatura": 7,
                    "asignatura": "Anestesiología",
                    "seccion": "A",
                    "docente": "Doc 2",
                    "matriculados": 50,
                    "presentes": 45,
                    "ausentes": 5,
                    "porc_presencia": 90.0,
                    "tipo_clase": "Teórica",
                    "fecha": "15/10/2020",
                },
                # Fecha nula y fecha fuera de rango ±1 año (deben descartarse)
                {
                    "anho": 2023,
                    "periodo_anual": 2,
                    "semestre_asignatura": 2,
                    "asignatura": "Histología II",
                    "seccion": "A",
                    "docente": "Doc 3",
                    "matriculados": 60,
                    "presentes": 50,
                    "ausentes": 10,
                    "porc_presencia": 83.33,
                    "tipo_clase": "Teórica",
                    "fecha": "10/08/2025",
                },
                {
                    "anho": 2023,
                    "periodo_anual": 2,
                    "semestre_asignatura": 2,
                    "asignatura": "Histología II",
                    "seccion": "A",
                    "docente": "Doc 3",
                    "matriculados": 60,
                    "presentes": 50,
                    "ausentes": 10,
                    "porc_presencia": 83.33,
                    "tipo_clase": "Teórica",
                    "fecha": None,
                },
            ]
        )

        prep, faltantes = calc.prepare_asistencia_source(df)
        self.assertEqual(faltantes, [])
        self.assertEqual(len(prep), 2)
        self.assertEqual(sorted(prep["asignatura"].tolist()), ["Anestesiología", "Fisiología I"])

    def test_generar_y_construir_detalle_por_alumno_y_carga_segura(self):
        # Dos alumnos en SysEduca (2 clases teóricas) y Biometría (2 clases prácticas)
        df_matriculados = pd.DataFrame(
            [
                {
                    "oferta_disciplina_id": 101,
                    "ano_id": 1,
                    "ano": 2024,
                    "periodo_anual_id": 1,
                    "periodo_anual": 1,
                    "disciplinas_id": 6,
                    "disciplina": "Anatomía I",
                    "id_semestre_disciplina": 1,
                    "semestre_disciplina": 1,
                    "turma_id": 1,
                    "turma": "A",
                    "funcionario_id": 10,
                    "docente": "maría lópez",
                    "sala_id": 1,
                    "sala": "Aula 1",
                    "p_local_id": 1,
                    "local": "CDE",
                    "usuarios_id": 501,
                    "status_matricula_curso": 1,
                    "semestre_alumno": 1,
                    "alumno": "josé álvarez",
                    "numero_catraca": 9001,
                },
                {
                    "oferta_disciplina_id": 101,
                    "ano_id": 1,
                    "ano": 2024,
                    "periodo_anual_id": 1,
                    "periodo_anual": 1,
                    "disciplinas_id": 6,
                    "disciplina": "Anatomía I",
                    "id_semestre_disciplina": 1,
                    "semestre_disciplina": 1,
                    "turma_id": 1,
                    "turma": "A",
                    "funcionario_id": 10,
                    "docente": "maría lópez",
                    "sala_id": 1,
                    "sala": "Aula 1",
                    "p_local_id": 1,
                    "local": "CDE",
                    "usuarios_id": 502,
                    "status_matricula_curso": 1,
                    "semestre_alumno": 1,
                    "alumno": "ana silva",
                    "numero_catraca": 9002,
                },
                {
                    "oferta_disciplina_id": 202,
                    "ano_id": 2,
                    "ano": 2025,
                    "periodo_anual_id": 2,
                    "periodo_anual": 2,
                    "disciplinas_id": 7,
                    "disciplina": "Anatomía II",
                    "id_semestre_disciplina": 2,
                    "semestre_disciplina": 2,
                    "turma_id": 2,
                    "turma": "B",
                    "funcionario_id": 11,
                    "docente": "carlos ruiz",
                    "sala_id": 2,
                    "sala": "Lab 1",
                    "p_local_id": 1,
                    "local": "CDE",
                    "usuarios_id": 501,
                    "status_matricula_curso": 1,
                    "semestre_alumno": 2,
                    "alumno": "josé álvarez",
                    "numero_catraca": 9001,
                },
            ]
        )
        detalle_sys = pd.DataFrame(
            [
                {"clase_id": 1, "oferta_disciplina_id": 101, "fecha": "2024-03-01", "usuarios_id": 501, "presente": True},
                {"clase_id": 2, "oferta_disciplina_id": 101, "fecha": "2024-03-08", "usuarios_id": 501, "presente": False},
                {"clase_id": 1, "oferta_disciplina_id": 101, "fecha": "2024-03-01", "usuarios_id": 502, "presente": True},
                {"clase_id": 2, "oferta_disciplina_id": 101, "fecha": "2024-03-08", "usuarios_id": 502, "presente": True},
            ]
        )
        df_crudo_bio = pd.DataFrame(
            [
                {"fecha": "2025-09-01", "planificacion_horario_id": 10, "oferta": 202, "system_id": 501, "tipo_clase": "Práctica"},
                {"fecha": "2025-09-08", "planificacion_horario_id": 10, "oferta": 202, "system_id": 501, "tipo_clase": "Práctica"},
            ]
        )

        df_pa = etl_asis.generar_asistencia_por_alumno(
            detalle_sys,
            df_crudo_bio,
            df_matriculados,
            ids_activos={501, 502},
            pares_activos={(501, "2024.1"): 1, (502, "2024.1"): 1, (501, "2025.2"): 2},
        )
        self.assertEqual(len(df_pa), 3)

        prep, faltantes = calc.preparar_fuente_asistencia_alumnos(df_pa)
        self.assertEqual(faltantes, [])

        # Búsqueda sin tildes ("jose alvarez") debe encontrar sus 2 materias (2024.1 Teórica + 2025.2 Práctica)
        tabla_jose = calc.construir_detalle_asistencia_alumnos(prep, busqueda_alumno="jose alvarez")
        self.assertEqual(len(tabla_jose), 2)
        fila_ana_1 = tabla_jose[tabla_jose["Asignatura"] == "Anatomía I"].iloc[0]
        self.assertEqual(fila_ana_1["Número de Matrícula"], "9001")
        self.assertEqual(int(fila_ana_1["Aulas"]), 2)
        self.assertEqual(int(fila_ana_1["Presentes"]), 1)
        self.assertEqual(int(fila_ana_1["Ausentes"]), 1)
        self.assertAlmostEqual(float(fila_ana_1["% Presentes"]), 50.00, places=2)
        self.assertAlmostEqual(float(fila_ana_1["% Ausentes"]), 50.00, places=2)

        # Búsqueda por número de matrícula ("9002") -> Ana Silva con 100%
        tabla_ana = calc.construir_detalle_asistencia_alumnos(prep, busqueda_alumno="9002")
        self.assertEqual(len(tabla_ana), 1)
        self.assertEqual(tabla_ana.iloc[0]["Nombre y Apellido"], "Ana Silva")
        self.assertAlmostEqual(float(tabla_ana.iloc[0]["% Presentes"]), 100.00, places=2)

        # Carga segura cuando no existe archivo vs cuando existe
        self.assertTrue(data_asis.cargar_asistencia_alumnos("ruta/inexistente/no_existe.parquet").empty)
        with tempfile.TemporaryDirectory() as tmp_dir:
            ruta_pq = os.path.join(tmp_dir, "asistencia_por_alumno_test.parquet")
            df_pa.to_parquet(ruta_pq, index=False)
            leido = data_asis.cargar_asistencia_alumnos(ruta_pq)
            self.assertEqual(len(leido), 3)


if __name__ == "__main__":
    unittest.main()
