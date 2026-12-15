"""
services/etl/alumnos_etl.py

Funciones puras de extracción/transformación del ETL de alumnos (matrículas +
notas -> alumnos_v1/alumnos_v2) — sin código ejecutable a nivel de módulo, así
que es seguro hacer `from services.etl.alumnos_etl import ...` desde el admin
module o desde el cron runner (services/etl/alumnos_runner.py) sin disparar
consultas.

A diferencia del ETL de encuestas, esto NO necesita la VPN PPTP del ERP: se
conecta directo a MYSQL_HOST_SYS (base "syseduca"), un host externo accesible
por red normal.

Para uso manual/notebook, ver scripts/etl_alumnos.py, que ahora es solo un
wrapper fino sobre este módulo.

Flujo:
  1. procesar_anos(anos)      -> 1 query MySQL por año (matrículas + notas),
                                  concatenadas en un único DataFrame.
  2. generar_alumnos_v1(df)   -> aplica mapeos de disciplina, cálculo de
                                  aprobación/escala, cohortes, trayectoria
                                  académica y cruce con egresados.
  3. generar_alumnos_v2(df_v1) -> restringe a los ids activos subidos en la
                                  pantalla de admin "Alumnos Activos" (ver
                                  services/etl/activos_ids.py) y aplica
                                  correcciones puntuales conocidas.
"""

import os

import mysql.connector
import numpy as np
import pandas as pd
from mysql.connector import Error
from dotenv import load_dotenv

from utils.system_logging import get_logger

load_dotenv()

log = get_logger()

# ─────────────────────────────────────────────
# CONEXAO
# ─────────────────────────────────────────────

def obtener_conexion():
    try:
        return mysql.connector.connect(
            host=os.getenv("MYSQL_HOST_SYS"),
            user=os.getenv("MYSQL_USER_SYS"),
            password=os.getenv("MYSQL_PASSWORD_SYS"),
            database=os.getenv("MYSQL_DB_SYS"),
            port=os.getenv("MYSQL_PORT_SYS", "3306"),
            connection_timeout=300,
        )
    except Error as e:
        log.error("Erro de conexão MySQL (syseduca): %s", e)
        return None


# ─────────────────────────────────────────────
# QUERY
# ─────────────────────────────────────────────

