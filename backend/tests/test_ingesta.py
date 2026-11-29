
from datetime import date

import pytest

from app.services.ingesta import (
    COLUMNAS,
    extraer_filas,
    leer_excel
)


def planilla_ejemplo():
    return [
        list(COLUMNAS),
        [
            "AOS",
            "Taller A",
            "Tutor A",
            "Todas las Facultades",
            "Descripción",
            39,
            date(2026, 9, 23),
            "Miércoles",
            "11:25 a 12:45",
            "",
            "Sala 12",
            "Vigente",
            "-",
            "No",
            "Ok"
        ]
    ]


def test_extraer_fila():

    registros = extraer_filas(planilla_ejemplo())

    assert len(registros) == 1
    assert registros[0]["fila"] == 2

    datos = registros[0]["datos"]

    assert datos["nombre"] == "Taller A"
    assert datos["fecha"] == date(2026, 9, 23)
    assert datos["horario"] == "11:25 a 12:45"
    assert datos["total_participantes"] == "-"


def test_filas_vacias_e_incompletas():

    filas = planilla_ejemplo()

    filas.extend([
        [None, "  "],
        ["AOS", ""]
    ])

    registros = extraer_filas(filas)

    assert [r["fila"] for r in registros] == [2, 4]
    assert registros[1]["datos"]["nombre"] == ""
    assert registros[1]["datos"]["sala"] is None


def test_columna_faltante():

    filas = planilla_ejemplo()
    filas[0].pop()

    with pytest.raises(
        ValueError,
        match="Columnas faltantes"
    ):
        extraer_filas(filas)


def test_columna_duplicada():

    filas = planilla_ejemplo()
    filas[0].append("  ÁREA  ")

    with pytest.raises(
        ValueError,
        match="Columna duplicada"
    ):
        extraer_filas(filas)


def test_columnas_reordenadas():

    filas = planilla_ejemplo()

    for fila in filas:
        fila[0], fila[1] = fila[1], fila[0]

    registros = extraer_filas(filas)

    assert registros[0]["datos"]["nombre"] == "Taller A"


def test_archivo_inexistente(tmp_path):

    with pytest.raises(FileNotFoundError):
        leer_excel(
            tmp_path / "no_existe.xlsx",
            "Talleres"
        )


def test_anotaciones_importables():
    from typing import get_type_hints
    from pathlib import Path
    from app.services.ingesta import FilaExcel

    tipos = get_type_hints(leer_excel)
    assert tipos['ruta'] == str | Path
    assert tipos['return'] == list[FilaExcel]


def test_encabezado_unicode_y_desplazado():
    import unicodedata

    filas = planilla_ejemplo()
    filas[0] = [unicodedata.normalize('NFD', h) for h in filas[0]]
    filas = [['Cartelera semana 39'], [], *filas]

    registros = extraer_filas(filas)
    assert registros[0]['fila'] == 4
    assert registros[0]['datos']['area'] == 'AOS'


def test_columnas_auxiliares_y_notas():
    filas = planilla_ejemplo()
    filas[0].extend(['Nota interna', ''])
    filas[1].extend(['Revisar', 'Otro comentario'])
    filas.append([None] * 15 + ['Solo una nota'])
    incidencias = []

    registros = extraer_filas(filas, incidencias=incidencias)
    assert len(registros) == 1
    assert registros[0]['datos']['nombre'] == 'Taller A'
    assert len(incidencias) == 3
    assert 'Columna auxiliar' in incidencias[0]
    assert 'Fila 2' in incidencias[1]
    assert 'Fila 3' in incidencias[2]


def test_advertencia_sin_colector():
    from app.services.ingesta import AdvertenciaIngesta

    filas = planilla_ejemplo()
    filas[0].append('Apoyo')
    with pytest.warns(AdvertenciaIngesta, match='Columna auxiliar'):
        assert len(extraer_filas(filas)) == 1


def test_acumular_errores_estructura():
    filas = planilla_ejemplo()
    filas[0][-1] = 'Área'
    with pytest.raises(ValueError) as error:
        extraer_filas(filas)
    assert 'Columna duplicada' in str(error.value)
    assert 'Columnas faltantes' in str(error.value)


@pytest.mark.parametrize('valor,esperado', [
    (None, True), ('  ', True), (' - ', True),
    (0, False), (False, False), ('No', False)
])
def test_celda_vacia(valor, esperado):
    from app.services.ingesta import es_celda_vacia
    assert es_celda_vacia(valor) is esperado


def test_fila_con_guion_se_conserva():
    filas = planilla_ejemplo()
    filas.append(['-'])
    registros = extraer_filas(filas)
    assert registros[-1]['fila'] == 3
    assert registros[-1]['datos']['area'] == '-'


def objeto_sheets(numero=7):
    encabezados, datos = planilla_ejemplo()
    objeto = dict(zip(encabezados, datos))
    objeto['Fecha'] = '23/09/2026'
    objeto['Semana'] = '39'
    objeto['row_number'] = numero
    return objeto


def test_sheets_con_filas_reales():
    from app.services.ingesta import extraer_filas_sheets

    primero = objeto_sheets(7)
    segundo = objeto_sheets(12)
    del segundo['Observaciones']
    registros = extraer_filas_sheets([primero, segundo])
    assert [r['fila'] for r in registros] == [7, 12]
    assert registros[0]['datos']['fecha'] == '23/09/2026'
    assert registros[0]['datos']['semana'] == '39'
    assert registros[1]['datos']['observaciones'] is None


@pytest.mark.parametrize('numero', [None, True, '7', 0])
def test_sheets_numero_invalido(numero):
    from app.services.ingesta import extraer_filas_sheets
    with pytest.raises(ValueError, match='row_number'):
        extraer_filas_sheets([objeto_sheets(numero)])


def test_sheets_fila_duplicada():
    from app.services.ingesta import extraer_filas_sheets
    with pytest.raises(ValueError, match='row_number duplicado'):
        extraer_filas_sheets([objeto_sheets(), objeto_sheets()])


def test_sheets_columna_faltante():
    from app.services.ingesta import extraer_filas_sheets
    objeto = objeto_sheets()
    del objeto['Área']
    with pytest.raises(ValueError, match='Columnas faltantes'):
        extraer_filas_sheets([objeto])


def test_sheets_vacio():
    from app.services.ingesta import extraer_filas_sheets
    assert extraer_filas_sheets([]) == []
