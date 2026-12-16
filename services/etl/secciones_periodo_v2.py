# -*- coding: utf-8 -*-
"""
Catálogo Estático de Secciones Oficiales de Periodo Lectivo para V2 (2018/2 a 2026/1)
=====================================================================================
Complemento de services/etl/ajustes_v2_fijos.py:
  1. SECCIONES_SIN_MATERIAS_V2: completa la sección (turma y seccion_periodo) únicamente
     en alumnos con 0 materias asignadas (turma nula en BD), eliminando los SIN SECCIÓN
     sin tocar ninguna nota, materia, oferta ni docente.
  2. SECCIONES_PERIODO_OFICIALES_V2: fija la columna administrativa seccion_periodo
     en alumnos recursantes, multi-sección o reasignados para que el conteo por
     (Semestre, Sección) cierre exactamente con las tablas oficiales validadas,
     preservando intacta la turma real de cada materia cursada.
  3. REGLAS_SECCION_PERIODO_V2 y RENOMBRAMIENTOS_SECCION_ASISTENCIAS_V2: unificaciones
     y renombramientos de secciones oficiales de periodo y su espejo en asistencias V2.
  4. SEMESTRES_OFICIALES_V2: corrección de 9 casos históricos puntuales de semestre.
"""

# ─────────────────────────────────────────────────────────────────────────────
# 1. ALUMNOS SIN MATERIAS INSCRIPTAS (282 REGISTROS)
# Clave: (ano_periodo_letivo, periodo_anual_periodo_letivo, usuarios_id) -> seccion_oficial
# Comentario: # Nombre del Alumno | Sem X | Sección: Sin Sección -> seccion_oficial
# ─────────────────────────────────────────────────────────────────────────────
SECCIONES_SIN_MATERIAS_V2 = {
    (2019, 1, 6): 'A',  # Fabricio Aramoni | Sem 1 | Sección: Sin Sección -> A
    (2019, 1, 259): 'A',  # Helia Cicera Barnabe Da Silva Lira | Sem 3 | Sección: Sin Sección -> A
    (2019, 1, 260): 'A',  # Fabricio Soares Da Silva Lessa | Sem 1 | Sección: Sin Sección -> A
    (2019, 1, 281): 'B',  # Patricia Aramoni | Sem 2 | Sección: Sin Sección -> B
    (2019, 1, 327): 'A',  # Idaise Gomes Ideltrudes De Oliveira | Sem 2 | Sección: Sin Sección -> A
    (2019, 1, 365): 'B',  # Carlos Eduardo Pacheco Ferreira De Souza Bitencourt | Sem 1 | Sección: Sin Sección -> B
    (2019, 1, 571): 'B',  # Amanda Diba | Sem 1 | Sección: Sin Sección -> B
    (2019, 1, 580): 'C',  # Tania Alves Pereira | Sem 3 | Sección: Sin Sección -> C
    (2019, 1, 583): 'C',  # Reginaldo Antunes Reis Filho | Sem 2 | Sección: Sin Sección -> C
    (2019, 1, 609): 'C',  # Alexssandra Guimaraes Gomes | Sem 1 | Sección: Sin Sección -> C
    (2019, 1, 611): 'B',  # Deusilene Maria Lima Ferreira | Sem 2 | Sección: Sin Sección -> B
    (2019, 1, 645): 'B',  # Viviane De Vila Alves Assuncao | Sem 3 | Sección: Sin Sección -> B
    (2019, 1, 673): 'C',  # Andre Luiz Santos | Sem 2 | Sección: Sin Sección -> C
    (2019, 1, 674): 'C',  # Lucas Moreira Andrade | Sem 3 | Sección: Sin Sección -> C
    (2019, 1, 4131): 'A',  # Mayanna Albuquerque De Carvalho | Sem 1 | Sección: Sin Sección -> A
    (2019, 1, 4164): 'B',  # Diego Ualace Feitoza Barros | Sem 2 | Sección: Sin Sección -> B
    (2019, 1, 4655): 'A',  # Ana Laura Giacomozzi Velho | Sem 1 | Sección: Sin Sección -> A
    (2019, 1, 5439): 'A',  # Rodrigo Pena Modesto | Sem 2 | Sección: Sin Sección -> A
    (2019, 1, 5829): 'B',  # Lucas Gabriel Abreu Viana | Sem 3 | Sección: Sin Sección -> B
    (2019, 1, 6002): 'C',  # Carla Ferreira Dos Santos | Sem 2 | Sección: Sin Sección -> C
    (2019, 1, 6196): 'B',  # Jessica D Nelsom Ramos Da Silva | Sem 1 | Sección: Sin Sección -> B
    (2019, 1, 6565): 'B',  # Hemilly Rodrigues Araujo Marques De Alencar | Sem 3 | Sección: Sin Sección -> B
    (2019, 1, 6733): 'B',  # Manoel Marcel Pimentel Barbosa | Sem 1 | Sección: Sin Sección -> B
    (2019, 1, 6867): 'C',  # Rodrigo Suel Sousa Araujo | Sem 2 | Sección: Sin Sección -> C
    (2019, 1, 6909): 'C',  # Amanda Caroline Barbosa Rocha | Sem 1 | Sección: Sin Sección -> C
    (2019, 1, 7777): 'C',  # Vinicius Castro Frazao | Sem 2 | Sección: Sin Sección -> C
    (2019, 1, 9835): 'E',  # Rafael Dornelas E Souza | Sem 1 | Sección: Sin Sección -> E
    (2019, 2, 49): 'A',  # Helrijesus Alves Lima | Sem 4 | Sección: Sin Sección -> A
    (2019, 2, 69): 'A',  # Luigi Bettio | Sem 4 | Sección: Sin Sección -> A
    (2019, 2, 101): 'A',  # Paulo Henrique Britto Ebeling | Sem 4 | Sección: Sin Sección -> A
    (2019, 2, 343): 'A',  # Erika Vasconcelos De Albuquerque Nogueira | Sem 3 | Sección: Sin Sección -> A
    (2019, 2, 402): 'C',  # Aldenise Milena Cunha Leao | Sem 4 | Sección: Sin Sección -> C
    (2019, 2, 498): 'B',  # Willians Tormes De Oliveira | Sem 2 | Sección: Sin Sección -> B
    (2019, 2, 546): 'A',  # Athos Alencar De Menezes Brito | Sem 4 | Sección: Sin Sección -> A
    (2019, 2, 713): 'A',  # Egidia Fabiana Rodrigues Queiroz | Sem 2 | Sección: Sin Sección -> A
    (2019, 2, 751): 'A',  # Priscila De Souza Dorassi | Sem 4 | Sección: Sin Sección -> A
    (2019, 2, 752): 'A',  # Dhaniely Mendes Martins | Sem 2 | Sección: Sin Sección -> A
    (2019, 2, 4142): 'A',  # Carlos Nata Chiodelli | Sem 2 | Sección: Sin Sección -> A
    (2019, 2, 4151): 'A',  # Wendersson Araujo Bezerra Barros | Sem 2 | Sección: Sin Sección -> A
    (2019, 2, 4157): 'C',  # Dayanna Carvalho Fonseca | Sem 3 | Sección: Sin Sección -> C
    (2019, 2, 4163): 'B',  # Morgana Da Silva Dantas | Sem 4 | Sección: Sin Sección -> B
    (2019, 2, 4447): 'C',  # Beatriz Santos Oliveira | Sem 2 | Sección: Sin Sección -> C
    (2019, 2, 4556): 'C',  # Daniela Pereira Do Nascimento Miranda | Sem 2 | Sección: Sin Sección -> C
    (2019, 2, 4698): 'ALUMNO PJC',  # Ronaldo Reny Da Silva | Sem 3 | Sección: Sin Sección -> ALUMNO PJC
    (2019, 2, 5388): 'A',  # Amanda De Araujo Batista | Sem 2 | Sección: Sin Sección -> A
    (2019, 2, 5718): 'F',  # Mario Renno Rocha Ferro | Sem 2 | Sección: Sin Sección -> F
    (2019, 2, 5831): 'F',  # Modesto Martins Teodoro | Sem 2 | Sección: Sin Sección -> F
    (2019, 2, 5928): 'A',  # Isabelly Guerhardt Tortola | Sem 2 | Sección: Sin Sección -> A
    (2019, 2, 6076): 'D',  # Marcos Antonio Nogaroto | Sem 2 | Sección: Sin Sección -> D
    (2019, 2, 6221): 'A',  # Rayane De Oliveira Klein Tavares | Sem 3 | Sección: Sin Sección -> A
    (2019, 2, 6335): 'A',  # Joao Batista Vieira | Sem 3 | Sección: Sin Sección -> A
    (2019, 2, 6612): 'B',  # Aline Isis De Oliveira | Sem 3 | Sección: Sin Sección -> B
    (2019, 2, 6653): 'D',  # Maria Luiza Alves Malaquias | Sem 2 | Sección: Sin Sección -> D
    (2019, 2, 6686): 'A',  # Luciano Brito Da Silva | Sem 3 | Sección: Sin Sección -> A
    (2019, 2, 6736): 'F',  # Antonio Dos Santos Baptista | Sem 1 | Sección: Sin Sección -> F
    (2019, 2, 7034): 'A',  # Jorge Luiz Pitanga Junior | Sem 1 | Sección: Sin Sección -> A
    (2019, 2, 7065): 'A',  # Joao Paulo Baitz | Sem 1 | Sección: Sin Sección -> A
    (2019, 2, 7082): 'A',  # Ana Carolina Costa Guimaraes | Sem 4 | Sección: Sin Sección -> A
    (2019, 2, 7508): 'I',  # Talisson Rai Leitao De Figueredo | Sem 1 | Sección: Sin Sección -> I
    (2019, 2, 7765): 'G',  # Renata Martins De Brito | Sem 1 | Sección: Sin Sección -> G
    (2019, 2, 10387): 'I',  # Cleber De Sousa Lucio | Sem 1 | Sección: Sin Sección -> I
    (2020, 1, 93): 'B',  # Julio Cesar Dos Santos Melo | Sem 5 | Sección: Sin Sección -> B
    (2020, 1, 94): 'B',  # Lindsey Rolsant Rolim Melo | Sem 5 | Sección: Sin Sección -> B
    (2020, 1, 164): 'A',  # Heloise Mariane Cunha Caye | Sem 5 | Sección: Sin Sección -> A
    (2020, 1, 187): 'A',  # Severino Rodrigues De Brito | Sem 5 | Sección: Sin Sección -> A
    (2020, 1, 452): 'C',  # Natalia Chaves E Silva Viana | Sem 4 | Sección: Sin Sección -> C
    (2020, 1, 454): 'C',  # Jose Antonio Viana Neto | Sem 4 | Sección: Sin Sección -> C
    (2020, 1, 534): 'D',  # Aline Suelen Miura | Sem 5 | Sección: Sin Sección -> D
    (2020, 1, 589): 'D',  # Henrique Guilherme Cruvinel | Sem 5 | Sección: Sin Sección -> D
    (2020, 1, 601): 'B',  # Daniele Thaisa De Azevedo Ferreira | Sem 5 | Sección: Sin Sección -> B
    (2020, 1, 729): 'A',  # Samuel Montenegro Goncalves Barcia | Sem 3 | Sección: Sin Sección -> A
    (2020, 1, 730): 'A',  # Talitha Melo Rolim Rego | Sem 3 | Sección: Sin Sección -> A
    (2020, 1, 3469): 'G',  # Emanuely De Lima | Sem 3 | Sección: Sin Sección -> G
    (2020, 1, 4130): 'A',  # Izabele De Cassia Ribeiro Santos | Sem 3 | Sección: Sin Sección -> A
    (2020, 1, 4389): 'D',  # Michel Alves Pereira Da Silva | Sem 3 | Sección: Sin Sección -> D
    (2020, 1, 4613): 'E',  # Matheus Elias Alves Dos Reis | Sem 3 | Sección: Sin Sección -> E
    (2020, 1, 5282): 'B',  # Francisco Lucas De Paula Eduardo | Sem 3 | Sección: Sin Sección -> B
    (2020, 1, 5417): 'B',  # Joao Paulo Ribeiro De Andrade | Sem 3 | Sección: Sin Sección -> B
    (2020, 1, 5830): 'C',  # Talita Nassara Santos Mota Silva | Sem 3 | Sección: Sin Sección -> C
    (2020, 1, 5884): 'A',  # Maria Eduarda Doe Sousa Zacharias | Sem 3 | Sección: Sin Sección -> A
    (2020, 1, 6005): 'A',  # Jessica Pereira Rodrigues Galvao | Sem 5 | Sección: Sin Sección -> A
    (2020, 1, 6149): 'A',  # Pedro Henrique Aires Silva | Sem 3 | Sección: Sin Sección -> A
    (2020, 1, 6772): 'C',  # Tátyla Cristina Evangelista Silva | Sem 2 | Sección: Sin Sección -> C
    (2020, 1, 6817): 'A',  # Bruna Bezerra Da Silva | Sem 5 | Sección: Sin Sección -> A
    (2020, 1, 6885): 'E',  # Ramom Alberto Geroncio De Almeida | Sem 3 | Sección: Sin Sección -> E
    (2020, 1, 7013): 'H',  # Henry Alexandre De Oliveira Domenes | Sem 1 | Sección: Sin Sección -> H
    (2020, 1, 7014): 'H',  # Bruna De Jesus Da Silva | Sem 1 | Sección: Sin Sección -> H
    (2020, 1, 7260): 'G',  # Roger Alves Dos Santos Calisto | Sem 3 | Sección: Sin Sección -> G
    (2020, 1, 7617): 'A',  # Alice Lima Do Nascimento | Sem 2 | Sección: Sin Sección -> A
    (2020, 1, 7631): 'F',  # Victor Miguel Sampaio De Souza Dos Santos | Sem 2 | Sección: Sin Sección -> F
    (2020, 1, 8246): 'G',  # Luis Afonso De Alencar Ferreira | Sem 1 | Sección: Sin Sección -> G
    (2020, 1, 8410): 'E',  # Gabriela De Sousa Maciel | Sem 1 | Sección: Sin Sección -> E
    (2020, 1, 8469): 'E',  # Diully Sandalla De Souza Valles | Sem 1 | Sección: Sin Sección -> E
    (2020, 1, 8578): 'A',  # Paola Cristina Godoy Ribeiro | Sem 2 | Sección: Sin Sección -> A
    (2020, 1, 8946): 'E',  # Eduardo Da Fonseca Hreneczen | Sem 1 | Sección: Sin Sección -> E
    (2020, 1, 9397): 'No tiene sección',  # Patricia Uchoa Da Conceicao | Sem 1 | Sección: Sin Sección -> No tiene sección
    (2020, 1, 9409): 'A',  # Bresley Neves Figueredo | Sem 1 | Sección: Sin Sección -> A
    (2020, 1, 9413): 'C',  # Matheus Felipe Macedo Teixeira | Sem 1 | Sección: Sin Sección -> C
    (2020, 1, 9492): 'H',  # Paula Carolina Fresk De Quadros | Sem 1 | Sección: Sin Sección -> H
    (2020, 1, 9559): 'A',  # Carlyane Rodrigues Franco | Sem 1 | Sección: Sin Sección -> A
    (2020, 1, 9686): 'E',  # Jose Silva Sousa | Sem 1 | Sección: Sin Sección -> E
    (2020, 1, 9739): 'No tiene sección',  # Kayque Leandro Mamedes Silva | Sem 1 | Sección: Sin Sección -> No tiene sección
    (2020, 1, 9769): 'E',  # Tamires Souza Franca | Sem 1 | Sección: Sin Sección -> E
    (2020, 1, 9778): 'No tiene sección',  # José Alonso Rodrigues Chaves | Sem 1 | Sección: Sin Sección -> No tiene sección
    (2020, 1, 9901): 'I',  # Higor Gabriel Baieta Bohrer | Sem 1 | Sección: Sin Sección -> I
    (2020, 1, 10162): 'No tiene sección',  # Tais Naiara Grzibowski Machado | Sem 1 | Sección: Sin Sección -> No tiene sección
    (2020, 1, 10208): 'A',  # Lorena Homobono Belfor Maciel | Sem 1 | Sección: Sin Sección -> A
    (2020, 1, 10212): 'J',  # Pedro Lucas Goncalves Da Mota | Sem 1 | Sección: Sin Sección -> J
    (2020, 1, 10416): 'D',  # Richard Vinicius Andrade | Sem 5 | Sección: Sin Sección -> D
    (2020, 1, 10622): 'G',  # Vinicius Jardinetti Poiani | Sem 1 | Sección: Sin Sección -> G
    (2020, 1, 10642): 'H',  # Luiz Felipe Rodrigues De Azevedo Costa | Sem 1 | Sección: Sin Sección -> H
    (2020, 1, 10772): 'B',  # Deesy Reey Ferreira De Souza Moura | Sem 1 | Sección: Sin Sección -> B
    (2020, 1, 10995): 'C',  # Isaac Nascimento Pereira | Sem 2 | Sección: Sin Sección -> C
    (2020, 1, 11053): 'E',  # Erivan Pereira Veloso | Sem 3 | Sección: Sin Sección -> E
    (2020, 1, 11300): 'C',  # Anne Karoline Passos Da Silva | Sem 2 | Sección: Sin Sección -> C
    (2020, 1, 11304): 'C',  # Lucas Eduardo Falcão Reis | Sem 2 | Sección: Sin Sección -> C
    (2020, 1, 11354): 'C',  # Aline Cristina Rocha | Sem 2 | Sección: Sin Sección -> C
    (2020, 2, 625): 'B',  # Lilian Mara Souza | Sem 5 | Sección: Sin Sección -> B
    (2020, 2, 710): 'B',  # Gabrieli Bizinelli Huk | Sem 4 | Sección: Sin Sección -> B
    (2020, 2, 4620): 'B',  # Matheus Emilio Rodrigues De Souza | Sem 4 | Sección: Sin Sección -> B
    (2020, 2, 6852): 'No tiene sección',  # Jean Carlo De Camargo Dos Anjos | Sem 1 | Sección: Sin Sección -> No tiene sección
    (2020, 2, 7438): 'F',  # Igor Zanuto Da Cruz | Sem 3 | Sección: Sin Sección -> F
    (2020, 2, 8275): 'I',  # Carlos Eduardo Sousa Silva | Sem 1 | Sección: Sin Sección -> I
    (2020, 2, 8828): 'G',  # Vinicius Felisbino | Sem 2 | Sección: Sin Sección -> G
    (2020, 2, 9097): 'C',  # Fernanda Passos Almeida | Sem 2 | Sección: Sin Sección -> C
    (2020, 2, 9201): 'C',  # Gabriela Thums Hoff | Sem 2 | Sección: Sin Sección -> C
    (2020, 2, 10270): 'E',  # Bruna Ferreira De Morais | Sem 2 | Sección: Sin Sección -> E
    (2020, 2, 10729): 'D',  # Gleiciane Ad-Vincula Almeida | Sem 1 | Sección: Sin Sección -> D
    (2020, 2, 11257): 'No tiene sección',  # Fausto Dias Borges | Sem 2 | Sección: Sin Sección -> No tiene sección
    (2020, 2, 11860): 'I',  # Adison De Jesus Santos | Sem 1 | Sección: Sin Sección -> I
    (2020, 2, 13593): 'No tiene sección',  # Marcos Oélio Nascimento Da Silva | Sem 2 | Sección: Sin Sección -> No tiene sección
    (2021, 1, 77): 'F',  # Elisa Ribeiro Garcia | Sem 5 | Sección: Sin Sección -> F
    (2021, 1, 85): 'B',  # Marcos Antonio Coelho Gama | Sem 7 | Sección: Sin Sección -> B
    (2021, 1, 86): 'B',  # Thais Silva Andrade Gama | Sem 7 | Sección: Sin Sección -> B
    (2021, 1, 118): 'B',  # Juan De Oliveira Senhuk | Sem 7 | Sección: Sin Sección -> B
    (2021, 1, 496): 'F',  # Najahra Lidianny Meneses De Oliveira | Sem 5 | Sección: Sin Sección -> F
    (2021, 1, 536): 'B',  # Karen Ramos Costa | Sem 7 | Sección: Sin Sección -> B
    (2021, 1, 695): 'E',  # Bruna Santos Guimaraes | Sem 7 | Sección: Sin Sección -> E
    (2021, 1, 703): 'A',  # Aguyda Fernandes Da Silva Amaral | Sem 7 | Sección: Sin Sección -> A
    (2021, 1, 5830): 'B',  # Talita Nassara Santos Mota Silva | Sem 4 | Sección: Sin Sección -> B
    (2021, 1, 6377): 'E',  # Anderson Bringhenti Goncalves | Sem 5 | Sección: Sin Sección -> E
    (2021, 1, 6848): 'E',  # Thais Lopes Araujo | Sem 5 | Sección: Sin Sección -> E
    (2021, 1, 8675): 'D',  # Gabriel Damian De Freitas Queiroz | Sem 3 | Sección: Sin Sección -> D
    (2021, 1, 10131): 'E',  # Shayra De Sousa Britto | Sem 3 | Sección: Sin Sección -> E
    (2021, 1, 10952): 'E- Turno mañana',  # Frazio Jose Felipe Da Silva | Sem 2 | Sección: Sin Sección -> E- Turno mañana
    (2021, 1, 11920): 'I',  # Hillary Ludmilla Silva Araujo | Sem 1 | Sección: Sin Sección -> I
    (2021, 1, 12087): 'G',  # Fernanda Aparecida Domingues | Sem 2 | Sección: Sin Sección -> G
    (2021, 1, 12261): 'E',  # Stephane Cunha Messias | Sem 1 | Sección: Sin Sección -> E
    (2021, 1, 13366): 'D',  # Brenda Luiza Teixeira Izabel | Sem 5 | Sección: Sin Sección -> D
    (2021, 1, 13580): 'C',  # Fabio Ferrari Libaneo De Medeiros | Sem 1 | Sección: Sin Sección -> C
    (2021, 1, 13713): 'F',  # Thalita Beviani Parigi | Sem 1 | Sección: Sin Sección -> F
    (2021, 1, 13937): 'H',  # Luciano Pereira Nascimento | Sem 1 | Sección: Sin Sección -> H
    (2021, 1, 13938): 'H',  # Ana Carolina Reis Dos Santos | Sem 1 | Sección: Sin Sección -> H
    (2021, 1, 14338): 'D',  # Manoel Goncalves Dias Netto Medina | Sem 6 | Sección: Sin Sección -> D
    (2021, 2, 176): 'B',  # Lara Amanda Martins De Barros | Sem 8 | Sección: Sin Sección -> B
    (2021, 2, 298): 'A',  # Lucas Figueiredo Cordeiro Silva | Sem 8 | Sección: Sin Sección -> A
    (2021, 2, 375): 'E',  # Flávia Fernanda Cunha Casamali | Sem 7 | Sección: Sin Sección -> E
    (2021, 2, 6428): 'A',  # Pierre Horacio Siqueira Gomes | Sem 6 | Sección: Sin Sección -> A
    (2021, 2, 7518): 'B',  # Werbeth Paulino Do Nascimento | Sem 5 | Sección: Sin Sección -> B
    (2021, 2, 7829): 'E',  # Guilherme De Fraga Machado | Sem 5 | Sección: Sin Sección -> E
    (2021, 2, 8259): 'D',  # Rubens Francisco Franco Junior | Sem 4 | Sección: Sin Sección -> D
    (2021, 2, 8275): 'G',  # Carlos Eduardo Sousa Silva | Sem 2 | Sección: Sin Sección -> G
    (2021, 2, 9503): 'E',  # Bianca Inacia Martins Do Nascimento | Sem 5 | Sección: Sin Sección -> E
    (2021, 2, 10842): 'F',  # Paola Sargento Silva | Sem 5 | Sección: Sin Sección -> F
    (2021, 2, 10999): 'B',  # Joao Marcos Dos Anjos Santos | Sem 3 | Sección: Sin Sección -> B
    (2021, 2, 11555): 'G',  # Welton Bohry De Souza | Sem 5 | Sección: Sin Sección -> G
    (2021, 2, 11556): 'C- Integral',  # Raissa Pinto Bohry | Sem 5 | Sección: Sin Sección -> C- Integral
    (2021, 2, 13906): 'F',  # Daniela Paulina Marques | Sem 2 | Sección: Sin Sección -> F
    (2021, 2, 14549): 'F',  # Thabata Rayssa Mazzon | Sem 2 | Sección: Sin Sección -> F
    (2022, 1, 125): 'D',  # Bianca De Oliveira Aragao | Sem 8 | Sección: Sin Sección -> D
    (2022, 1, 572): 'B',  # Bruno Brasil Miranda | Sem 7 | Sección: Sin Sección -> B
    (2022, 1, 654): 'A',  # Izabel Cristina Albino Gomes | Sem 9 | Sección: Sin Sección -> A
    (2022, 1, 942): 'B',  # Sthefanie Horn Schwarz | Sem 10 | Sección: Sin Sección -> B
    (2022, 1, 4490): 'E',  # Giovanna Moreira De Almeida | Sem 7 | Sección: Sin Sección -> E
    (2022, 1, 6027): 'C',  # Thiago Lucio Moreira | Sem 6 | Sección: Sin Sección -> C
    (2022, 1, 6911): 'D',  # Carlos Henrique Pereira Macedo | Sem 6 | Sección: Sin Sección -> D
    (2022, 1, 7363): 'B',  # Gabriel Sousa De Rezende Nunes | Sem 6 | Sección: Sin Sección -> B
    (2022, 1, 7951): 'E- integral DESACTIVAR',  # Fabricio Queiroz | Sem 7 | Sección: Sin Sección -> E- integral DESACTIVAR
    (2022, 1, 9201): 'A',  # Gabriela Thums Hoff | Sem 3 | Sección: Sin Sección -> A
    (2022, 1, 9283): 'A',  # Luciene Siqueira Ribeiro | Sem 7 | Sección: Sin Sección -> A
    (2022, 1, 9907): 'A',  # Fernando Jose Da Silva | Sem 4 | Sección: Sin Sección -> A
    (2022, 1, 10077): 'D',  # Leandro Dos Santos Pereira | Sem 5 | Sección: Sin Sección -> D
    (2022, 1, 11381): 'F',  # Livia Maria Henares Albano Gouveia | Sem 4 | Sección: Sin Sección -> F
    (2022, 1, 12402): 'G',  # Welington Bobato Alves | Sem 3 | Sección: Sin Sección -> G
    (2022, 1, 12959): 'D',  # Brunno Alves Luz | Sem 3 | Sección: Sin Sección -> D
    (2022, 1, 13439): 'A',  # Amanda Homeniuk Machado | Sem 3 | Sección: Sin Sección -> A
    (2022, 1, 15753): 'C',  # Amanda Leticia De Oliveira Pinto | Sem 1 | Sección: Sin Sección -> C
    (2022, 1, 17526): 'L',  # Matheus Lopes Da Silva | Sem 1 | Sección: Sin Sección -> L
    (2022, 2, 23): 'B',  # Andre Silverio Dos Santos | Sem 9 | Sección: Sin Sección -> B
    (2022, 2, 197): 'A',  # Eliel Juliano Ruivo | Sem 9 | Sección: Sin Sección -> A
    (2022, 2, 5938): 'C',  # Adrielton Cantilho Lopes | Sem 5 | Sección: Sin Sección -> C
    (2022, 2, 6009): 'A',  # Esther Adele Walt Buschle | Sem 8 | Sección: Sin Sección -> A
    (2022, 2, 7221): 'B',  # David De Almeida Barros | Sem 8 | Sección: Sin Sección -> B
    (2022, 2, 7349): 'A',  # Daniel Oliveira Leao Alencar | Sem 8 | Sección: Sin Sección -> A
    (2022, 2, 8557): 'B',  # Vitoria Maria Rodrigues Fernandes | Sem 6 | Sección: Sin Sección -> B
    (2022, 2, 10450): 'A',  # Ezequias Gomes Dos Santos | Sem 6 | Sección: Sin Sección -> A
    (2022, 2, 14211): 'A',  # Joao Vitor Alves Goncalves | Sem 8 | Sección: Sin Sección -> A
    (2022, 2, 14524): 'D',  # Djaymily Roberto Evangelista | Sem 2 | Sección: Sin Sección -> D
    (2022, 2, 14900): 'A',  # Victoria Rocha Menezes | Sem 2 | Sección: Sin Sección -> A
    (2022, 2, 16720): 'F',  # Andrey Fabien Facanha Da Silva Dos Santos | Sem 2 | Sección: Sin Sección -> F
    (2023, 1, 6817): 'A',  # Bruna Bezerra Da Silva | Sem 10 | Sección: Sin Sección -> A
    (2023, 1, 8257): 'A',  # Julia Ellen Goncalves | Sem 7 | Sección: Sin Sección -> A
    (2023, 1, 8588): 'B',  # Leandro De Sousa Ribeiro | Sem 7 | Sección: Sin Sección -> B
    (2023, 1, 8710): 'C',  # Glauber Filipe Alcantara De Oliveira | Sem 8 | Sección: Sin Sección -> C
    (2023, 1, 9434): 'A',  # Jackson Weslley Oliveira Santos | Sem 10 | Sección: Sin Sección -> A
    (2023, 1, 9542): 'A',  # Joao Paulo Rodrigues Dos Santos | Sem 12 | Sección: Sin Sección -> A
    (2023, 1, 9796): 'A',  # Wilson Marques Da Costa Neto | Sem 12 | Sección: Sin Sección -> A
    (2023, 1, 9947): 'A',  # Flavio Rodrigues Guimaraes | Sem 12 | Sección: Sin Sección -> A
    (2023, 1, 9956): 'A',  # Bruno Giurizatto Rodrigues | Sem 12 | Sección: Sin Sección -> A
    (2023, 1, 10061): 'A',  # Wendell Karlo Silva Oliveira | Sem 12 | Sección: Sin Sección -> A
    (2023, 1, 10321): 'A',  # Alex Vinicius Da Silva Carvalho | Sem 12 | Sección: Sin Sección -> A
    (2023, 1, 10335): 'A',  # Beatriz Dias Campos | Sem 12 | Sección: Sin Sección -> A
    (2023, 1, 10491): 'A',  # Mario Vitor Guirro Endo | Sem 12 | Sección: Sin Sección -> A
    (2023, 1, 10826): 'A',  # Samara Roberta Vieira Teles | Sem 12 | Sección: Sin Sección -> A
    (2023, 1, 10918): 'A',  # Eduardo Valencio Neto | Sem 12 | Sección: Sin Sección -> A
    (2023, 1, 11179): 'A',  # Monalisa Moraes Lobo | Sem 12 | Sección: Sin Sección -> A
    (2023, 1, 14954): 'E',  # Amanda Monteiro Dos Reis Nolding | Sem 5 | Sección: Sin Sección -> E
    (2023, 1, 15229): 'D',  # Patricia Gomes De Araujo | Sem 3 | Sección: Sin Sección -> D
    (2023, 1, 19661): 'B',  # Monalisa Patricia Donas Gimenes | Sem 1 | Sección: Sin Sección -> B
    (2023, 1, 20378): 'A',  # Joao Victor Rodrigues Serezo | Sem 1 | Sección: Sin Sección -> A
    (2023, 2, 4398): 'C',  # Adielly Carvalhosa Da Costa | Sem 8 | Sección: Sin Sección -> C
    (2023, 2, 7887): 'C',  # Fernanda Voichicoski Dos Santos Souza | Sem 8 | Sección: Sin Sección -> C
    (2023, 2, 10740): 'A',  # Felipe Ventura Afonso Souza | Sem 12 | Sección: Sin Sección -> A
    (2024, 1, 44): 'B',  # Victoria Oliveira De Jesus Fleiman | Sem 11 | Sección: Sin Sección -> B
    (2024, 1, 4608): 'B',  # Kalita Rebeca Germano Fogaca | Sem 10 | Sección: Sin Sección -> B
    (2024, 1, 6141): 'TITULACION I',  # Victor Hugo Espindola Olmedo | Sem 12 | Sección: Sin Sección -> TITULACION I
    (2024, 1, 6169): 'TITULACION I',  # Kalybia Moreira De Oliveira Cavalcanti | Sem 12 | Sección: Sin Sección -> TITULACION I
    (2024, 1, 6403): 'TITULACION I',  # Francisco Vieira Soares Junior | Sem 12 | Sección: Sin Sección -> TITULACION I
    (2024, 1, 6408): 'TITULACION I',  # Carla Ferreira Dos Santos | Sem 12 | Sección: Sin Sección -> TITULACION I
    (2024, 1, 6656): 'TITULACION I',  # Patricia Pereira Lima Miranda | Sem 12 | Sección: Sin Sección -> TITULACION I
    (2024, 1, 8489): 'A',  # Paulo Felipe Lazarino | Sem 8 | Sección: Sin Sección -> A
    (2024, 1, 12286): 'B',  # Rafael Pontes Miranda | Sem 3 | Sección: Sin Sección -> B
    (2024, 1, 14700): 'A',  # Camilla Maria Viana Barros | Sem 6 | Sección: Sin Sección -> A
    (2024, 1, 14946): 'A',  # Gabriel Gleidson Silva Amaral | Sem 6 | Sección: Sin Sección -> A
    (2024, 1, 15402): 'C',  # Rosangela Mauricio De Freitas Petry | Sem 1 | Sección: Sin Sección -> C
    (2024, 1, 15907): 'C',  # Maria Eduarda Soares | Sem 4 | Sección: Sin Sección -> C
    (2024, 1, 17435): 'D',  # Breno Fair | Sem 5 | Sección: Sin Sección -> D
    (2024, 2, 7538): 'C',  # Elaine Rodrigues Dos Santos | Sem 10 | Sección: Sin Sección -> C
    (2024, 2, 8349): 'A',  # Rodrigo Fabrizzio Inacio | Sem 11 | Sección: Sin Sección -> A
    (2024, 2, 9419): 'C',  # Kellen Ribeiro Izaias De Souza | Sem 10 | Sección: Sin Sección -> C
    (2024, 2, 14900): 'B',  # Victoria Rocha Menezes | Sem 3 | Sección: Sin Sección -> B
    (2024, 2, 19670): 'B',  # Mirian Albuquerque De Barros Granados | Sem 3 | Sección: Sin Sección -> B
    (2025, 1, 123): 'D',  # Darli Da Ferreira | Sem 5 | Sección: Sin Sección -> D
    (2025, 1, 7194): 'A',  # Luis Henrique Terra Rosa | Sem 11 | Sección: Sin Sección -> A
    (2025, 1, 7349): 'A',  # Daniel Oliveira Leao Alencar | Sem 8 | Sección: Sin Sección -> A
    (2025, 1, 7539): 'D',  # Aimée Mandel Fortunato | Sem 4 | Sección: Sin Sección -> D
    (2025, 1, 7573): 'A',  # Alessandra Gabriela Serpa Guimarães | Sem 11 | Sección: Sin Sección -> A
    (2025, 1, 7710): 'A',  # Dálety Da Silva Batista | Sem 11 | Sección: Sin Sección -> A
    (2025, 1, 7951): 'A',  # Fabricio Queiroz | Sem 9 | Sección: Sin Sección -> A
    (2025, 1, 9434): 'A',  # Jackson Weslley Oliveira Santos | Sem 11 | Sección: Sin Sección -> A
    (2025, 1, 9968): 'A',  # Genelson Victor De Jesus Santos | Sem 11 | Sección: Sin Sección -> A
    (2025, 1, 11070): 'A',  # Diego Elison Do Nascimento Silva | Sem 11 | Sección: Sin Sección -> A
    (2025, 1, 16809): 'B',  # Ana Luiza Da Silva Batista | Sem 6 | Sección: Sin Sección -> B
    (2025, 1, 21396): 'E',  # Joao Carlos Oliveira Braga | Sem 4 | Sección: Sin Sección -> E
    (2025, 1, 21518): 'F',  # Murilo Martins Alencar | Sem 2 | Sección: Sin Sección -> F
    (2025, 1, 22375): 'A',  # Leopoldo Krapp De Almeida | Sem 2 | Sección: Sin Sección -> A
    (2025, 1, 22982): 'B',  # Isabelly Aparecida Fachini | Sem 3 | Sección: Sin Sección -> B
    (2025, 1, 23615): 'G',  # Leonardo Da Silva Garcia | Sem 2 | Sección: Sin Sección -> G
    (2025, 1, 23821): 'I',  # Jorge Tessele Barreto Da Silva | Sem 3 | Sección: Sin Sección -> I
    (2025, 1, 24397): 'C',  # Suanne Kim | Sem 2 | Sección: Sin Sección -> C
    (2025, 1, 24469): 'D',  # Maiko Diogo Pinheiro Da Silva | Sem 2 | Sección: Sin Sección -> D
    (2025, 1, 24810): 'F',  # Aquidauani Cunha Schmall Parente | Sem 2 | Sección: Sin Sección -> F
    (2025, 1, 24928): 'G',  # Maria Fernanda Rosa Cordeiro | Sem 2 | Sección: Sin Sección -> G
    (2025, 2, 4398): 'A',  # Adielly Carvalhosa Da Costa | Sem 11 | Sección: Sin Sección -> A
    (2025, 2, 6372): 'A',  # Lander Hydeaky Ihara Conceicao | Sem 12 | Sección: Sin Sección -> A
    (2025, 2, 7221): 'A',  # David De Almeida Barros | Sem 11 | Sección: Sin Sección -> A
    (2025, 2, 7979): 'A',  # Gabriel Souza De Oliveira | Sem 12 | Sección: Sin Sección -> A
    (2025, 2, 9194): 'A',  # Tarcisio Monteiro Do Nascimento | Sem 10 | Sección: Sin Sección -> A
    (2025, 2, 9506): 'C',  # Thales Henrique De Oliveira | Sem 10 | Sección: Sin Sección -> C
    (2025, 2, 10447): 'A',  # Iago Belinato Miguel | Sem 12 | Sección: Sin Sección -> A
    (2025, 2, 15753): 'C',  # Amanda Leticia De Oliveira Pinto | Sem 10 | Sección: Sin Sección -> C
    (2025, 2, 15907): 'C',  # Maria Eduarda Soares | Sem 5 | Sección: Sin Sección -> C
    (2025, 2, 16051): 'B',  # Leticia Cordeiro Da Silveira | Sem 4 | Sección: Sin Sección -> B
    (2025, 2, 17677): 'A',  # Gabriel Zampieri De Aranda Amado | Sem 11 | Sección: Sin Sección -> A
    (2025, 2, 22863): 'F',  # Luiz Otaviano Fernandes E Silva | Sem 2 | Sección: Sin Sección -> F
    (2025, 2, 23138): 'F',  # Pedro Henrique De Souza Oliveira | Sem 4 | Sección: Sin Sección -> F
    (2025, 2, 23626): 'J',  # Cristina Sarai Mamani Yujra | Sem 4 | Sección: Sin Sección -> J
    (2025, 2, 24050): 'A',  # Emanuel Davi De Sousa Sousa | Sem 3 | Sección: Sin Sección -> A
    (2025, 2, 24178): 'H',  # Deivid Ristow Da Costa | Sem 3 | Sección: Sin Sección -> H
    (2025, 2, 24206): 'E',  # Ana Julia Da Silva | Sem 3 | Sección: Sin Sección -> E
    (2025, 2, 24312): 'C',  # Paulo Sergio Da Silva Paula | Sem 3 | Sección: Sin Sección -> C
    (2025, 2, 25105): 'H',  # Hassana Said Nóbrega Hijazi | Sem 3 | Sección: Sin Sección -> H
}