def get_query(ano_loop):
    """matricula_disciplina/oferta_disciplina son LEFT JOIN (no INNER):
    un alumno con matricula_curso/periodo_letivo válido pero SIN ninguna
    disciplina matriculada en ese periodo (status=1) igual entra, con una
    única fila con los campos de disciplina/nota en NULL. Antes de este
    cambio esos alumnos quedaban totalmente ausentes de alumnos_v1/v2 para
    ese periodo -- lo cual hacía que el periodo x semestre de alumnos_v2
    no pudiera coincidir con el cálculo de
    services/etl/activos_criterios_etl.py (que no exige disciplina, solo
    periodo_letivo) ni con una tabla de referencia externa. Ver el manejo
    de estas filas "sin disciplina" en generar_alumnos_v1 (tipo_disciplina
    = 'Sin Disciplina', resultado_final = 'N/A' -- no cuentan como
    aprobado ni reprobado)."""
    return f"""
    WITH alumnos_cde AS (
        SELECT DISTINCT m.usuarios_id
        FROM ucp.matricula_curso m
        JOIN ucp.periodo_letivo p ON p.matricula_curso_id = m.id
        JOIN ucp.ano a ON p.ano_id = a.id
        WHERE a.nome = {ano_loop}
          AND p.config_filial_id IN (1, 3)
          AND p.status = 1
    ),

    -- Limita ao ano corrente antes do ROW_NUMBER — evita varrer a tabela inteira
    melhor_tentativa AS (
        SELECT *
        FROM (
            SELECT et.*,
                   ROW_NUMBER() OVER (
                       PARTITION BY ex_examen_id, oferta_disciplina_id, usuarios_id
                       ORDER BY nota DESC, id ASC
                   ) AS rn
            FROM ucp.ex_tentativa et
            WHERE et.status = 1
              AND et.usuarios_id IN (SELECT usuarios_id FROM alumnos_cde)
        ) ranked
        WHERE rn = 1
    ),

    melhor_trabalho AS (
        SELECT *
        FROM (
            SELECT ta.*,
                   ROW_NUMBER() OVER (
                       PARTITION BY ex_trabalhos_id, oferta_disciplina_id, usuarios_id
                       ORDER BY nota DESC, id ASC
                   ) AS rn
            FROM ucp.ex_trabalhos_aluno ta
            WHERE ta.status = 1
              AND ta.usuarios_id IN (SELECT usuarios_id FROM alumnos_cde)
        ) ranked
        WHERE rn = 1
    ),

    max_pl_trabalho AS (
        SELECT oferta_disciplina_id, usuarios_id,
               MAX(periodo_letivo_id) AS periodo_letivo_id
        FROM ucp.ex_tentativa
        WHERE usuarios_id IN (SELECT usuarios_id FROM alumnos_cde)
        GROUP BY oferta_disciplina_id, usuarios_id
    ),

    -- Respaldo de periodo_letivo para trabajos en materias sin exámenes (ej. Titulación)
    max_pl_trabalho_mat AS (
        SELECT md.oferta_disciplina_id, mc.usuarios_id,
               MAX(md.periodo_letivo_id) AS periodo_letivo_id
        FROM ucp.matricula_disciplina md
        JOIN ucp.periodo_letivo pl_m ON pl_m.id = md.periodo_letivo_id
        JOIN ucp.ano a_m ON a_m.id = pl_m.ano_id
        JOIN ucp.matricula_curso mc ON mc.id = pl_m.matricula_curso_id
        WHERE a_m.nome = {ano_loop}
          AND md.status = 1
          AND pl_m.status = 1
          AND pl_m.config_filial_id IN (1, 3)
          AND mc.status != 5
        GROUP BY md.oferta_disciplina_id, mc.usuarios_id
    ),

    coord_notas_aux AS (
        SELECT
            od.id AS oferta_disciplina_id,
            CAST(aluno.id_aluno AS UNSIGNED) AS id_alumno,
            MAX(CASE
                WHEN (f2.nome LIKE '%Recuperat%' OR f2.nome LIKE '%Regulariza%')
                    AND (f3.nome LIKE '%1%Parcial%' OR f3.nome LIKE '%Pratico%'
                        OR (f3.nome LIKE '%Parcial%' AND f3.nome NOT LIKE '%2%'))
                THEN nv.nota_val ELSE 0
            END) AS nota_maior_p1_recup,
            MAX(CASE
                WHEN (f2.nome LIKE '%Recuperat%' OR f2.nome LIKE '%Regulariza%')
                    AND f3.nome LIKE '%2%Parcial%'
                THEN nv.nota_val ELSE 0
            END) AS nota_maior_p2_recup,
            MAX(CASE
                WHEN f2.nome LIKE '%Complementar%'
                THEN nv.nota_val ELSE 0
            END) AS nota_maior_complementar,
            MAX(CASE
                WHEN (f2.nome LIKE '%Ordinario%' OR f2.nome LIKE '%Práctica%')
                    AND (f3.nome LIKE '%Final%' OR f3.nome LIKE '%Examen%' OR f3.nome LIKE '%Exame%')
                THEN nv.nota_val ELSE 0
            END) AS nota_maior_prova_final
        FROM ucp.coord_avaliacao c
        JOIN ucp.finan_oferta       f   ON f.id  = c.finan_oferta_id
        JOIN ucp.finan_centro_custo f2  ON f2.id = f.finan_centro_custo_id
        JOIN ucp.finan_departamento f3  ON f3.id = f.finan_departamento_id
        JOIN ucp.oferta_disciplina  od  ON od.id = c.oferta_disciplina_id
        JOIN ucp.matricula_disciplina md ON md.oferta_disciplina_id = od.id
        JOIN ucp.periodo_letivo     pl  ON pl.id = md.periodo_letivo_id
        JOIN ucp.matricula_curso    mc  ON mc.id = pl.matricula_curso_id
        JOIN ucp.ano                ano ON ano.id = pl.ano_id
        JOIN alumnos_cde            ac  ON mc.usuarios_id = ac.usuarios_id
        CROSS JOIN JSON_TABLE(
            JSON_KEYS(c.notas, '$[0]'),
            '$[*]' COLUMNS (id_aluno VARCHAR(50) PATH '$')
        ) AS aluno
        JOIN LATERAL (
            SELECT CAST(
                NULLIF(TRIM(JSON_UNQUOTE(JSON_EXTRACT(c.notas, CONCAT('$[0]."', aluno.id_aluno, '"')))), '')
            AS DECIMAL(10,2)) AS nota_val
        ) nv ON nv.nota_val IS NOT NULL
        WHERE c.status = 1
          AND md.status = 1
          AND ano.nome = {ano_loop}
          AND mc.usuarios_id = CAST(aluno.id_aluno AS UNSIGNED)
        GROUP BY od.id, aluno.id_aluno
    ),

    base_unificada_raw AS (
        -- PARTE 1: EXAMES
        SELECT
            et.id, et.status,
            ano.nome             AS periodo,
            pa.descricao         AS sub_periodo,
            semestre.nome        AS semestre,
            cf.nome              AS filial,
            d.id                 AS id_asignatura,
            d.nome               AS asignatura,
            et.periodo_letivo_id AS id_periodo_lectivo,
            u.id                 AS id_alumno,
            te.id                AS tipo_examen_id,
            CONCAT('EXAM_', te.id) AS id_componente,
            te.nome              AS tipo_examen,
            et.created_at        AS fecha_evaluacion,
            et.nota              AS puntos_logrados,
            'novo'               AS sistema
        FROM melhor_tentativa et
        JOIN alumnos_cde        ac  ON ac.usuarios_id = et.usuarios_id
        JOIN ucp.ex_examen      ex  ON ex.id  = et.ex_examen_id
        JOIN ucp.ex_tipo_examen te  ON te.id  = ex.tipo_examen_id
        JOIN ucp.usuarios       u   ON u.id   = et.usuarios_id
        JOIN ucp.oferta_disciplina od ON od.id = et.oferta_disciplina_id
        JOIN ucp.disciplinas    d   ON d.id   = od.disciplinas_id
        JOIN ucp.periodo_letivo pl  ON pl.id  = et.periodo_letivo_id
        JOIN ucp.ano            ano ON ano.id = pl.ano_id
        JOIN ucp.periodo_anual  pa  ON pa.id  = pl.periodo_anual_id
        JOIN ucp.semestre       semestre ON semestre.id = pl.semestre_id
        JOIN ucp.config_filial  cf  ON cf.id  = u.config_filial_id
        WHERE ano.nome = {ano_loop}

        UNION ALL

        -- PARTE 2a: TRABALHOS (vinculados vía ex_tentativa)
        SELECT
            ta.id, ta.status,
            ano.nome,
            pa.descricao,
            semestre.nome,
            cf.nome,
            d.id,
            d.nome,
            pl.id,
            u.id,
            999                              AS tipo_examen_id,
            CONCAT('TRAB_', ta.ex_trabalhos_id) AS id_componente,
            'Trabajo'                        AS tipo_examen,
            ta.created_at                    AS fecha_evaluacion,
            CAST(ta.nota AS DECIMAL(10,2))   AS puntos_logrados,
            'novo'                           AS sistema
        FROM melhor_trabalho ta
        JOIN alumnos_cde        ac  ON ac.usuarios_id = ta.usuarios_id
        JOIN ucp.usuarios       u   ON u.id  = ta.usuarios_id
        JOIN ucp.oferta_disciplina od ON od.id = ta.oferta_disciplina_id
        JOIN ucp.disciplinas    d   ON d.id  = od.disciplinas_id
        JOIN max_pl_trabalho    mpl ON mpl.oferta_disciplina_id = od.id
                                   AND mpl.usuarios_id = u.id
        JOIN ucp.periodo_letivo pl  ON pl.id = mpl.periodo_letivo_id
        JOIN ucp.ano            ano ON ano.id = pl.ano_id
        JOIN ucp.periodo_anual  pa  ON pa.id  = pl.periodo_anual_id
        JOIN ucp.semestre       semestre ON semestre.id = pl.semestre_id
        JOIN ucp.config_filial  cf  ON cf.id  = u.config_filial_id
        WHERE ano.nome = {ano_loop}

        UNION ALL

        -- PARTE 2b: TRABALHOS SIN EXAMEN (respaldo vía matricula_disciplina, ej. Titulación)
        SELECT
            ta.id, ta.status,
            ano.nome,
            pa.descricao,
            semestre.nome,
            cf.nome,
            d.id,
            d.nome,
            pl.id,
            u.id,
            999                              AS tipo_examen_id,
            CONCAT('TRAB_', ta.ex_trabalhos_id) AS id_componente,
            'Trabajo'                        AS tipo_examen,
            ta.created_at                    AS fecha_evaluacion,
            CAST(ta.nota AS DECIMAL(10,2))   AS puntos_logrados,
            'novo'                           AS sistema
        FROM melhor_trabalho ta
        JOIN alumnos_cde        ac  ON ac.usuarios_id = ta.usuarios_id
        JOIN ucp.usuarios       u   ON u.id  = ta.usuarios_id
        JOIN ucp.oferta_disciplina od ON od.id = ta.oferta_disciplina_id
        JOIN ucp.disciplinas    d   ON d.id  = od.disciplinas_id
        JOIN max_pl_trabalho_mat mpl_mat ON mpl_mat.oferta_disciplina_id = od.id
                                        AND mpl_mat.usuarios_id = u.id
        LEFT JOIN max_pl_trabalho mpl ON mpl.oferta_disciplina_id = od.id
                                     AND mpl.usuarios_id = u.id
        JOIN ucp.periodo_letivo pl  ON pl.id = mpl_mat.periodo_letivo_id
        JOIN ucp.ano            ano ON ano.id = pl.ano_id
        JOIN ucp.periodo_anual  pa  ON pa.id  = pl.periodo_anual_id
        JOIN ucp.semestre       semestre ON semestre.id = pl.semestre_id
        JOIN ucp.config_filial  cf  ON cf.id  = u.config_filial_id
        WHERE mpl.periodo_letivo_id IS NULL
          AND ano.nome = {ano_loop}

        UNION ALL

        -- PARTE 3: COORD_AVALIACAO (sistema antigo)
        SELECT DISTINCT
            c.id, c.status,
            ano.nome,
            pa.descricao,
            semestre.nome,
            cf.nome,
            d.id,
            d.nome,
            pl.id,
            u.id,
            CASE
                WHEN f2.nome LIKE '%Extraordinaria%'                                                     THEN 9
                WHEN (f2.nome LIKE '%Recuperat%' OR f2.nome LIKE '%Regulariza%')
                    AND (f3.nome LIKE '%1%Parcial%' OR f3.nome LIKE '%Pratico%'
                        OR (f3.nome LIKE '%Parcial%' AND f3.nome NOT LIKE '%2%'))                       THEN 3
                WHEN (f2.nome LIKE '%Recuperat%' OR f2.nome LIKE '%Regulariza%')
                    AND f3.nome LIKE '%2%Parcial%'                                                       THEN 6
                WHEN (f2.nome LIKE '%Ordinario%' OR f2.nome LIKE '%Práctica%')
                    AND f3.nome LIKE '%1%Parcial%'                                                       THEN 1
                WHEN (f2.nome LIKE '%Ordinario%' OR f2.nome LIKE '%Práctica%')
                    AND f3.nome LIKE '%Pratico%'                                                         THEN 1
                WHEN (f2.nome LIKE '%Ordinario%' OR f2.nome LIKE '%Práctica%')
                    AND f3.nome LIKE '%2%Parcial%'                                                       THEN 4
                WHEN (f2.nome LIKE '%Ordinario%' OR f2.nome LIKE '%Práctica%')
                    AND (f3.nome LIKE '%Final%' OR f3.nome LIKE '%Examen%' OR f3.nome LIKE '%Exame%')   THEN 8
                WHEN f2.nome LIKE '%Complementar%'                                                        THEN 7
                WHEN f3.nome LIKE '%Trabajo%' OR f3.nome LIKE '%Trabalho%'                               THEN 999
                WHEN f3.nome LIKE '%Extra%'                                                               THEN 15
                ELSE 1000
            END AS tipo_examen_id,
            CONCAT('ANT_', CASE
                WHEN f2.nome LIKE '%Extraordinaria%'                                                     THEN 9
                WHEN (f2.nome LIKE '%Recuperat%' OR f2.nome LIKE '%Regulariza%')
                    AND (f3.nome LIKE '%1%Parcial%' OR f3.nome LIKE '%Pratico%'
                        OR (f3.nome LIKE '%Parcial%' AND f3.nome NOT LIKE '%2%'))                       THEN 3
                WHEN (f2.nome LIKE '%Recuperat%' OR f2.nome LIKE '%Regulariza%')
                    AND f3.nome LIKE '%2%Parcial%'                                                       THEN 6
                WHEN (f2.nome LIKE '%Ordinario%' OR f2.nome LIKE '%Práctica%')
                    AND f3.nome LIKE '%1%Parcial%'                                                       THEN 1
                WHEN (f2.nome LIKE '%Ordinario%' OR f2.nome LIKE '%Práctica%')
                    AND f3.nome LIKE '%Pratico%'                                                         THEN 1
                WHEN (f2.nome LIKE '%Ordinario%' OR f2.nome LIKE '%Práctica%')
                    AND f3.nome LIKE '%2%Parcial%'                                                       THEN 4
                WHEN (f2.nome LIKE '%Ordinario%' OR f2.nome LIKE '%Práctica%')
                    AND (f3.nome LIKE '%Final%' OR f3.nome LIKE '%Examen%' OR f3.nome LIKE '%Exame%')   THEN 8
                WHEN f2.nome LIKE '%Complementar%'                                                        THEN 7
                WHEN f3.nome LIKE '%Trabajo%' OR f3.nome LIKE '%Trabalho%'                               THEN 999
                WHEN f3.nome LIKE '%Extra%'                                                               THEN 15
                ELSE 1000
            END) AS id_componente,
            f3.nome         AS tipo_examen,
            c.data          AS fecha_evaluacion,
            nv.nota_val     AS puntos_logrados,
            'antigo'        AS sistema
        FROM ucp.coord_avaliacao c
        JOIN ucp.finan_oferta       f      ON f.id   = c.finan_oferta_id
        JOIN ucp.finan_centro_custo f2     ON f2.id  = f.finan_centro_custo_id
        JOIN ucp.finan_departamento f3     ON f3.id  = f.finan_departamento_id
        JOIN ucp.oferta_disciplina  od     ON od.id  = c.oferta_disciplina_id
        JOIN ucp.disciplinas        d      ON d.id   = od.disciplinas_id
        CROSS JOIN JSON_TABLE(
            JSON_KEYS(c.notas, '$[0]'),
            '$[*]' COLUMNS (id_aluno VARCHAR(50) PATH '$')
        ) AS aluno
        JOIN LATERAL (
            SELECT CAST(
                NULLIF(TRIM(JSON_UNQUOTE(JSON_EXTRACT(c.notas, CONCAT('$[0]."', aluno.id_aluno, '"')))), '')
            AS DECIMAL(10,2)) AS nota_val
        ) nv ON nv.nota_val IS NOT NULL
        JOIN ucp.usuarios           u      ON u.id   = CAST(aluno.id_aluno AS UNSIGNED)
        JOIN alumnos_cde            ac     ON ac.usuarios_id = u.id
        LEFT JOIN (
            ucp.matricula_disciplina md
            JOIN ucp.periodo_letivo  pl    ON pl.id  = md.periodo_letivo_id
            JOIN ucp.matricula_curso mc    ON mc.id  = pl.matricula_curso_id
        ) ON md.oferta_disciplina_id = od.id AND mc.usuarios_id = u.id
        LEFT JOIN ucp.ano           ano    ON ano.id  = pl.ano_id
        LEFT JOIN ucp.periodo_anual pa     ON pa.id   = pl.periodo_anual_id
        LEFT JOIN ucp.semestre      semestre ON semestre.id = pl.semestre_id
        LEFT JOIN ucp.config_filial cf     ON cf.id  = u.config_filial_id
        WHERE c.status = 1
          AND ano.nome = {ano_loop}
          AND COALESCE(c.descricao, '') NOT IN (
              'CANCELADO','NO','DESCONSIDERAR','PRUEBA SISTEMA VAMOS ELIMINAR',
              'Examen duplicado','DUPLICADO','PRUEBA SISTEMA','teste'
          )
    ),

    -- Deduplicación por componente de evaluación: evita doble suma de parciales o trabajos duplicados
    base_unificada AS (
        SELECT *
        FROM (
            SELECT b.*,
                   ROW_NUMBER() OVER (
                       PARTITION BY id_alumno, id_asignatura, id_periodo_lectivo, id_componente
                       ORDER BY puntos_logrados DESC, fecha_evaluacion DESC, id DESC
                   ) AS rn_comp
            FROM base_unificada_raw b
        ) t
        WHERE rn_comp = 1
    ),

    base_com_maximos AS (
        SELECT
            b.*,
            MAX(CASE
                WHEN (sistema = 'antigo' AND tipo_examen_id = 1)
                  OR (sistema = 'novo'   AND tipo_examen_id = 2)
                THEN puntos_logrados ELSE 0 END)
                OVER(PARTITION BY id_alumno, id_asignatura, id_periodo_lectivo) AS max_p1_ord,
            MAX(CASE
                WHEN (sistema = 'antigo' AND tipo_examen_id = 4)
                  OR (sistema = 'novo'   AND tipo_examen_id = 5)
                THEN puntos_logrados ELSE 0 END)
                OVER(PARTITION BY id_alumno, id_asignatura, id_periodo_lectivo) AS max_p2_ord,
            MAX(CASE WHEN tipo_examen_id = 3  THEN puntos_logrados ELSE 0 END)
                OVER(PARTITION BY id_alumno, id_asignatura, id_periodo_lectivo) AS max_p1_recup,
            MAX(CASE WHEN tipo_examen_id = 6  THEN puntos_logrados ELSE 0 END)
                OVER(PARTITION BY id_alumno, id_asignatura, id_periodo_lectivo) AS max_p2_recup,
            MAX(CASE WHEN tipo_examen_id = 8  THEN puntos_logrados ELSE 0 END)
                OVER(PARTITION BY id_alumno, id_asignatura, id_periodo_lectivo) AS max_final_ord,
            MAX(CASE WHEN tipo_examen_id = 7  THEN puntos_logrados ELSE 0 END)
                OVER(PARTITION BY id_alumno, id_asignatura, id_periodo_lectivo) AS max_complementar,
            MAX(CASE WHEN tipo_examen_id = 9  THEN puntos_logrados ELSE 0 END)
                OVER(PARTITION BY id_alumno, id_asignatura, id_periodo_lectivo) AS nota_extraordinaria
        FROM base_unificada b
    ),

    notas_unificadas AS (
        SELECT
            id_alumno,
            id_periodo_lectivo AS id_periodo_vincular,
            id_asignatura,
            MAX(CASE
                WHEN nota_extraordinaria > 0 THEN nota_extraordinaria
                ELSE nota_acumulada_final
            END) AS calificacion_final
        FROM (
            SELECT
                bm.id_alumno,
                bm.id_asignatura,
                bm.id_periodo_lectivo,
                bm.nota_extraordinaria,
                SUM(CASE
                    WHEN sistema = 'antigo' AND tipo_examen_id = 1 AND max_p1_recup > puntos_logrados  THEN 0
                    WHEN sistema = 'novo'   AND tipo_examen_id = 2 AND max_p1_recup > puntos_logrados  THEN 0
                    WHEN sistema = 'antigo' AND tipo_examen_id = 4 AND max_p2_recup > puntos_logrados  THEN 0
                    WHEN sistema = 'novo'   AND tipo_examen_id = 5 AND max_p2_recup > puntos_logrados  THEN 0
                    WHEN tipo_examen_id = 8 AND max_complementar > puntos_logrados                     THEN 0
                    WHEN tipo_examen_id = 7 AND max_final_ord >= puntos_logrados                       THEN 0
                    WHEN tipo_examen_id = 3 AND max_p1_ord >= puntos_logrados                          THEN 0
                    WHEN tipo_examen_id = 6 AND max_p2_ord >= puntos_logrados                          THEN 0
                    WHEN tipo_examen_id = 9                                                            THEN 0
                    WHEN tipo_examen_id = 15 AND tipo_examen LIKE '%Linea%'                            THEN 0
                    WHEN tipo_examen LIKE '%Proceso Integrado%'
                         AND (
                                (sub_periodo = '1'
                                    AND (fecha_evaluacion < STR_TO_DATE(CONCAT(periodo, '-01-01'), '%Y-%m-%d')
                                         OR fecha_evaluacion >= STR_TO_DATE(CONCAT(periodo, '-07-01'), '%Y-%m-%d')))
                             OR (sub_periodo = '2'
                                    AND (fecha_evaluacion < STR_TO_DATE(CONCAT(periodo, '-07-01'), '%Y-%m-%d')
                                         OR fecha_evaluacion >= STR_TO_DATE(CONCAT(CAST(periodo AS UNSIGNED) + 1, '-01-01'), '%Y-%m-%d')))
                             )                                                                          THEN 0
                    ELSE puntos_logrados
                END) OVER(PARTITION BY id_alumno, id_asignatura, id_periodo_lectivo) AS nota_acumulada_final
            FROM base_com_maximos bm
        ) AS calculo_final
        GROUP BY id_alumno, id_periodo_lectivo, id_asignatura
    )

    SELECT
        m.id AS id_matricula_curso,
        m.created AS created_matricula_curso,
        m.status AS status_matricula_curso,
        m.estrutura_curricular_id,
        e.descricao AS estrutura_curricular,
        u.created AS created_usuario,
        m.usuarios_id,
        u.nome_sobrenome,
        u.ano_id AS id_ano_convocatoria,
        a.nome AS ano_convocatoria,
        u.periodo_anual_id AS id_periodo_convocatoria,
        p2.descricao AS periodo_convocatoria,
        p.id AS id_periodo_letivo,
        p.created AS created_periodo_letivo,
        p.status AS status_periodo_letivo,
        p.ano_id,
        a2.nome AS ano_periodo_letivo,
        p.periodo_anual_id,
        p3.descricao AS periodo_anual_periodo_letivo,
        p.semestre_id AS id_semestre_alumno,
        s.descricao AS semestre_alumno,
        p.config_filial_id AS id_filial_periodo_letivo,
        CASE
            WHEN p.config_filial_id = 1 THEN 'CDE'
            WHEN p.config_filial_id = 2 THEN 'PJC'
            WHEN p.config_filial_id = 3 THEN 'CDE III'
        END AS filial_periodo_letivo,
        md.id AS id_matricula_disciplina,
        o.id AS id_oferta_disciplina,
        o.disciplinas_id,
        d.nome AS disciplina,
        o.turma_id,
        t.nome AS turma,
        o.funcionario_id AS id_docente,
        CONCAT(f.nome, ' ', f.sobrenome) AS docente,
        o.semestre_id AS id_semestre_disciplina,
        s2.descricao AS semestre_disciplina,
        o.tipo_materia_id,
        t2.nome AS tipo_materia,
        o.possui_pratica,
        CASE WHEN o.possui_pratica = 1 THEN 'Teórica/Práctica' ELSE 'Teórica' END AS modalidad_materia,
        n.calificacion_final,
        n_catraca.numero_catraca
    FROM ucp.matricula_curso m
    INNER JOIN alumnos_cde aa ON m.usuarios_id = aa.usuarios_id
    JOIN ucp.periodo_letivo p   ON p.matricula_curso_id = m.id
    LEFT JOIN ucp.matricula_disciplina md ON p.id = md.periodo_letivo_id AND md.status = 1
    LEFT JOIN ucp.oferta_disciplina o ON md.oferta_disciplina_id = o.id AND o.status = 1
    JOIN ucp.usuarios u          ON m.usuarios_id = u.id
    LEFT JOIN ucp.estrutura_curricular e  ON m.estrutura_curricular_id = e.id
    LEFT JOIN ucp.ano a                   ON u.ano_id = a.id
    LEFT JOIN ucp.periodo_anual p2        ON u.periodo_anual_id = p2.id
    LEFT JOIN ucp.ano a2                  ON p.ano_id = a2.id
    LEFT JOIN ucp.periodo_anual p3        ON p.periodo_anual_id = p3.id
    LEFT JOIN ucp.semestre s              ON p.semestre_id = s.id
    LEFT JOIN ucp.disciplinas d           ON o.disciplinas_id = d.id
    LEFT JOIN ucp.turma t                 ON o.turma_id = t.id
    LEFT JOIN ucp.funcionario f           ON o.funcionario_id = f.id
    LEFT JOIN ucp.semestre s2             ON o.semestre_id = s2.id
    LEFT JOIN ucp.tipo_materia t2         ON o.tipo_materia_id = t2.id
    LEFT JOIN notas_unificadas n
           ON n.id_periodo_vincular = p.id
          AND n.id_asignatura       = o.disciplinas_id
          AND n.id_alumno           = m.usuarios_id
    LEFT JOIN (
        SELECT usuarios_id, MAX(numero_catraca) AS numero_catraca
        FROM ucp.numero_catraca
        WHERE usuarios_id IS NOT NULL
        GROUP BY usuarios_id
    ) n_catraca ON n_catraca.usuarios_id = m.usuarios_id
    WHERE m.status != 5
      AND p.status = 1
      AND p.config_filial_id IN (1, 3)
      AND (o.disciplinas_id IS NULL OR o.disciplinas_id != 216)
      AND a2.nome = {ano_loop}
    """


# ─────────────────────────────────────────────
# PROCESSAMENTO ANO A ANO
# ─────────────────────────────────────────────

# Configurações de sessão MySQL para maximizar performance
SESSION_VARS = [
    "SET SESSION sort_buffer_size    = 67108864",   # 64 MB
    "SET SESSION join_buffer_size    = 67108864",   # 64 MB
    "SET SESSION tmp_table_size      = 268435456",  # 256 MB
    "SET SESSION max_heap_table_size = 268435456",  # 256 MB
    "SET SESSION wait_timeout        = 28800",      # 8h
    "SET SESSION interactive_timeout = 28800",      # 8h
    "SET SESSION net_read_timeout    = 3600",       # 1h
    "SET SESSION net_write_timeout   = 3600",       # 1h
]


def procesar_ano(ano, pasta_temp=None):
    """Ejecuta la query de un único año y devuelve el DataFrame (o None si
    falló/no hubo datos). Si se pasa pasta_temp, también deja un CSV parcial
    ahí (útil para debug/auditoría), igual que hacía el script original."""
    log.info("[%s] Conectando...", ano)

    conn = obtener_conexion()
    if not conn:
        log.error("[%s] Falha na conexão, pulando.", ano)
        return None

    try:
        cursor = conn.cursor(dictionary=True)

        # Aplica variáveis de sessão para maximizar memória e evitar timeout
        for var in SESSION_VARS:
            try:
                cursor.execute(var)
            except Error:
                pass  # Servidor pode não permitir alguns parâmetros; segue mesmo assim

        log.info("[%s] Executando query...", ano)
        cursor.execute(get_query(ano))

        # Lê em lotes para não explodir a RAM
        BATCH = 10_000
        rows = []
        while True:
            batch = cursor.fetchmany(BATCH)
            if not batch:
                break
            rows.extend(batch)

        cursor.close()

        if not rows:
            log.warning("[%s] Nenhum dado encontrado.", ano)
            return None

        df = pd.DataFrame(rows)

        # Ordena no pandas — muito mais rápido do que ORDER BY no MySQL
        df = df.sort_values(
            ['ano_periodo_letivo', 'nome_sobrenome', 'disciplina'],
            ascending=[False, True, True]
        ).reset_index(drop=True)

        if pasta_temp:
            os.makedirs(pasta_temp, exist_ok=True)
            caminho = os.path.join(pasta_temp, f"matriculas_notas_{ano}.csv")
            df.to_csv(caminho, index=False, sep=";", encoding="utf-8-sig")

        log.info("[%s] %s registros carregados.", ano, len(df))
        return df

    except Error as e:
        log.error("[%s] Erro MySQL: %s", ano, e)
        return None
    except Exception as e:
        log.error("[%s] Erro: %s", ano, e)
        return None
    finally:
        conn.close()