# ─────────────────────────────────────────────────────────────────────────────
# 2. SECCIONES OFICIALES DE PERIODO (327 REGISTROS)
# Clave: (ano_periodo_letivo, periodo_anual_periodo_letivo, usuarios_id) -> seccion_oficial
# Comentario: # Nombre del Alumno | Sem X | Sección: turma(s)_origen -> seccion_oficial
# ─────────────────────────────────────────────────────────────────────────────
SECCIONES_PERIODO_OFICIALES_V2 = {
    (2018, 2, 304): 'C',  # Gabriela Lissa De Paula | Sem 1 | Sección: Turma Nivelacion C, Turma de Habilitación -> C
    (2019, 1, 6079): 'NIVELACIÓN FEBRERO 2019',  # Alice De Souza Valadao | Sem 2 | Sección: B, NIVELACIÓN FEBRERO 2019 -> NIVELACIÓN FEBRERO 2019
    (2019, 1, 6127): 'NIVELACIÓN FEBRERO 2019',  # Jose Pereira De Lima Junior | Sem 2 | Sección: B, NIVELACIÓN FEBRERO 2019 -> NIVELACIÓN FEBRERO 2019
    (2019, 1, 6272): 'NIVELACIÓN FEBRERO 2019',  # Matilde Cristobalina Rosado Jimenez | Sem 2 | Sección: B, NIVELACIÓN FEBRERO 2019 -> NIVELACIÓN FEBRERO 2019
    (2019, 1, 6355): 'NIVELACIÓN FEBRERO 2019',  # Daniel De Paiva Leal | Sem 2 | Sección: B, NIVELACIÓN FEBRERO 2019 -> NIVELACIÓN FEBRERO 2019
    (2019, 1, 6388): 'NIVELACIÓN FEBRERO 2019',  # Karlos Rangel Leal Lima | Sem 2 | Sección: B, NIVELACIÓN FEBRERO 2019 -> NIVELACIÓN FEBRERO 2019
    (2019, 1, 6396): 'NIVELACIÓN FEBRERO 2019',  # Gislaine Aoki Nagano | Sem 2 | Sección: B, NIVELACIÓN FEBRERO 2019 -> NIVELACIÓN FEBRERO 2019
    (2019, 1, 6528): 'NIVELACIÓN FEBRERO 2019',  # Diamille Rosangela Barroso | Sem 2 | Sección: B, NIVELACIÓN FEBRERO 2019 -> NIVELACIÓN FEBRERO 2019
    (2019, 1, 6660): 'F',  # Keila Rosa De Oliveira | Sem 1 | Sección: D -> F
    (2019, 1, 6758): 'B',  # Beatriz Oliveira De Araujo | Sem 1 | Sección: B, D -> B
    (2019, 1, 6780): 'NIVELACIÓN FEBRERO 2019',  # Isabella De Paula Mesquita Silva | Sem 2 | Sección: B, NIVELACIÓN FEBRERO 2019 -> NIVELACIÓN FEBRERO 2019
    (2019, 1, 6822): 'NIVELACIÓN FEBRERO 2019',  # Aline Laureano Da Silva | Sem 2 | Sección: B, NIVELACIÓN FEBRERO 2019 -> NIVELACIÓN FEBRERO 2019
    (2019, 1, 6872): 'NIVELACIÓN FEBRERO 2019',  # Mercia Costa Medina | Sem 2 | Sección: B, NIVELACIÓN FEBRERO 2019 -> NIVELACIÓN FEBRERO 2019
    (2019, 1, 6874): 'NIVELACIÓN FEBRERO 2019',  # Carutia Araujo Soares | Sem 2 | Sección: B, NIVELACIÓN FEBRERO 2019 -> NIVELACIÓN FEBRERO 2019
    (2019, 1, 6930): 'NIVELACIÓN FEBRERO 2019',  # Mirna Ancelotti | Sem 2 | Sección: B, NIVELACIÓN FEBRERO 2019 -> NIVELACIÓN FEBRERO 2019
    (2019, 2, 168): 'B',  # Christiane Carvalho Ribeiro | Sem 2 | Sección: C -> B
    (2019, 2, 174): 'B',  # Maria Geovana Rodrigues De Sousa | Sem 2 | Sección: A, F -> B
    (2019, 2, 3368): 'B - INTEGRAL DESACT',  # Flenikin Soares Gomes | Sem 3 | Sección: B, B - INTEGRAL DESACT, H 2021/2 -> B - INTEGRAL DESACT
    (2019, 2, 4608): 'E',  # Kalita Rebeca Germano Fogaca | Sem 2 | Sección: D, E -> E
    (2019, 2, 4615): 'E',  # Ibene Dos Santos Nascimento | Sem 2 | Sección: B -> E
    (2019, 2, 6310): 'B',  # Maria Augusta Balduino Rodrigues Custodio | Sem 3 | Sección: B - INTEGRAL DESACT -> B
    (2019, 2, 6318): 'A',  # Mary Miranda Cairo Guimaraes | Sem 1 | Sección: C -> A
    (2019, 2, 6374): 'B',  # Gustavo Rafael Nali | Sem 1 | Sección: C -> B
    (2019, 2, 6844): 'NIVELACIÓN 2019/2',  # Edvaldo Dos Santos Oliveira Pereira | Sem 2 | Sección: E- integral DESACTIVAR, NIVELACIÓN 2019/2 -> NIVELACIÓN 2019/2
    (2019, 2, 6896): 'C- Integral',  # Eric Felipesilva Gomes | Sem 1 | Sección: A, C- Integral -> C- Integral
    (2019, 2, 7262): 'NIVELACIÓN 2019/2',  # Silvana Munhoz | Sem 2 | Sección: D, NIVELACIÓN 2019/2 -> NIVELACIÓN 2019/2
    (2019, 2, 7562): 'D',  # Elizete Silva Garcia | Sem 1 | Sección: C, D - nota, NIVELACIÓN -> D
    (2019, 2, 7649): 'E',  # Tatiana De Moraes Souza Do Nascimento | Sem 2 | Sección: E- integral DESACTIVAR, PRO- EFICICIENCIA 2019/2 -> E
    (2019, 2, 7702): 'D',  # Eduarda Litig Silva | Sem 1 | Sección: D- INTEGRAL -> D
    (2019, 2, 7749): 'NIVELACIÓN 2019/2',  # Michel Marcos Neumann | Sem 2 | Sección: D, NIVELACIÓN 2019/2 -> NIVELACIÓN 2019/2
    (2019, 2, 7756): 'G',  # Joao Pedro Amaral Silva | Sem 1 | Sección: D- INTEGRAL -> G
    (2019, 2, 7757): 'NIVELACIÓN 2019/2',  # Dayane Soares De Oliveira Matos | Sem 2 | Sección: D, NIVELACIÓN 2019/2 -> NIVELACIÓN 2019/2
    (2019, 2, 7875): 'NIVELACIÓN 2019/2',  # Kathleen Sousa Silva | Sem 2 | Sección: D, NIVELACIÓN 2019/2 -> NIVELACIÓN 2019/2
    (2019, 2, 7950): 'NIVELACIÓN 2019/2',  # Mirna Michele Souza Tavares | Sem 2 | Sección: E- integral DESACTIVAR, NIVELACIÓN 2019/2 -> NIVELACIÓN 2019/2
    (2019, 2, 7985): 'NIVELACIÓN 2019/2',  # Jeferson Batista Ribeiro | Sem 2 | Sección: E- integral DESACTIVAR, NIVELACIÓN 2019/2 -> NIVELACIÓN 2019/2
    (2020, 1, 593): 'B - INTEGRAL DESACT',  # Pedro Jurandy Guedes Laune | Sem 4 | Sección: B, B - INTEGRAL DESACT -> B - INTEGRAL DESACT
    (2020, 1, 715): 'E',  # Arnaldo Braga Costa Neto | Sem 3 | Sección: E- integral DESACTIVAR -> E
    (2020, 1, 2873): 'B - INTEGRAL DESACT',  # Luisa Gabriela Colombelli Brito | Sem 4 | Sección: A, B - INTEGRAL DESACT -> B - INTEGRAL DESACT
    (2020, 1, 5420): 'E',  # Milena Eduarda Da Conceicao Barbosa | Sem 3 | Sección: E- integral DESACTIVAR -> E
    (2020, 1, 6657): 'C',  # Arthur Fernandes Rios Prado | Sem 4 | Sección: A -> C
    (2020, 1, 6779): 'D',  # Ana Claudia Prates Alves Ferreira | Sem 2 | Sección: A -> D
    (2020, 1, 6831): 'D',  # Danitielly Denise Pinheiro | Sem 3 | Sección: D - nota -> D
    (2020, 1, 7403): 'D',  # Amanda De Alfaia Rocha | Sem 2 | Sección: D- INTEGRAL -> D
    (2020, 1, 8601): 'G',  # Morgana Risczik | Sem 1 | Sección: G- INTEGRAL -> G
    (2020, 1, 8627): 'E- Turno tarde',  # Rafael De Paula Freitas Norgang | Sem 1 | Sección: E, E- Turno tarde -> E- Turno tarde
    (2020, 1, 9859): 'G',  # Heloisa De Mira Leal | Sem 1 | Sección: G- INTEGRAL -> G
    (2020, 1, 10574): 'D',  # Arly Fernanda Pacheco Da Silva | Sem 3 | Sección: D, D- INTEGRAL, E- integral DESACTIVAR -> D
    (2020, 1, 10739): 'B',  # Dayane De Lima Abadia | Sem 4 | Sección: B-Integral -> B
    (2020, 1, 11117): 'F',  # Marouze Dos Santos Sousa | Sem 1 | Sección: F- Turno mañana -> F
    (2020, 2, 6758): 'B',  # Beatriz Oliveira De Araujo | Sem 5 | Sección: B, D -> B
    (2020, 2, 8518): 'E',  # Alyce Moreno Lopes Da Silva | Sem 1 | Sección: E- Turno mañana -> E
    (2020, 2, 8578): 'A',  # Paola Cristina Godoy Ribeiro | Sem 2 | Sección: B -> A
    (2020, 2, 8829): 'G',  # Maria Carolina Lemos Da Silva | Sem 1 | Sección: G- Turno noche -> G
    (2020, 2, 9769): 'E',  # Tamires Souza Franca | Sem 1 | Sección: E- Turno mañana -> E
    (2020, 2, 9884): 'A',  # Natalia Silva Felix Dantas | Sem 1 | Sección: B -> A
    (2020, 2, 10486): 'A',  # Izabel Aparecida Rejes | Sem 1 | Sección: B -> A
    (2020, 2, 10777): 'No tiene sección',  # Daniele Sirqueira Lo | Sem 1 | Sección: A -> No tiene sección
    (2020, 2, 10977): 'A',  # Marcos Vinicius Carvalho Nascimento | Sem 1 | Sección: B -> A
    (2020, 2, 10999): 'E',  # Joao Marcos Dos Anjos Santos | Sem 1 | Sección: B -> E
    (2020, 2, 11232): 'A',  # Sthefanny Lorrany Veloso Borges | Sem 1 | Sección: E- Turno mañana -> A
    (2020, 2, 11245): 'B',  # Rosa Mistica Pereira Davalos | Sem 1 | Sección: B - INTEGRAL DESACT, B-Integral, C -> B
    (2020, 2, 11256): 'E',  # Werllysson Carlos Santos De Oliveira Pereira | Sem 1 | Sección: E- Turno mañana -> E
    (2020, 2, 11283): 'E',  # Isadora Pinheiro Vincenzi | Sem 1 | Sección: E- Turno mañana -> E
    (2020, 2, 11308): 'E',  # Hyan Yallen Pereira De França | Sem 1 | Sección: B -> E
    (2020, 2, 11365): 'E',  # Debora Maria Teixeira Lira Dias | Sem 1 | Sección: B -> E
    (2020, 2, 11434): 'C',  # Ana Lucia Pereira Santos Varanis | Sem 1 | Sección: B -> C
    (2020, 2, 11456): 'E',  # Lucas Soares Santos | Sem 1 | Sección: E- Turno mañana -> E
    (2020, 2, 11548): 'E',  # Kilda Veras Gouveia | Sem 1 | Sección: E- Turno mañana -> E
    (2020, 2, 11613): 'A',  # Ivanilde Reis Mota | Sem 1 | Sección: B -> A
    (2020, 2, 11615): 'A',  # Simone Cristiane Steffens | Sem 1 | Sección: B -> A
    (2020, 2, 11674): 'G',  # Ronny Peterson Soares Santos | Sem 1 | Sección: G- Turno noche -> G
    (2020, 2, 11697): 'E',  # Antonio Bruno Pereira Viana | Sem 1 | Sección: E- Turno mañana -> E
    (2020, 2, 11703): 'E',  # Vagner Bueno Salome De Souza | Sem 1 | Sección: B -> E
    (2020, 2, 11709): 'C',  # Vanessa Pereira De Souza Bandeira | Sem 1 | Sección: B -> C
    (2020, 2, 11749): 'No tiene sección',  # Raimundo Nonato Rodrigues | Sem 1 | Sección: B -> No tiene sección
    (2020, 2, 11776): 'G',  # Douglas Serrano | Sem 1 | Sección: G- INTEGRAL -> G
    (2020, 2, 11787): 'C',  # Glaucia Vilela Parente | Sem 1 | Sección: B -> C
    (2020, 2, 11911): 'E- Turno mañana',  # Pedro Fontes Madeira | Sem 1 | Sección: B, E- Turno mañana -> E- Turno mañana
    (2020, 2, 11933): 'C',  # Nelson Marquesan Carvalho Sousa | Sem 1 | Sección: B -> C
    (2020, 2, 11959): 'A',  # Carolina Pereira Cardoso | Sem 1 | Sección: B -> A
    (2021, 1, 7178): 'C',  # Gabriel Frederico Carramaschi | Sem 3 | Sección: C, D- INTEGRAL, E- Turno mañana -> C
    (2021, 1, 7854): 'G',  # Mayara Fernanda Leitão Pereira | Sem 3 | Sección: G- INTEGRAL -> G
    (2021, 1, 9965): 'D',  # Kevin Cesar Rodrigues Da Silva | Sem 5 | Sección: A, C, D - nota, E- Turno tarde, F- Turno mañana -> D
    (2021, 1, 11123): 'D',  # Wangleson Castro Frazao | Sem 6 | Sección: B - INTEGRAL DESACT, C, C- Integral, D - nota, E- Turno tarde -> D
    (2021, 1, 11456): 'E',  # Lucas Soares Santos | Sem 2 | Sección: E- Turno mañana -> E
    (2021, 1, 11598): 'D',  # Fernando Augusto De Maria Vasconcelos | Sem 2 | Sección: E- Turno mañana -> D
    (2021, 1, 11763): 'G',  # Djefini Rumie De Carvalho | Sem 3 | Sección: G- INTEGRAL -> G
    (2021, 1, 12002): 'E- Turno mañana',  # Carlina Alves Farias | Sem 2 | Sección: B, E- Turno mañana -> E- Turno mañana
    (2021, 1, 12622): 'A',  # Rafael Goncalves Dias | Sem 5 | Sección: A, D - nota, E- Turno tarde, F- Turno mañana -> A
    (2021, 1, 12623): 'A',  # Gabriel Nunes De Lima | Sem 5 | Sección: A, D - nota, E- Turno tarde, F- Turno mañana -> A
    (2021, 1, 13027): 'E',  # Davi Possodelli Lamonica | Sem 1 | Sección: A, C, E- Turno mañana..., F- Turno mañana -> E
    (2021, 2, 662): 'B',  # Luan Victor Domingues Da Cruz | Sem 3 | Sección: E- Turno mañana... -> B
    (2021, 2, 5912): 'C',  # Marina Braga Silveira | Sem 4 | Sección: E- Turno tarde -> C
    (2021, 2, 7144): 'C',  # Gleyce Sousa De Brito | Sem 4 | Sección: E -> C
    (2021, 2, 10177): 'A',  # Renato Correa Estrela | Sem 4 | Sección: A, G- Turno noche -> A
    (2021, 2, 10622): 'I',  # Vinicius Jardinetti Poiani | Sem 2 | Sección: I - Turno mañana -> I
    (2021, 2, 11820): 'C- Integral',  # Lara Silva Medina Zevallos | Sem 5 | Sección: C -> C- Integral
    (2021, 2, 12029): 'J- Turno mañana',  # Ayne Mariane Pereira Caitano Dos Santos | Sem 2 | Sección: B, J- Turno mañana -> J- Turno mañana
    (2021, 2, 12342): 'L',  # Luana Abra Da Silva | Sem 2 | Sección: L - Turno mañana -> L
    (2021, 2, 12977): 'L',  # Ana Paula Goncalves Peixoto | Sem 2 | Sección: L - Turno mañana -> L
    (2021, 2, 13093): 'L',  # Amanda Danieli Franzen Scarpato | Sem 2 | Sección: L - Turno mañana -> L
    (2022, 1, 201): 'E',  # Rosangela Aparecida Marques Da Silva | Sem 7 | Sección: E- integral DESACTIVAR -> E
    (2022, 1, 695): 'E',  # Bruna Santos Guimaraes | Sem 7 | Sección: E- integral DESACTIVAR -> E
    (2022, 1, 3526): 'B - INTEGRAL DESACT',  # Joao Vitor Felix Milhomem | Sem 8 | Sección: B, B - INTEGRAL DESACT -> B - INTEGRAL DESACT
    (2022, 1, 4445): 'E',  # Rayane Ferreira Marques | Sem 7 | Sección: E- integral DESACTIVAR -> E
    (2022, 1, 4590): 'E',  # Isadora Zanco Adao | Sem 7 | Sección: E- integral DESACTIVAR -> E
    (2022, 1, 5565): 'E',  # Marilia De Sousa Leite | Sem 7 | Sección: E- integral DESACTIVAR -> E
    (2022, 1, 6371): 'E',  # Gleison Ihara Ribeiro | Sem 4 | Sección: E- Turno mañana -> E
    (2022, 1, 6635): 'D',  # Jefferson Reinaldo Schneider | Sem 7 | Sección: E- integral DESACTIVAR -> D
    (2022, 1, 6663): 'E',  # Leroy Frank Lozano Carvalho | Sem 7 | Sección: E- integral DESACTIVAR -> E
    (2022, 1, 7416): 'D',  # Joao Paulo De Morais Sonda | Sem 6 | Sección: D- INTEGRAL -> D
    (2022, 1, 7417): 'D',  # Juliana Barbosa Lima Ribeiro | Sem 6 | Sección: D- INTEGRAL -> D
    (2022, 1, 7489): 'D',  # Karina Evangelista Gomes | Sem 5 | Sección: G- INTEGRAL -> D
    (2022, 1, 8112): 'B',  # André Morais De Sá Ferreira | Sem 7 | Sección: E- integral DESACTIVAR -> B
    (2022, 1, 10800): 'A',  # Garniey Silva Campos | Sem 9 | Sección: A, B-Integral, EXAMEN DE CONOCIMIENTO RELEVANTE - A -> A
    (2022, 1, 10858): 'A',  # Thallita Caroliny Ferreira Da Silva E Silva | Sem 8 | Sección: C, D, E, EXAMEN DE CONOCIMIENTO RELEVANTE - C -> A
    (2022, 1, 10863): 'D',  # Alames Bruno Bispo Da Silva | Sem 6 | Sección: D- INTEGRAL, EXAMEN DE CONOCIMIENTO RELEVANTE - B -> D
    (2022, 1, 11126): 'A',  # Raquel Cristina Silva Borges | Sem 10 | Sección: B, C, D, E -> A
    (2022, 1, 11168): 'C',  # Camilla Cristiane Azevedo Marinho | Sem 5 | Sección: G- INTEGRAL -> C
    (2022, 1, 11232): 'A',  # Sthefanny Lorrany Veloso Borges | Sem 2 | Sección: B -> A
    (2022, 1, 11507): 'E',  # Deyvidi Silva Dos Anjos | Sem 4 | Sección: E- Turno mañana, EXAMEN DE CONOCIMIENTO RELEVANTE- D -> E
    (2022, 1, 12672): 'A',  # Geovanna Aparecida Alves Dos Santos | Sem 2 | Sección: C -> A
    (2022, 1, 12749): 'E',  # Mariana Portela | Sem 2 | Sección: C -> E
    (2022, 1, 13154): 'A',  # Adriel De Sousa Oliveira | Sem 2 | Sección: D -> A
    (2022, 1, 13179): 'A',  # Palloma Maria De Barros Neves | Sem 2 | Sección: E -> A
    (2022, 1, 13401): 'G',  # Soraia Cristina Figueira Barreto | Sem 2 | Sección: D -> G
    (2022, 1, 13693): 'E',  # Alan Andrade Da Silva | Sem 2 | Sección: D -> E
    (2022, 1, 13710): 'H',  # Cassio Santiago Da Costa | Sem 2 | Sección: D -> H
    (2022, 1, 14163): 'E',  # Rosberg Saboia Pereira | Sem 4 | Sección: E- Turno mañana, EXAMEN DE CONOCIMIENTO RELEVANTE- D -> E
    (2022, 1, 14323): 'I',  # Gleyce Gleyanne Alves Militao Franca | Sem 2 | Sección: E -> I
    (2022, 1, 16197): 'PJC',  # Mayse Kamille Sousa Nascimento | Sem 1 | Sección: B -> PJC
    (2022, 2, 4127): 'E',  # Dayane Aparecida De Oliveira | Sem 8 | Sección: B -> E
    (2022, 2, 7001): 'B',  # Thais Silva Cunha Cardoso | Sem 6 | Sección: G- INTEGRAL -> B
    (2022, 2, 7091): 'D',  # Priscylla Anny Ribeiro De Moraes Vasconcellos | Sem 8 | Sección: B, D -> D
    (2022, 2, 7887): 'B',  # Fernanda Voichicoski Dos Santos Souza | Sem 6 | Sección: A, B -> B
    (2022, 2, 9770): 'G',  # Adriana Nunes Guimarães | Sem 6 | Sección: G- INTEGRAL -> G
    (2022, 2, 10027): 'D',  # Antonio Alexandre Sabino | Sem 7 | Sección: D- INTEGRAL -> D
    (2022, 2, 10305): 'D',  # Antonio Flavio Neto | Sem 7 | Sección: D- INTEGRAL -> D
    (2022, 2, 10373): 'B',  # Fabricio Francisco Correa De Sousa | Sem 6 | Sección: B, F -> B
    (2022, 2, 10763): 'D',  # Karina Muriel Carbajal Dugatto | Sem 7 | Sección: D- INTEGRAL -> D
    (2022, 2, 10860): 'B',  # Franciely Sanches Livoratti | Sem 9 | Sección: A -> B
    (2022, 2, 10885): 'E',  # Brenno Santos Rodrigues Do Amorim Guimaraes | Sem 1 | Sección: H - Vespertino -> E
    (2022, 2, 10963): 'B',  # Fernanda Bueno Santana | Sem 7 | Sección: D- INTEGRAL -> B
    (2022, 2, 10988): 'C',  # Paulo Victor Picanco Ferreira Santos | Sem 7 | Sección: C, F -> C
    (2022, 2, 11214): 'A',  # Thiego Allan De Souza Monteles | Sem 8 | Sección: B -> A
    (2022, 2, 11215): 'A',  # Elys Rose Bezerra Monteles | Sem 8 | Sección: B -> A
    (2022, 2, 12241): 'G',  # David Avelino Santos Da Silva | Sem 3 | Sección: B -> G
    (2022, 2, 12854): 'D',  # Joao Gabriel Pereira Pedrosa | Sem 3 | Sección: G -> D
    (2022, 2, 12911): 'C',  # Erika Aparecida De Assis Santos Pereira Dias De Assis Santos Pereira Dias | Sem 3 | Sección: A -> C
    (2022, 2, 13048): 'E',  # Pedro Henrique Ribeiro De Almeida | Sem 3 | Sección: A -> E
    (2022, 2, 13256): 'J',  # Elisa Mara Leite Goncalves Barbosa | Sem 2 | Sección: J - Tarde -> J
    (2022, 2, 13582): 'H',  # Maria Eduarda Moreira Silva | Sem 4 | Sección: H - Vespertino -> H
    (2022, 2, 14194): 'E',  # Francisco Pedro Da Silva Neto | Sem 3 | Sección: J - Tarde -> E
    (2022, 2, 14927): 'F',  # Nathalia De Souza Santos Cestite | Sem 1 | Sección: E -> F
    (2022, 2, 15700): 'F',  # Lara Gabryellla Aves De Sá | Sem 2 | Sección: E, F - Turno tarde -> F
    (2023, 1, 135): 'TITULACION C',  # Fernanda Schroder Miranda | Sem 11 | Sección: A, TITULACION C -> TITULACION C
    (2023, 1, 180): 'TITULACION',  # Julia Izabelle Lima De Alvoravel | Sem 11 | Sección: A, TITULACION -> TITULACION
    (2023, 1, 509): 'TITULACION C',  # Beatriz Ponce Da Silva | Sem 11 | Sección: A, TITULACION C -> TITULACION C
    (2023, 1, 592): 'B',  # Camila Leite De Souza | Sem 10 | Sección: E -> B
    (2023, 1, 4574): 'A',  # Lhiandra Rossetti Cordeiro | Sem 10 | Sección: G -> A
    (2023, 1, 5442): 'D',  # Estevan Ruiz Pelegrina | Sem 7 | Sección: A, D -> D
    (2023, 1, 7004): 'C',  # Matheus Marques Lopes | Sem 8 | Sección: B -> C
    (2023, 1, 9479): 'C',  # Leonardo Gabriel Nascimento Magalhaes De Oliveira | Sem 8 | Sección: E, G -> C
    (2023, 1, 9990): 'B',  # Anna Luiza Rodrigues Andrade | Sem 10 | Sección: C -> B
    (2023, 1, 10221): 'B',  # Maria Cristina Da Rocha Silva | Sem 10 | Sección: A, D -> B
    (2023, 1, 10235): 'TITULACION B',  # Acacia Regina Miranda Costa | Sem 11 | Sección: A, TITULACION B -> TITULACION B
    (2023, 1, 10313): 'A',  # Aleandro Pereira Silva | Sem 10 | Sección: A, C, D -> A
    (2023, 1, 10423): 'D',  # Ana Julia Da Rosa | Sem 6 | Sección: A -> D
    (2023, 1, 10821): 'A',  # Fabiana Andrieli Quell | Sem 10 | Sección: B, C -> A
    (2023, 1, 10856): 'A',  # Fernanda Neri Santos | Sem 10 | Sección: D, E, F -> A
    (2023, 1, 12120): 'B',  # Cleverson Bahr | Sem 10 | Sección: A, B, D -> B
    (2023, 1, 12121): 'B',  # Gustavo Sauer Silva | Sem 10 | Sección: A, F, G -> B
    (2023, 1, 12617): 'A',  # Silverlany Da Silva Azevedo | Sem 4 | Sección: C -> A
    (2023, 1, 13616): 'TITULACION B',  # Jessica Correa Soares | Sem 11 | Sección: A, TITULACION B -> TITULACION B
    (2023, 1, 20190): 'F',  # Maria Sousa Silva | Sem 1 | Sección: J -> F
    (2023, 2, 6364): 'C',  # Fernanda Dantas Alves Ripoll | Sem 6 | Sección: B, C -> C
    (2023, 2, 8651): 'D',  # Diego Antonio De Jesus Oliveira | Sem 1 | Sección: C -> D
    (2023, 2, 9936): 'C',  # Camille Perni Ferreira Torres | Sem 8 | Sección: E -> C
    (2023, 2, 10423): 'D',  # Ana Julia Da Rosa | Sem 6 | Sección: A -> D
    (2023, 2, 11020): 'A',  # Ellen Marjorye Cunha Oliveira | Sem 10 | Sección: EXAMEN DE CONOCIMIENTO RELEVANTE- E, I -> A
    (2023, 2, 11028): 'A',  # Ruan Flávio Dos Santos Silva | Sem 10 | Sección: A, B, E -> A
    (2023, 2, 11053): 'E',  # Erivan Pereira Veloso | Sem 6 | Sección: D -> E
    (2023, 2, 14796): 'A',  # Claudia Luiza De Campos Maziero | Sem 4 | Sección: F -> A
    (2023, 2, 16801): 'B',  # Yeska Lorrayna Costa De Araujo | Sem 8 | Sección: B, C -> B
    (2024, 1, 6364): 'C',  # Fernanda Dantas Alves Ripoll | Sem 7 | Sección: A -> C
    (2024, 1, 7045): 'C',  # Vanessa Martins Beine | Sem 9 | Sección: E -> C
    (2024, 1, 7476): 'A',  # Robson De Lima Da Silva | Sem 10 | Sección: C, TITULACION A -> A
    (2024, 1, 8504): 'B',  # Vicky Cristina Dos Santos Silva | Sem 4 | Sección: C -> B
    (2024, 1, 9491): 'E',  # Cleisson Oliveira Barbosa | Sem 9 | Sección: D, E -> E
    (2024, 1, 9545): 'E',  # Pamela Cristina Liberi Marcuci | Sem 9 | Sección: B, E -> E
    (2024, 1, 9588): 'C',  # Susana Santos Da Rosa Brum | Sem 5 | Sección: G -> C
    (2024, 1, 10313): 'C',  # Aleandro Pereira Silva | Sem 10 | Sección: A, C, Examen de Conocimiento Relevante - 2024.1 -> C
    (2024, 1, 10544): 'A',  # Emanuella Aguiar Maracaípe Barros | Sem 8 | Sección: A, C -> A
    (2024, 1, 11073): 'C',  # Jeferson Luiz De Jesus Klauck | Sem 9 | Sección: A, D, E -> C
    (2024, 1, 11245): 'B',  # Rosa Mistica Pereira Davalos | Sem 10 | Sección: A, G, TITULACION F -> B
    (2024, 1, 12900): 'B',  # Mayanna Mendes De Andrade | Sem 7 | Sección: C, D -> B
    (2024, 1, 13515): 'A',  # Ana Clara Passos Da Silva | Sem 7 | Sección: G -> A
    (2024, 1, 13702): 'A',  # Beatriz Ayache Rocha | Sem 7 | Sección: E -> A
    (2024, 1, 14504): 'A',  # Maria Eduarda Sousa Silva | Sem 6 | Sección: A, D -> A
    (2024, 1, 15530): 'B',  # Emanuela Marques Lustosa | Sem 5 | Sección: G -> B
    (2024, 1, 15548): 'B',  # Gabriela Capiberibe Da Silva Soares De Menezes | Sem 5 | Sección: G -> B
    (2024, 1, 16979): 'F',  # Fausto Genival Oliveira Da Silva | Sem 3 | Sección: E -> F
    (2024, 1, 18216): 'D',  # Ana Vittoria Santos Lavor | Sem 3 | Sección: C -> D
    (2024, 1, 18449): 'C',  # Davi Lopes De Souza | Sem 3 | Sección: B -> C
    (2024, 1, 20364): 'C',  # Kamila Vieira Teodoro | Sem 2 | Sección: A -> C
    (2024, 1, 20905): 'E',  # Jessica Abdala Diniz Oliveira | Sem 5 | Sección: A, B, D, E -> E
    (2024, 1, 22813): 'L',  # Lemuel Lucas Argentino Costa | Sem 1 | Sección: E, L -> L
    (2024, 2, 5442): 'A',  # Estevan Ruiz Pelegrina | Sem 8 | Sección: B -> A
    (2024, 2, 6667): 'B',  # Henrique Da Silva Ganoza | Sem 8 | Sección: TITULACION C -> B
    (2024, 2, 10313): 'A',  # Aleandro Pereira Silva | Sem 10 | Sección: B, D, Examen Conocimiento Relevante 2024.2 -> A
    (2024, 2, 11538): 'C',  # Marcio Herrera | Sem 8 | Sección: E -> C
    (2024, 2, 14194): 'D',  # Francisco Pedro Da Silva Neto | Sem 5 | Sección: F -> D
    (2024, 2, 17533): 'E',  # Samira Silva Nogueira | Sem 4 | Sección: D -> E
    (2024, 2, 17987): 'B',  # Michelle Araujo Magalhaes | Sem 4 | Sección: G -> B
    (2024, 2, 18599): 'F',  # Gabriela Correia Da Silva | Sem 4 | Sección: D -> F
    (2024, 2, 19116): 'E',  # Kelvin Nathan Santos Da Silva | Sem 2 | Sección: G -> E
    (2024, 2, 20241): 'E',  # Eduardo Rodrigues Santana | Sem 3 | Sección: B -> E
    (2025, 1, 5442): 'B',  # Estevan Ruiz Pelegrina | Sem 8 | Sección: D -> B
    (2025, 1, 9869): 'B',  # Jessika Rocha Da Costa | Sem 10 | Sección: E -> B
    (2025, 1, 10048): 'B',  # Lana Beatriz Carvalho Bispo | Sem 10 | Sección: D -> B
    (2025, 1, 10450): 'B',  # Ezequias Gomes Dos Santos | Sem 9 | Sección: E -> B
    (2025, 1, 11111): 'B',  # Roberta Dias De Azevedo | Sem 9 | Sección: B, EXAMEN CONOCIMIENTO RELEVANTE 2025 - 1, G -> B
    (2025, 1, 12895): 'D',  # Railton Amorim Silva | Sem 9 | Sección: A -> D
    (2025, 1, 13171): 'A',  # Tiago Da Cunha Ferreira | Sem 10 | Sección: B, E -> A
    (2025, 1, 14194): 'B',  # Francisco Pedro Da Silva Neto | Sem 5 | Sección: F -> B
    (2025, 1, 14373): 'B',  # Yan Rocha Camêlo De Castro | Sem 7 | Sección: D -> B
    (2025, 1, 14698): 'C',  # Suely Mayara Barbosa De Almeida | Sem 9 | Sección: B, I -> C
    (2025, 1, 14699): 'C',  # Suellen Nayra Barbosa De Almeida | Sem 9 | Sección: A, I -> C
    (2025, 1, 14755): 'E',  # Carolina Barancelli | Sem 4 | Sección: J -> E
    (2025, 1, 14774): 'C',  # Laryssa Kelly De Oliveira Meireles | Sem 9 | Sección: B -> C
    (2025, 1, 15753): 'C',  # Amanda Leticia De Oliveira Pinto | Sem 10 | Sección: A, C, D, E -> C
    (2025, 1, 15834): 'A',  # Francie De Lourdes Tavares De Oliveira | Sem 2 | Sección: C -> A
    (2025, 1, 18467): 'E',  # Ryan Marone Costa | Sem 4 | Sección: B -> E
    (2025, 1, 19580): 'A',  # Jessica Lima Da Rocha | Sem 3 | Sección: E -> A
    (2025, 1, 22913): 'H',  # Kauã De Souza Fernandes | Sem 2 | Sección: P -> H
    (2025, 1, 25505): 'E',  # Camilla Gabriel Santana | Sem 6 | Sección: A, B -> E
    (2025, 1, 26681): 'O',  # Paullo Victor Ferreira Fidriszewski | Sem 1 | Sección: F, O -> O
    (2025, 1, 27055): 'E',  # Tarciso Oliveira Soares | Sem 4 | Sección: B, E, G -> E
    (2025, 1, 27166): 'D',  # Vinicius Cardoso Polastrino | Sem 1 | Sección: D, L -> D
    (2025, 1, 27460): 'E',  # Giovana De Castro Falchioni | Sem 4 | Sección: B, E, G -> E
    (2025, 1, 28076): 'B',  # Marcielle Da Promocena Dorneles | Sem 4 | Sección: B, C, L -> B
    (2025, 2, 527): 'A',  # Karina Eduarda Amorim | Sem 10 | Sección: D -> A
    (2025, 2, 3150): 'D',  # Ana Rebeka Castro Santos | Sem 6 | Sección: C, D, F -> D
    (2025, 2, 3469): 'B',  # Emanuely De Lima | Sem 10 | Sección: D -> B
    (2025, 2, 6885): 'A',  # Ramom Alberto Geroncio De Almeida | Sem 10 | Sección: A, B -> A
    (2025, 2, 6971): 'C',  # Douglas Vieira Da Silva | Sem 10 | Sección: A -> C
    (2025, 2, 7032): 'C',  # Bruno Finotelli Pires | Sem 10 | Sección: B -> C
    (2025, 2, 7045): 'A',  # Vanessa Martins Beine | Sem 10 | Sección: A, B -> A
    (2025, 2, 7144): 'A',  # Gleyce Sousa De Brito | Sem 12 | Sección: TITULACION K -> A
    (2025, 2, 7538): 'A',  # Elaine Rodrigues Dos Santos | Sem 10 | Sección: A, C -> A
    (2025, 2, 7857): 'A',  # Gabriel Do Nascimento Feliciano | Sem 10 | Sección: A, B, C -> A
    (2025, 2, 8133): 'A',  # Tatiana Machado Campelo | Sem 10 | Sección: A, B, C -> A
    (2025, 2, 8477): 'A',  # Thaine Samara Ferreira Mendes | Sem 10 | Sección: A, C -> A
    (2025, 2, 8489): 'A',  # Paulo Felipe Lazarino | Sem 8 | Sección: B -> A
    (2025, 2, 8512): 'B',  # Ana Beatriz Santana De Oliveira | Sem 10 | Sección: E -> B
    (2025, 2, 8608): 'A',  # Emiliano Marat Ferreira Aquino | Sem 10 | Sección: A, C -> A
    (2025, 2, 8678): 'B',  # Murilo Mesquita De Brito | Sem 10 | Sección: F -> B
    (2025, 2, 8829): 'C',  # Maria Carolina Lemos Da Silva | Sem 10 | Sección: I -> C
    (2025, 2, 9702): 'A',  # Leonardo Arnulfo Stem Vieira Conti | Sem 10 | Sección: A, B, C -> A
    (2025, 2, 10331): 'B',  # Amany Mohamad Mahmud Daghash | Sem 10 | Sección: A -> B
    (2025, 2, 10741): 'B',  # Kerics Henrique Araújo | Sem 10 | Sección: D -> B
    (2025, 2, 11067): 'A',  # Nilton Galvao De Souza Pinto Neto | Sem 10 | Sección: A, B, C -> A
    (2025, 2, 11073): 'C',  # Jeferson Luiz De Jesus Klauck | Sem 10 | Sección: H -> C
    (2025, 2, 11428): 'B',  # Arthur Henrique Loiola Soares | Sem 10 | Sección: C -> B
    (2025, 2, 11441): 'A',  # Evelin Souza Amorim Silva | Sem 10 | Sección: F -> A
    (2025, 2, 11653): 'C',  # Alexandre Ramos Da Silva | Sem 10 | Sección: E -> C
    (2025, 2, 11664): 'C',  # Aniele Fernanda Leite | Sem 10 | Sección: B -> C
    (2025, 2, 12144): 'C',  # Isabella Ribeiro Menezes | Sem 10 | Sección: B -> C
    (2025, 2, 12241): 'G',  # David Avelino Santos Da Silva | Sem 6 | Sección: B, F -> G
    (2025, 2, 13171): 'A',  # Tiago Da Cunha Ferreira | Sem 10 | Sección: E -> A
    (2025, 2, 13364): 'B',  # Tiago Valison Medeiros Peixoto | Sem 10 | Sección: E -> B
    (2025, 2, 13685): 'C',  # Hairam Saskia De Sousa Silva | Sem 10 | Sección: E -> C
    (2025, 2, 13702): 'A',  # Beatriz Ayache Rocha | Sem 9 | Sección: F -> A
    (2025, 2, 14011): 'A',  # Aline Naiana Martins Dos Santos | Sem 10 | Sección: C -> A
    (2025, 2, 14614): 'D',  # Nayara Rebouças Da Silva | Sem 10 | Sección: C, E, I -> D
    (2025, 2, 14698): 'C',  # Suely Mayara Barbosa De Almeida | Sem 9 | Sección: B, I -> C
    (2025, 2, 14699): 'C',  # Suellen Nayra Barbosa De Almeida | Sem 9 | Sección: I -> C
    (2025, 2, 14774): 'C',  # Laryssa Kelly De Oliveira Meireles | Sem 9 | Sección: B -> C
    (2025, 2, 14775): 'C',  # Gabriel Nadson Viana Felipin | Sem 9 | Sección: F -> C
    (2025, 2, 14920): 'A',  # Rafael Caldas Trindade | Sem 9 | Sección: B -> A
    (2025, 2, 15349): 'A',  # Gabrielly Priscila Araujo De Jesus | Sem 9 | Sección: C -> A
    (2025, 2, 17444): 'G',  # Mayara Marins Rodrigues | Sem 3 | Sección: B -> G
    (2025, 2, 17833): 'A',  # William Bandeira | Sem 4 | Sección: B, K -> A
    (2025, 2, 20137): 'E',  # Brian Christopher Santos Barbosa | Sem 4 | Sección: M -> E
    (2025, 2, 20780): 'D',  # Nadyla Eduarda Alves Coutinho | Sem 4 | Sección: G, I, K -> D
    (2025, 2, 20899): 'G',  # Lytssa Hellen Dos Santos Sena | Sem 4 | Sección: C, F -> G
    (2025, 2, 21111): 'A',  # Daise Ecks Scongiski | Sem 4 | Sección: C -> A
    (2025, 2, 21170): 'E',  # Karine Almeida Cordeiro | Sem 4 | Sección: J, L -> E
    (2025, 2, 21225): 'B',  # Hélio Antonio Teixeira Maia De Albuquerque | Sem 3 | Sección: C -> B
    (2025, 2, 23407): 'A',  # Noemy Cristina De Araujo Santana | Sem 3 | Sección: G -> A
    (2025, 2, 24765): 'L',  # Lucas Kaua Macedo Aparecido | Sem 2 | Sección: E -> L
    (2025, 2, 26442): 'C',  # Kathellin Moreira De Matos Ferreira | Sem 1 | Sección: H -> C
    (2025, 2, 26568): 'I',  # Jonatha Nicacio Da Conceicao | Sem 1 | Sección: F -> I
    (2025, 2, 26767): 'A',  # Júlia Zago Sales | Sem 2 | Sección: A, J -> A
    (2025, 2, 28777): 'J',  # Thiago Henrique Sampaio | Sem 4 | Sección: E, J -> J
    (2025, 2, 29177): 'B',  # Gabriela Carloni Camargo | Sem 5 | Sección: B, D, E, L -> B
    (2026, 1, 5832): 'A',  # Idnamar Santos Moreira | Sem 10 | Sección: D -> A
    (2026, 1, 6939): 'B',  # Lucas Rodrigues Braga | Sem 10 | Sección: C -> B
    (2026, 1, 9224): 'B',  # Elton Jhon Lopes Do Nascimento | Sem 10 | Sección: D -> B
    (2026, 1, 9692): 'A',  # Hillary Chrystine Da Silva Bomfim | Sem 6 | Sección: B -> A
    (2026, 1, 11286): 'N',  # Rodrigo Gomide Gonzaga | Sem 3 | Sección: E -> N
    (2026, 1, 11807): 'F',  # Cledson Vieira Do Nascimento | Sem 3 | Sección: I -> F
    (2026, 1, 12165): 'C',  # Bruna Resende Teixeira | Sem 10 | Sección: B, E -> C
    (2026, 1, 12619): 'B',  # Leticia Botter Bernardi | Sem 10 | Sección: D -> B
    (2026, 1, 12797): 'C',  # Andre Magalhaes Do Nascimento | Sem 10 | Sección: A -> C
    (2026, 1, 12858): 'B',  # Hikaro Novo Ardaya | Sem 10 | Sección: C -> B
    (2026, 1, 14293): 'C',  # Mario Sergio Laurenti | Sem 10 | Sección: E -> C
    (2026, 1, 14498): 'A',  # Joao Lucas Salles Da Silva | Sem 10 | Sección: E -> A
    (2026, 1, 14963): 'C',  # Rhuan Ricardo Possatto | Sem 10 | Sección: A -> C
    (2026, 1, 15753): 'C',  # Amanda Leticia De Oliveira Pinto | Sem 10 | Sección: H -> C
    (2026, 1, 16160): 'B',  # Gicely Adriane Cruz Pires | Sem 4 | Sección: C -> B
    (2026, 1, 16453): 'D',  # Alexandre Godo Dos Santos | Sem 7 | Sección: C, H -> D
    (2026, 1, 17126): 'B',  # Anny Christina Morel Gomes | Sem 6 | Sección: C, D -> B
    (2026, 1, 19934): 'D',  # Bianca Oliveira Araujo | Sem 5 | Sección: A, D -> D
    (2026, 1, 20882): 'B',  # Micheli De Souza Brandao | Sem 5 | Sección: A -> B
    (2026, 1, 21825): 'C',  # Lucas Mortene De Oliveira | Sem 4 | Sección: A, H -> C
    (2026, 1, 22288): 'A',  # Erika Fabiana De Jesus Caballero | Sem 4 | Sección: N -> A
    (2026, 1, 22314): 'F',  # Anna Julia Lima Sousa | Sem 5 | Sección: D, G -> F
    (2026, 1, 23711): 'G',  # Mayara Cristina Ferreira Cabloco | Sem 3 | Sección: B, F -> G
    (2026, 1, 23798): 'A',  # Diogo Ultramari Da Costa | Sem 6 | Sección: F, H -> A
    (2026, 1, 23922): 'C',  # Kamilly Souza D´Angelis Rocha | Sem 4 | Sección: A, F, K -> C
    (2026, 1, 24378): 'B',  # Sandrine Monteiro Dos Santos | Sem 3 | Sección: C -> B
    (2026, 1, 24798): 'H',  # Gabriel Costa Fagundes Parra Gonçales | Sem 3 | Sección: A, H -> H
    (2026, 1, 27233): 'A',  # Vinícius Martins Plácido | Sem 2 | Sección: G, I -> A
    # 2022/2 Semestre 8: reducir Sección B (103 -> 100) pasando 3 alumnos a Sección C (86 -> 89)
    (2022, 2, 13815): 'C',  # Pedro Henrique Pelegati Batista | Sem 8 | Sección: B -> C
    (2022, 2, 13819): 'C',  # Sandy Eduarda Oliveira Reis | Sem 8 | Sección: B -> C
    (2022, 2, 15600): 'C',  # Kyziz Alzira Gouveia De Paiva | Sem 8 | Sección: B -> C
}