def procesar_anos(anos, pasta_temp=None, on_progress=None, cancel_check=None):
    """Ejecuta procesar_ano() para cada año en `anos` (lista de enteros,
    configurada por el admin en la pantalla de Configuración ETL) y devuelve
    (df_consolidado, anos_con_error, cancelado).

    df_consolidado es None si ningún año devolvió datos.

    on_progress(indice, total, ano), si se pasa, se llama ANTES de arrancar
    la query de cada año (indice empieza en 1) — así la UI puede mostrar
    "Procesando año X (i/N)...".

    cancel_check(), si se pasa, se consulta antes de arrancar la query de
    cada año: si devuelve True, se corta el loop ahí mismo (cancelado=True)
    sin arrancar el año siguiente. No interrumpe una query ya en curso —
    solo evita empezar la del próximo año."""
    lista_dfs = []
    errores = []
    total = len(anos)
    cancelado = False

    for idx, ano in enumerate(anos, start=1):
        if cancel_check is not None and cancel_check():
            cancelado = True
            break
        if on_progress is not None:
            on_progress(idx, total, ano)

        df = procesar_ano(ano, pasta_temp)
        if df is not None:
            lista_dfs.append(df)
        else:
            errores.append(ano)

    if not lista_dfs:
        return None, errores, cancelado

    df_final = pd.concat(lista_dfs, ignore_index=True)
    return df_final, errores, cancelado


# ─────────────────────────────────────────────
# ETL - TODOS LOS ALUMNOS (alumnos_v1)
# ─────────────────────────────────────────────

# --- DICCIONARIOS DE SOPORTE (Manteniendo todos los grupos originales) ---
MAPEO_GRUPOS = {
    (6, 73, 140): "Anatomía I", (7, 74, 141): "Anatomía II",
    (27, 94, 161): "Anatomía Patológica I", (32, 99, 166): "Anatomía Patológica II",
    (42, 109, 176): "Anestesiología", (10, 77, 144): "Bioestadística",
    (24, 91, 158): "Bioética", (15, 82, 149): "Biofísica",
    (3, 70, 137): "Biología", (14, 81, 148): "Bioquímica I",
    (23, 90, 157): "Bioquímica II", (220, 221, 235): "Bioseguridad",
    (238,): "Cirugía I", (246,): "Cirugía II", (256,): "Cirugía III",
    (53, 120, 187): "Clínica Quirugica I", (57, 124, 191): "Clínica Quirugica II",
    (44, 111, 178): "Dermatología", (5, 72, 139): "Embriología",
    (26, 93, 160): "Epidemiología y Salud Pública", (30, 97, 164): "Farmacología I",
    (33, 100, 167): "Farmacología II", (16, 83, 150): "Fisiología I",
    (21, 88, 155): "Fisiología II", (28, 95, 162): "Fisiopatología I",
    (36, 103, 170): "Fisiopatología II", (18, 85, 152): "Genética Humana",
    (37, 104, 171): "Gestión en Salud", (46, 113, 180): "Gineco–Obstetricia I",
    (54, 121, 188): "Gineco–Obstetricia II", (13, 80, 147): "Guaraní",
    (272, 273): "Guaraní con énfasis a prácticas hospitalarias",
    (50, 117, 184): "Hematología y Hemoterapia", (1, 68, 135): "Histología I",
    (8, 75, 142): "Histología II", (2, 69, 136): "Historia de la Medicina",
    (31, 98, 165): "Imagenología", (243, 244, 245): "Inducción al Preinternado",
    (55, 122, 189): "Infectología", (20, 87, 154): "Inglés Instrumental",
    (17, 84, 151): "Inmunología", (62, 129, 196): "Internado I – Medicina Interna",
    (63, 130, 197): "Internado II – Pediatría", (64, 131, 198): "Internado III – Cirugía",
    (65, 132, 199): "Internado IV – Ginecología", (66, 133, 200): "Internado V – Pasantía",
    (67, 134, 201): "Internado VI – Emergentología", (4, 71, 138): "Lengua Castellana",
    (11, 78, 145): "Medicina Comunitaria", (35, 102, 169): "Medicina de la Familia",
    (45, 112, 179): "Medicina Interna I", (51, 118, 185): "Medicina Interna II",
    (58, 125, 192): "Medicina Interna III", (29, 96, 163): "Medicina Legal",
    (247,): "Medicina Tropical y Enfermedades Infecciosas",
    (9, 76, 143): "Metodología de la Investigación", (19, 86, 153): "Microbiología I",
    (22, 89, 156): "Microbiología II", (49, 116, 183): "Neumología",
    (38, 105, 172): "Neurología", (25, 92, 159): "Nutrición",
    (39, 106, 173): "Oftalmología", (59, 126, 193): "Oncología",
    (225, 231, 252, 258, 260, 266, 262): "Optativa I",
    (228, 232, 253, 268, 269, 270, 263): "Optativa II",
    (240, 254, 264, 267): "Optativa III", (255, 265): "Optativa IV",
    (41, 108, 175): "Ortopedia y Traumatología", (60, 127, 194): "Otorrinolaringología",
    (52, 119, 186): "Pediatría I", (56, 123, 190): "Pediatría II",
    (239, 275): "Primeros Auxilios", (248,): "Principios Básicos de Anestesia en Urgencias Médicas",
    (12, 79, 146): "Psicología en Salud", (48, 115, 182): "Psiquiatría",
    (229,): "Redacción y Discusión de Trabalho Científico", (257,): "Rehabilitación",
    (61, 128, 195): "Salud Pública - Mercosur", (259,): "Seminario Integrador I",
    (34, 101, 168): "Semiología Médica I", (40, 107, 174): "Semiología Médica II",
    (219, 233, 234): "Titulación", (43, 110, 177): "Toxicología", (47, 114, 181): "Urología"
}
MAPA_DISCIPLINAS = {idx: nombre for ids, nombre in MAPEO_GRUPOS.items() for idx in ids}
DICCIONARIO_STATUS = {1: 'Activo', 2: 'Finalizado', 3: 'Trancado', 4: 'Suspenso'}
IDS_EXTRACURRICULARES = [221, 235, 220, 243, 245, 244, 272, 273]

# Correção: 10 alunos com período/semestre incorreto ou ausente em 2026.1.
# Atualiza TODAS as linhas do usuario_id + id_periodo_letivo informado.
# Semestre conforme base_datos_activos (Excel de Sara).
CORRECOES_V2_DEFAULT = [
    # Semestre 11
    {'usuarios_id': 8133,  'id_periodo_letivo': 142561, 'id_semestre_alumno': 11, 'semestre_alumno': 11, 'ano_periodo_letivo': 2026, 'periodo_anual_id': 1, 'periodo_anual_periodo_letivo': 1},  # Tatiana Machado Campelo
    {'usuarios_id': 9204,  'id_periodo_letivo': 141686, 'id_semestre_alumno': 11, 'semestre_alumno': 11, 'ano_periodo_letivo': 2026, 'periodo_anual_id': 1, 'periodo_anual_periodo_letivo': 1},  # Melissa Oliveira Brito
    {'usuarios_id': 10092, 'id_periodo_letivo': 122294, 'id_semestre_alumno': 11, 'semestre_alumno': 11, 'ano_periodo_letivo': 2026, 'periodo_anual_id': 1, 'periodo_anual_periodo_letivo': 1},  # Enola Leandro Silva Mesquita
    {'usuarios_id': 10662, 'id_periodo_letivo': 163683, 'id_semestre_alumno': 11, 'semestre_alumno': 11, 'ano_periodo_letivo': 2026, 'periodo_anual_id': 1, 'periodo_anual_periodo_letivo': 1},  # Najana Cardoso De Araujo
    # Semestre 12
    {'usuarios_id': 7223,  'id_periodo_letivo': 165160, 'id_semestre_alumno': 12, 'semestre_alumno': 12, 'ano_periodo_letivo': 2026, 'periodo_anual_id': 1, 'periodo_anual_periodo_letivo': 1},  # Crislayne De Azevedo Lemos
    {'usuarios_id': 9435,  'id_periodo_letivo': 121346, 'id_semestre_alumno': 12, 'semestre_alumno': 12, 'ano_periodo_letivo': 2026, 'periodo_anual_id': 1, 'periodo_anual_periodo_letivo': 1},  # Edna De Oliveira Lima
    {'usuarios_id': 10077, 'id_periodo_letivo': 161489, 'id_semestre_alumno': 12, 'semestre_alumno': 12, 'ano_periodo_letivo': 2026, 'periodo_anual_id': 1, 'periodo_anual_periodo_letivo': 1},  # Leandro Dos Santos Pereira
    {'usuarios_id': 10756, 'id_periodo_letivo': 160573, 'id_semestre_alumno': 12, 'semestre_alumno': 12, 'ano_periodo_letivo': 2026, 'periodo_anual_id': 1, 'periodo_anual_periodo_letivo': 1},  # Audréia Damiana Silva Antonello Pereira
    {'usuarios_id': 11168, 'id_periodo_letivo': 132540, 'id_semestre_alumno': 12, 'semestre_alumno': 12, 'ano_periodo_letivo': 2026, 'periodo_anual_id': 1, 'periodo_anual_periodo_letivo': 1},  # Camilla Cristiane Azevedo Marinho
    {'usuarios_id': 11449, 'id_periodo_letivo': 161488, 'id_semestre_alumno': 12, 'semestre_alumno': 12, 'ano_periodo_letivo': 2026, 'periodo_anual_id': 1, 'periodo_anual_periodo_letivo': 1},  # Francieli De Mello Hesper
]