# ─────────────────────────────────────────────────────────────────────────────
# 3. ALUMNOS DE 2022/2 SEMESTRE 8 REASIGNADOS DE B -> C (COMPARTIDO CON ASISTENCIAS V2)
# ─────────────────────────────────────────────────────────────────────────────
IDS_MOVER_2022_2_SEM8_B_A_C = {
    13815,  # Pedro Henrique Pelegati Batista | Sem 8 | Sección: B -> C
    13819,  # Sandy Eduarda Oliveira Reis | Sem 8 | Sección: B -> C
    15600,  # Kyziz Alzira Gouveia De Paiva | Sem 8 | Sección: B -> C
}

# ─────────────────────────────────────────────────────────────────────────────
# 4. REGLAS DE UNIFICACIÓN Y RENOMBRAMIENTO DE SECCIÓN DE PERIODO (V2)
# Clave: (anho, periodo, semestre_alumno, seccion_origen) -> seccion_destino
# Se aplican en una sola pasada simultánea (sin encadenamiento) preservando notas y ofertas.
# ─────────────────────────────────────────────────────────────────────────────
REGLAS_SECCION_PERIODO_V2 = {
    # 2022/1
    (2022, 1, 1, 'L'): 'J - Tarde',
    (2022, 1, 1, 'PJC'): 'J - Tarde',
    (2022, 1, 2, 'G'): 'F - Turno tarde',
    (2022, 1, 2, 'H'): 'F - Turno tarde',
    (2022, 1, 2, 'I'): 'F - Turno tarde',
    (2022, 1, 4, 'E'): 'B',
    (2022, 1, 4, 'F'): 'B',
    (2022, 1, 6, 'D'): 'D- INTEGRAL',
    (2022, 1, 7, 'E- integral DESACTIVAR'): 'E',
    (2022, 1, 8, 'B - INTEGRAL DESACT'): 'C',
    (2022, 1, 8, 'D'): 'C',
    (2022, 1, 10, 'B'): 'A',
    # 2022/2
    (2022, 2, 2, 'J'): 'J - Tarde',
    (2022, 2, 3, 'G'): 'E',
    (2022, 2, 4, 'H'): 'H - Vespertino',
    (2022, 2, 6, 'G'): 'G- INTEGRAL',
    (2022, 2, 7, 'D'): 'D- INTEGRAL',
    (2022, 2, 8, 'E'): 'D',
    # 2025/1 Semestre 6 (corrimiento simultáneo: C->B, D->C, E->D, vieja B->D)
    (2025, 1, 6, 'B'): 'D',
    (2025, 1, 6, 'C'): 'B',
    (2025, 1, 6, 'D'): 'C',
    (2025, 1, 6, 'E'): 'D',
    # 2025/2 Semestre 12 (unificar A dentro de TITULACION A)
    (2025, 2, 12, 'A'): 'TITULACION A',
}