# ─────────────────────────────────────────────
# CORRECCIÓN DE PERÍODO PARA CONVALIDADOS (59 alumnos)
# ─────────────────────────────────────────────
#
# Estos 59 alumnos ingresaron a CDE convalidados de otra institución. El
# SysEduca los registró con su periodo_letivo de INICIO en 2020.1 (cuando
# se cargaron sus datos) con semestre >= 7, pero su primer semestre real de
# actividad en CDE es 2020.2 (un periodo después) -- confirmado por
# services/etl/activos_criterios_etl.py, que usa esta misma corrección
# para decidir en qué periodo cuentan como "activos".
#
# La corrección es una CASCADA: cada regla (periodo_origen, semestre,
# periodo_destino) desplaza ÚNICAMENTE las filas de esos usuarios_id que
# están exactamente en esa celda -- el semestre no cambia, solo el
# periodo. Como cada semestre siguiente de un mismo alumno cae en la
# siguiente regla de la cascada, el resultado es que TODA su trayectoria
# (todos los periodos_letivo que tengan) se corre un periodo hacia
# adelante, sin colisionar entre sí.
#
# No modifica la base de datos -- el ajuste ocurre solo en el DataFrame en
# memoria (alumnos_v2), igual que en activos_criterios_etl.py.
IDS_AJUSTE_PERIODO_CONVALIDADOS = {
    942, 9434, 9435, 9541, 9542, 9795, 9796, 9921, 9930, 9931,
    9932, 9933, 9935, 9943, 9946, 9947, 9951, 9952, 9953, 9954,
    9956, 9958, 9965, 10032, 10061, 10063, 10064, 10229, 10235,
    10277, 10321, 10334, 10335, 10385, 10491, 10516, 10583, 10604,
    10688, 10745, 10748, 10769, 10804, 10806, 10826, 10860, 10890,
    10899, 10902, 10915, 10918, 11034, 11068, 11123, 11125, 11126,
    11130, 11179, 11228,
}

CELDAS_AJUSTE_CONVALIDADOS = [
    ("2020.1", 7, "2020.2"),
    ("2020.2", 8, "2021.1"),
    ("2021.1", 9, "2021.2"),
    ("2021.2", 10, "2022.1"),
    ("2022.1", 11, "2022.2"),
    ("2022.2", 12, "2023.1"),
]


def aplicar_correccion_periodo_convalidados(df):
    """Aplica CELDAS_AJUSTE_CONVALIDADOS sobre las columnas
    ano_periodo_letivo/periodo_anual_periodo_letivo de `df` (debe tener
    también usuarios_id y semestre_alumno). Devuelve una copia -- no
    modifica el DataFrame original. Sin esto, alumnos_v2 muestra a estos 59
    alumnos con el periodo "crudo" (sin corregir) de SysEduca, que no
    coincide con el periodo en el que services/etl/activos_criterios_etl.py
    los cuenta como activos."""
    df = df.copy()
    ano_num = pd.to_numeric(df["ano_periodo_letivo"], errors="coerce")
    sem_anual_num = pd.to_numeric(df["periodo_anual_periodo_letivo"], errors="coerce")
    periodo_tmp = ano_num.astype("Int64").astype(str) + "." + sem_anual_num.astype("Int64").astype(str)
    semestre_num = pd.to_numeric(df["semestre_alumno"], errors="coerce")

    n_total = 0
    for p_orig, sem, p_dest in CELDAS_AJUSTE_CONVALIDADOS:
        mask = (
            df["usuarios_id"].isin(IDS_AJUSTE_PERIODO_CONVALIDADOS)
            & (periodo_tmp == p_orig)
            & (semestre_num == sem)
        )
        n = int(mask.sum())
        if n:
            ano_dest, sem_anual_dest = p_dest.split(".")
            df.loc[mask, "ano_periodo_letivo"] = int(ano_dest)
            df.loc[mask, "periodo_anual_periodo_letivo"] = int(sem_anual_dest)
            n_total += n
    if n_total:
        log.info("Corrección de período (convalidados) aplicada a %s fila(s) de alumnos_v2.", n_total)
    return df



# Traslados sobre los periodos de Alumnos V2, después del corte de población.
CELDAS_TRASLADO_ALUMNOS_V2 = [
    ("2020.2", 7, "2021.1"),
    ("2021.1", 8, "2021.2"),
    ("2021.2", 9, "2022.1"),
    ("2022.1", 10, "2022.2"),
    ("2022.2", 11, "2023.1"),
    ("2023.1", 12, "2023.2"),
]


def aplicar_traslados_periodo_v2(df):
    """Traslada las filas de los convalidados y unifica su semestre en el periodo de destino."""
    df = df.copy()
    if df.empty:
        return df

    usuarios = pd.to_numeric(df["usuarios_id"], errors="coerce")
    periodos_origen = (
        pd.to_numeric(df["ano_periodo_letivo"], errors="coerce").astype("Int64").astype(str)
        + "."
        + pd.to_numeric(df["periodo_anual_periodo_letivo"], errors="coerce").astype("Int64").astype(str)
    )
    semestres_origen = pd.to_numeric(df["semestre_alumno"], errors="coerce")
    convalidados = usuarios.isin(IDS_AJUSTE_PERIODO_CONVALIDADOS)
    trasladados = []

    # Las máscaras usan el estado de entrada para ejecutar los seis traslados simultáneamente.
    for origen, semestre, destino in CELDAS_TRASLADO_ALUMNOS_V2:
        mascara = convalidados & periodos_origen.eq(origen) & semestres_origen.eq(semestre)
        if not mascara.any():
            continue

        alumnos = usuarios.loc[mascara].unique()
        ano_destino, subperiodo_destino = destino.split(".")
        df.loc[mascara, "ano_periodo_letivo"] = int(ano_destino)
        df.loc[mascara, "periodo_anual_periodo_letivo"] = int(subperiodo_destino)
        trasladados.append((alumnos, semestre, destino))
        log.info(
            "Alumnos V2: %s -> %s, semestre %s, %s alumnos y %s filas trasladadas.",
            origen, destino, semestre, len(alumnos), int(mascara.sum()),
        )

    periodos_destino = (
        pd.to_numeric(df["ano_periodo_letivo"], errors="coerce").astype("Int64").astype(str)
        + "."
        + pd.to_numeric(df["periodo_anual_periodo_letivo"], errors="coerce").astype("Int64").astype(str)
    )
    for alumnos, semestre, destino in trasladados:
        # Un alumno que ya estaba en destino queda asignado una sola vez al semestre solicitado.
        mascara = usuarios.isin(alumnos) & periodos_destino.eq(destino)
        df.loc[mascara, "semestre_alumno"] = semestre

    return df


def calcular_ciclo_academico(row):
    """Calcula la cohorte inicial y final basada en el ingreso."""
    try:
        ano = int(row['ano_periodo_letivo'])
        sem_anual = int(row['periodo_anual_periodo_letivo'])
        sem_carreira = int(row['semestre_alumno'])

        # Retroceder linealmente hasta el semestre 1
        contagem_inicial = ((ano * 2) + (sem_anual - 1)) - (sem_carreira - 1)

        # Formatear Cohorte Inicial
        ano_ini = contagem_inicial // 2
        sem_ini = (contagem_inicial % 2) + 1
        c_inicial = f"{ano_ini}.{sem_ini}"

        # Calcular Cohorte Final (Suma de 11 periodos adicionales para completar 6 años)
        contagem_final = contagem_inicial + 11
        ano_fim = contagem_final // 2
        sem_fim = (contagem_final % 2) + 1
        c_final = f"{ano_fim}.{sem_fim}"

        return pd.Series([c_inicial, c_final])
    except Exception:
        return pd.Series([None, None])


def verificar_trayectoria_blindada(group):
    """Verifica si el alumno es Regular o Irregular basado en saltos de tiempo o semestre."""
    group['ano_periodo_letivo'] = pd.to_numeric(group['ano_periodo_letivo'], errors='coerce')
    group['periodo_anual_periodo_letivo'] = pd.to_numeric(group['periodo_anual_periodo_letivo'], errors='coerce')
    group['semestre_alumno'] = pd.to_numeric(group['semestre_alumno'], errors='coerce')

    # dropna antes de deduplicar: con el LEFT JOIN de matricula_disciplina/
    # oferta_disciplina (ver get_query), ahora pueden entrar alumnos cuyo
    # periodo_letivo tiene un periodo_anual_id/ano_id huérfano (sin match en
    # ucp.periodo_anual/ucp.ano) -- antes esos alumnos ni siquiera llegaban
    # acá porque el INNER JOIN los excluía por falta de disciplina. Sin este
    # dropna, ano/periodo_anual/semestre en NaN rompía los int() de abajo.
    historico_unico = (
        group.dropna(subset=['ano_periodo_letivo', 'periodo_anual_periodo_letivo', 'semestre_alumno'])
        .drop_duplicates(subset=['ano_periodo_letivo', 'periodo_anual_periodo_letivo'])
        .sort_values(by=['ano_periodo_letivo', 'periodo_anual_periodo_letivo'])
    )

    if historico_unico.empty:
        return 'Irregular'

    semestres_aluno = historico_unico['semestre_alumno'].tolist()
    anos = historico_unico['ano_periodo_letivo'].tolist()
    periodos_anuais = historico_unico['periodo_anual_periodo_letivo'].tolist()

    # --- REGLA 1: Sequencia de Semestre ---
    primeiro_semestre = semestres_aluno[0]
    sequencia_esperada = list(range(int(primeiro_semestre), int(primeiro_semestre) + len(semestres_aluno)))
    if [int(s) for s in semestres_aluno] != sequencia_esperada:
        return 'Irregular'

    # --- REGLA 2: Sequencia de Calendário (Lineal) ---
    contagem_linear = [(int(a) * 2) + (int(p) - 1) for a, p in zip(anos, periodos_anuais)]
    for i in range(len(contagem_linear) - 1):
        if contagem_linear[i + 1] - contagem_linear[i] != 1:
            return 'Irregular'

    return 'Regular'


# Columnas "canónicas" que el admin panel (modules/alumnos_config_etl.py)
# exige antes de aceptar un egressados.xlsx nuevo — deben existir con este
# nombre exacto DESPUÉS de normalizar_egresados_columnas() (ver abajo), para
# que el cruce con egresados no falle silenciosamente.
EGRESADOS_COLUMNAS_REQUERIDAS = [
    "usuarios_id", "Año de Egreso", "Periodo de Egreso", "Titulado",
    "Fecha de titulación", "detalle",
]

# Alias conocidos: Secretaría fue cambiando el nombre de estas dos columnas
# entre versiones de la planilla ("usuarios_id"/"detalle" en el formato
# viejo, "IDs_Solo"/"Resultado_BD" en el formato con internado/titulados
# que empezaron a mandar). Se acepta cualquiera de los dos nombres.
_EGRESADOS_ALIAS_COLUMNAS = {
    "usuarios_id": ["IDs_Solo"],
    "detalle": ["Resultado_BD", "DETALLE"],
}


def normalizar_egresados_columnas(df_egr):
    """Renombra las columnas alias conocidas (ver _EGRESADOS_ALIAS_COLUMNAS)
    a su nombre canónico, sin tocar el resto de columnas. Devuelve una copia
    -- no modifica el DataFrame original. Debe llamarse ANTES de
    validar_egresados_columnas()/EGRESADOS_COLUMNAS_REQUERIDAS."""
    df_egr = df_egr.copy()
    renombres = {}
    for canonico, alias in _EGRESADOS_ALIAS_COLUMNAS.items():
        if canonico in df_egr.columns:
            continue
        for nombre_alias in alias:
            if nombre_alias in df_egr.columns:
                renombres[nombre_alias] = canonico
                break
    if renombres:
        df_egr = df_egr.rename(columns=renombres)
    return df_egr


def validar_egresados_columnas(df_egr):
    """Devuelve la lista de columnas requeridas que faltan en df_egr (vacía
    si está todo OK). No modifica df_egr. Se espera que df_egr ya haya
    pasado por normalizar_egresados_columnas()."""
    return [col for col in EGRESADOS_COLUMNAS_REQUERIDAS if col not in df_egr.columns]


def generar_alumnos_v1(df_consolidado, egresados_xlsx_path=None, fecha_envio_egresados=None):
    """A partir del DataFrame consolidado (matrículas + notas, todos los años
    procesados por procesar_anos), aplica mapeos de disciplina, cálculo de
    aprobación/escala, cohortes, trayectoria académica y cruce con egresados.
    Devuelve el DataFrame `alumnos_v1` (todos los alumnos, sin filtrar por
    activos — eso lo hace generar_alumnos_v2)."""
    df = df_consolidado.copy()

    # 1. Tratamiento inicial de tipos y nulos
    cols_numericas = ['usuarios_id', 'id_periodo_letivo', 'semestre_alumno',
                       'ano_periodo_letivo', 'periodo_anual_periodo_letivo', 'status_matricula_curso']
    for col in cols_numericas:
        df[col] = pd.to_numeric(df[col], errors='coerce')

    df['calificacion_final'] = pd.to_numeric(df['calificacion_final'], errors='coerce').fillna(0)

    # Limpieza de nombres
    for col in ['nome_sobrenome', 'docente']:
        df[col] = df[col].str.strip().str.replace(r'\s+', ' ', regex=True).str.title()

    # 2. Mapeos de Disciplinas y Tipo
    df['disciplina'] = df['disciplinas_id'].map(MAPA_DISCIPLINAS)
    # 'Sin Disciplina': alumno con matricula/periodo_letivo válido pero SIN
    # ninguna disciplina matriculada ese periodo (ver LEFT JOIN en
    # get_query) -- no es lo mismo que reprobar una materia, así que se
    # distingue de 'Regular'/'Extracurricular' para no ensuciar las tasas
    # de aprobación con filas que no representan una materia cursada.
    df['tipo_disciplina'] = np.select(
        [df['disciplinas_id'].isna(), df['disciplinas_id'].isin(IDS_EXTRACURRICULARES)],
        ['Sin Disciplina', 'Extracurricular'],
        default='Regular',
    )

    # Limitar la calificación de disciplinas regulares al rango válido institucional (0 a 100)
    df.loc[df['tipo_disciplina'] == 'Regular', 'calificacion_final'] = (
        df.loc[df['tipo_disciplina'] == 'Regular', 'calificacion_final'].clip(lower=0, upper=100)
    )

    # 3. Lógica de Aprobación y Escala 1-5
    cond_aprob = [
        (df['tipo_disciplina'] == 'Sin Disciplina'),
        (df['tipo_disciplina'] == 'Regular') & (df['calificacion_final'] >= 60),
        (df['tipo_disciplina'] == 'Extracurricular') & (df['calificacion_final'] >= 20),
    ]
    df['resultado_final'] = np.select(cond_aprob, ['N/A', 'APROBADO', 'APROBADO'], default='REPROBADO')

    cond_escala = [
        (df['tipo_disciplina'] == 'Regular') & (df['calificacion_final'] <= 59),
        (df['tipo_disciplina'] == 'Regular') & (df['calificacion_final'] <= 69),
        (df['tipo_disciplina'] == 'Regular') & (df['calificacion_final'] <= 80),
        (df['tipo_disciplina'] == 'Regular') & (df['calificacion_final'] <= 90),
        (df['tipo_disciplina'] == 'Regular') & (df['calificacion_final'] > 90)
    ]
    df['calificacion_final_1a5'] = np.select(cond_escala, [1, 2, 3, 4, 5], default=0)

    # 4. Análisis de Trayectoria y Status de Alumno
    df = df.sort_values(by=['usuarios_id', 'id_periodo_letivo'])

    # Determinar primer periodo y status (Nuevo/Antiguo)
    menor_periodo = df.groupby('usuarios_id')['id_periodo_letivo'].transform('min')
    df['status_aluno'] = np.where(df['id_periodo_letivo'] == menor_periodo, 'N', 'A')

    # Tipo de Ingreso (basado en el registro 'N')
    df_n = df[df['status_aluno'] == 'N'].copy()
    df_n['tipo_ingresso'] = np.where(df_n['semestre_alumno'] == 1, 'Normal', 'Convalidado')

    # 5. Cálculo de Cohortes
    df_n[['ano_inicial_coorte', 'ano_final_coorte']] = df_n.apply(calcular_ciclo_academico, axis=1)

    # Mapear de vuelta al DF principal
    mapas = df_n.set_index('usuarios_id')[['tipo_ingresso', 'ano_inicial_coorte', 'ano_final_coorte']].to_dict()
    df['tipo_ingresso'] = df['usuarios_id'].map(mapas['tipo_ingresso'])
    df['ano_inicial_coorte'] = df['usuarios_id'].map(mapas['ano_inicial_coorte'])
    df['ano_final_coorte'] = df['usuarios_id'].map(mapas['ano_final_coorte'])
    df['cohorte'] = df['ano_inicial_coorte'].astype(str) + " - " + df['ano_final_coorte'].astype(str)

    # 6. Trayectoria Académica y Status Actual
    trayectorias = df.groupby('usuarios_id').apply(verificar_trayectoria_blindada).to_dict()
    df['trayectoria_academica'] = df['usuarios_id'].map(trayectorias)

    df['status_curso_actual'] = df.groupby('usuarios_id')['status_matricula_curso'].transform('last')
    df['nombre_status_actual'] = df['status_curso_actual'].map(DICCIONARIO_STATUS).fillna('No informado')

    # 7. Cruce con Egresados
    if egresados_xlsx_path and os.path.exists(egresados_xlsx_path):
        try:
            df_egr = pd.read_excel(egresados_xlsx_path)
            df_egr = normalizar_egresados_columnas(df_egr)
            faltantes = validar_egresados_columnas(df_egr)
            if faltantes:
                raise ValueError(f"Faltan columnas en egressados.xlsx: {faltantes}")

            df_egr['periodo_egresso_format'] = (
                df_egr['Año de Egreso'].astype(str) + '.' + df_egr['Periodo de Egreso'].astype(str)
            )

            df_egr = df_egr.rename(columns={
                'Año de Egreso': 'ano_egresso', 'Periodo de Egreso': 'periodo_egresso', 'Titulado': 'estado_titulacion',
                'Fecha de titulación': 'fecha_titulacion', 'DETALLE': 'detalle'
            })

            # Deduplicar egresados por usuarios_id en memoria (sin alterar el Excel fuente)
            # Prioridad: match exacto (sin 'Match probable') -> Titulado SI -> egreso más reciente
            df_egr['usuarios_id'] = pd.to_numeric(df_egr['usuarios_id'], errors='coerce')
            df_egr_valido = df_egr.dropna(subset=['usuarios_id']).copy()
            duplicados_egr = df_egr_valido[df_egr_valido.duplicated(subset=['usuarios_id'], keep=False)]
            if not duplicados_egr.empty:
                ids_dup_egr = sorted(duplicados_egr['usuarios_id'].astype(int).unique().tolist())
                log.warning(
                    "Egresados con usuarios_id duplicado (%d IDs): %s. "
                    "Se conserva el registro más reciente (priorizando match exacto y titulado).",
                    len(ids_dup_egr),
                    ids_dup_egr,
                )

            df_egr_valido['_es_match_probable'] = (
                df_egr_valido['detalle'].fillna('').astype(str).str.contains('Match probable', case=False, na=False)
            )
            df_egr_valido['_es_titulado'] = (
                df_egr_valido['estado_titulacion'].fillna('').astype(str).str.strip().str.upper().eq('SI')
            )
            df_egr_valido['_ano_eg_num'] = pd.to_numeric(df_egr_valido['ano_egresso'], errors='coerce').fillna(-1)
            df_egr_valido['_per_eg_num'] = pd.to_numeric(df_egr_valido['periodo_egresso'], errors='coerce').fillna(-1)
            df_egr_valido['_fecha_tit_dt'] = pd.to_datetime(
                df_egr_valido['fecha_titulacion'], dayfirst=True, errors='coerce'
            )

            df_egr_unico = (
                df_egr_valido.sort_values(
                    by=['_es_match_probable', '_es_titulado', '_ano_eg_num', '_per_eg_num', '_fecha_tit_dt'],
                    ascending=[True, False, False, False, False],
                    na_position='last',
                )
                .drop_duplicates(subset=['usuarios_id'], keep='first')
            )

            df = pd.merge(
                df,
                df_egr_unico[['usuarios_id', 'ano_egresso', 'periodo_egresso', 'periodo_egresso_format', 'estado_titulacion', 'fecha_titulacion', 'detalle']],
                on='usuarios_id', how='left', validate='many_to_one',
            )

            df['fecha_titulacion'] = pd.to_datetime(df['fecha_titulacion'], dayfirst=True, errors='coerce')
            df['periodo_egresso_format'] = df['periodo_egresso_format'].astype(str)
            df['estado_titulacion'] = df['estado_titulacion'].astype(str)
        except Exception as exc:
            log.warning("No se pudo cruzar con egresados (%s): %s", egresados_xlsx_path, exc)
    else:
        log.warning("No se encontró el archivo de egresados (%s): se omite el cruce.", egresados_xlsx_path)

    # Fecha en que el área de origen envió/actualizó egressados.xlsx (no
    # "cuándo se subió al sistema"), configurada en la pantalla de admin
    # (pia_egresados_meta). Se estampa en TODAS las filas -- no solo en las
    # que matchearon con egresados -- para que cualquier consumidor del
    # dashboard sepa cuán vieja es la info de egreso/titulación disponible.
    if fecha_envio_egresados is not None:
        df['egresados_fecha_envio'] = fecha_envio_egresados

    return df