# ─────────────────────────────────────────────────────────────────────────────
# 5. RENOMBRAMIENTOS EQUIVALENTES DE SECCIÓN EN ASISTENCIAS V2
# Clave: (anho, periodo_anual, semestre_asignatura, seccion_origen) -> seccion_destino
# ─────────────────────────────────────────────────────────────────────────────
RENOMBRAMIENTOS_SECCION_ASISTENCIAS_V2 = {
    (2019, 1, 1, 'E- integral DESACTIVAR'): 'D',
    (2022, 1, 7, 'E- integral DESACTIVAR'): 'E',
    (2022, 1, 8, 'B - INTEGRAL DESACT'): 'C',
    (2025, 1, 6, 'C'): 'B',
    (2025, 1, 6, 'D'): 'C',
    (2025, 1, 6, 'E'): 'D',
}

# ─────────────────────────────────────────────────────────────────────────────
# 6. SEMESTRES OFICIALES HISTÓRICOS (9 CASOS PUNTUALES)
# Clave: (ano_periodo_letivo, periodo_anual_periodo_letivo, usuarios_id) -> semestre_alumno oficial
# ─────────────────────────────────────────────────────────────────────────────
SEMESTRES_OFICIALES_V2 = {
    (2018, 2, 304): 1,   # Gabriela Lissa De Paula | Sección: C | Semestre: 2 -> 1
    (2019, 1, 6): 1,     # Fabricio Aramoni | Sección: A | Semestre: 2 -> 1
    (2019, 1, 260): 1,   # Fabricio Soares Da Silva Lessa | Sección: A | Semestre: 2 -> 1
    (2019, 1, 365): 1,   # Carlos Eduardo Pacheco Ferreira De Souza Bitencourt | Sección: B | Semestre: 2 -> 1
    (2019, 1, 571): 1,   # Amanda Diba | Sección: B | Semestre: 2 -> 1
    (2019, 1, 609): 1,   # Alexssandra Guimaraes Gomes | Sección: C | Semestre: 2 -> 1
    (2019, 1, 673): 2,   # Andre Luiz Santos | Sección: C | Semestre: 3 -> 2
    (2019, 1, 4164): 2,  # Diego Ualace Feitoza Barros | Sección: B | Semestre: 3 -> 2
    (2020, 1, 8578): 2,  # Paola Cristina Godoy Ribeiro | Sección: A | Semestre: 1 -> 2
}