# ─────────────────────────────────────────────
# ETL - ALUMNOS CON CORTE (alumnos_v2)
# ─────────────────────────────────────────────

from services.etl.ajustes_v2_fijos import (
    IDS_BAJAS_DEFINITIVAS_V2,
    aplicar_ajustes_direccion_v2,
)


def generar_alumnos_v2(df_v1, ids_activos, pares_activos=None, correcciones=None):
    """A partir de alumnos_v1, restringe a los alumnos cuyo usuarios_id está
    en ids_activos (ver services/etl/activos_ids.cargar_ids_activos) y
    aplica las correcciones puntuales conocidas (CORRECOES_V2_DEFAULT si no
    se pasa otra lista).

    Si se pasa `pares_activos` (dict {(usuarios_id, periodo): semestre}, ver
    services/etl/activos_ids.cargar_pares_activos -- lo escribe el cálculo
    automático por criterios, no el upload manual de ids), el filtro se
    vuelve más estricto: además de que el usuarios_id esté en ids_activos,
    exige que la fila sea de un periodo en el que ESE alumno específicamente
    calificó como activo. Sin esto, alumnos_v2 trae TODO el historial de
    cualquier alumno activo en algún periodo (comportamiento anterior,
    todavía usado si pares_activos es None -- ej. tras un upload manual de
    ids, que no tiene información de periodo).

    Cuando se pasa `pares_activos` también se aplica
    aplicar_correccion_periodo_convalidados ANTES de comparar contra
    pares_activos -- los pares fueron calculados con el periodo YA
    corregido (ver services/etl/activos_criterios_etl.py), así que hace
    falta corregir alumnos_v2 de la misma forma para que la comparación
    (usuarios_id, periodo) sea consistente en ambos lados. Además,
    `semestre_alumno` se SOBRESCRIBE con el valor de pares_activos para las
    filas que matchean -- el cálculo por criterios puede resolver el
    semestre de forma distinta a la extracción de alumnos_v1 (ej. por la
    deduplicación CDE III→CDE, que solo se aplica en
    services/etl/activos_criterios_etl.py), y necesitamos que el periodo x
    semestre de alumnos_v2 sea consistente con lo que se usó para calcular
    "activo" (y, para 2018.2-2020.2, con la tabla de referencia).

    Con `pares_activos` (población oficial cerrada fuera del portal, ver
    services/etl/activos_criterios_runner.py) NO se aplica
    CORRECOES_V2_DEFAULT por defecto: la población ya define el periodo y el
    semestre de cada alumno, y esas correcciones (del cálculo anterior por
    criterios) movían alumnos a 2026.1 sem. 11/12, sacándolos del periodo en
    que la población los cuenta. Siguen aplicándose sin pares_activos (upload
    manual de ids) o si se pasan `correcciones` explícitamente."""
    if correcciones is None:
        correcciones = [] if pares_activos else CORRECOES_V2_DEFAULT

    df_v2 = df_v1[df_v1['usuarios_id'].isin(ids_activos)].copy()

    if pares_activos:
        df_v2 = aplicar_correccion_periodo_convalidados(df_v2)
        periodo_tmp = (
            pd.to_numeric(df_v2['ano_periodo_letivo'], errors='coerce').astype('Int64').astype(str)
            + '.' + pd.to_numeric(df_v2['periodo_anual_periodo_letivo'], errors='coerce').astype('Int64').astype(str)
        )
        claves = list(zip(df_v2['usuarios_id'], periodo_tmp))
        pertenece = [clave in pares_activos for clave in claves]
        df_v2 = df_v2[pertenece].copy()
        claves_incluidas = [c for c, p in zip(claves, pertenece) if p]
        df_v2['semestre_alumno'] = [pares_activos[clave] for clave in claves_incluidas]

    for correcao in correcciones:
        id_alumno = correcao['usuarios_id']
        id_periodo = correcao['id_periodo_letivo']

        mask = (df_v2['usuarios_id'] == id_alumno) & (df_v2['id_periodo_letivo'] == id_periodo)
        if mask.sum() == 0:
            log.warning("ID %s / periodo %s não encontrado no df_v2, pulando correção.", id_alumno, id_periodo)
            continue

        campos = {k: v for k, v in correcao.items() if k not in ('usuarios_id', 'id_periodo_letivo')}
        for campo, valor in campos.items():
            if campo in df_v2.columns:
                df_v2.loc[mask, campo] = valor

    df_v2 = aplicar_ajustes_direccion_v2(df_v2)
    df_v2 = aplicar_traslados_periodo_v2(df_v2)

    return df_v2
