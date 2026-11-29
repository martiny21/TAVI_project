
from datetime import date, datetime, time

import pytest

from app.services.normalizacion import (
    normalizar_fila,
    normalizar_filas
)


def fila_ejemplo():
    return {
        "fila": 2,
        "datos": {
            "area": "AOS",
            "nombre": "Taller A",
            "tutor": "Tutor A",
            "destinatarios": "Todas las Facultades",
            "descripcion": "Descripción",
            "semana": 39.0,
            "fecha": datetime(2026, 9, 23),
            "dia": "Miércoles",
            "horario": "11:25 a 12:45",
            "observaciones": "  ",
            "sala": "Sala 12",
            "estado": "  Vigente  ",
            "total_participantes": "-",
            "ingresado_permanencia": "No",
            "revision_linktree": "Ok"
        }
    }


def test_normalizar_fila():

    fila = fila_ejemplo()
    original = fila["datos"].copy()

    taller = normalizar_fila(fila)

    assert taller.fecha == date(2026, 9, 23)
    assert taller.hora_inicio == time(11, 25)
    assert taller.hora_fin == time(12, 45)
    assert taller.semana == 39
    assert taller.total_participantes is None
    assert taller.ingresado_permanencia is False
    assert taller.observaciones is None
    assert taller.estado == "Vigente"

    assert fila["datos"] == original


@pytest.mark.parametrize("fecha", [
    date(2026, 9, 23),
    "2026-09-23",
    "23/09/2026"
])
def test_formatos_fecha(fecha):

    fila = fila_ejemplo()
    fila["datos"]["fecha"] = fecha

    assert normalizar_fila(fila).fecha == date(2026, 9, 23)


def test_cero_y_si():

    fila = fila_ejemplo()
    fila["datos"]["total_participantes"] = 0
    fila["datos"]["ingresado_permanencia"] = " SÍ "

    taller = normalizar_fila(fila)

    assert taller.total_participantes == 0
    assert taller.ingresado_permanencia is True


@pytest.mark.parametrize("campo,valor,mensaje", [
    ("horario", "25:00 a 26:00", "horario"),
    ("horario", "15:00 a 14:00", "hora de término"),
    ("fecha", "31/02/2026", "fecha"),
    ("semana", 39.5, "semana"),
    ("total_participantes", -1, "total_participantes"),
    ("ingresado_permanencia", "Quizás", "ingresado_permanencia"),
    ("nombre", "  ", "nombre")
])
def test_fila_invalida(campo, valor, mensaje):

    fila = fila_ejemplo()
    fila["datos"][campo] = valor

    resultado = normalizar_filas([fila])

    assert resultado["talleres"] == []
    assert resultado["errores"][0]["fila"] == 2
    assert resultado["errores"][0]["datos"][campo] == valor
    assert mensaje in resultado["errores"][0]["errores"][0]


def test_lote_mixto():

    valida = fila_ejemplo()

    invalida = fila_ejemplo()
    invalida["fila"] = 3
    invalida["datos"]["horario"] = "desconocido"

    resultado = normalizar_filas([invalida, valida])

    assert [r["fila"] for r in resultado["talleres"]] == [2]
    assert [r["fila"] for r in resultado["errores"]] == [3]


def test_lote_vacio():

    assert normalizar_filas([]) == {
        "talleres": [],
        "errores": []
    }


# Pruebas de regresión de la revisión del PR.
def test_errores_simultaneos_conversion_y_pydantic():
    fila = fila_ejemplo()
    fila["datos"].update({
        "horario": "25:00 a 26:00", "fecha": "31/02/2026",
        "semana": -5, "tutor": "-", "total_participantes": -2,
        "ingresado_permanencia": "Quizás",
    })
    original = fila["datos"].copy()
    resultado = normalizar_filas([fila])
    assert resultado["talleres"] == []
    error = resultado["errores"][0]
    assert error["fila"] == 2 and error["datos"] == original
    assert fila["datos"] == original
    assert {m.split(":", 1)[0] for m in error["errores"]} == {
        "horario", "fecha", "semana", "tutor", "total_participantes",
        "ingresado_permanencia",
    }
    assert len(error["errores"]) == 6


def test_horario_invertido_y_otros_errores():
    fila = fila_ejemplo()
    fila["datos"].update(horario="15:00 a 14:00", fecha="mal", semana=-2)
    errores = normalizar_filas([fila])["errores"][0]["errores"]
    assert any("hora de término" in m for m in errores)
    assert any(m.startswith("fecha:") for m in errores)
    assert any(m.startswith("semana:") for m in errores)
    assert len(errores) == 3


def test_error_campo_opcional_no_se_oculta_con_default():
    fila = fila_ejemplo()
    fila["datos"]["sala"] = 123
    resultado = normalizar_filas([fila])
    assert not resultado["talleres"]
    assert resultado["errores"][0]["errores"] == ["sala: se esperaba un texto"]


@pytest.mark.parametrize("vacio", [None, "", "   ", " - "])
def test_vacios_opcionales_uniformes(vacio):
    fila = fila_ejemplo()
    campos = ("observaciones", "sala", "estado", "total_participantes",
              "ingresado_permanencia", "revision_linktree")
    fila["datos"].update(dict.fromkeys(campos, vacio))
    taller = normalizar_fila(fila)
    assert all(getattr(taller, campo) is None for campo in campos)


@pytest.mark.parametrize("campo", ["area", "nombre", "tutor", "destinatarios", "descripcion", "dia"])
def test_guion_en_campo_obligatorio(campo):
    fila = fila_ejemplo()
    fila["datos"][campo] = "-"
    resultado = normalizar_filas([fila])
    assert not resultado["talleres"]
    assert resultado["errores"][0]["errores"][0].startswith(campo + ":")


@pytest.mark.parametrize("dia", ["Mié", " MIERCOLES ", "mie\u0301.", "MIÉRCOLES."])
def test_dia_canonico(dia):
    fila = fila_ejemplo()
    fila["datos"]["dia"] = dia
    assert normalizar_fila(fila).dia == "Miércoles"


def test_dia_desconocido_no_se_inventa():
    fila = fila_ejemplo()
    fila["datos"]["dia"] = "Otro día"
    assert normalizar_filas([fila])["errores"][0]["errores"][0].startswith("dia:")


@pytest.mark.parametrize("entrada,esperado", [
    ("Suspendido.", "Suspendido"), (" SUSPENDIDA ", "Suspendido"),
    (" cancelada. ", "Cancelado"), ("VIGENTE", "Vigente"),
    ("Reprogramado", "Reprogramado"),
])
def test_estado_canonico(entrada, esperado):
    fila = fila_ejemplo()
    fila["datos"]["estado"] = entrada
    assert normalizar_fila(fila).estado == esperado


@pytest.mark.parametrize("fecha", ["23-09-2026", "23/09/26", "23-09-26"])
def test_fechas_adicionales(fecha):
    fila = fila_ejemplo()
    fila["datos"]["fecha"] = fecha
    assert normalizar_fila(fila).fecha == date(2026, 9, 23)


@pytest.mark.parametrize("horario", ["11.25 a 12.45", "11:25 hrs — 12:45 hrs", "11:25h–12:45 h"])
def test_horarios_adicionales(horario):
    fila = fila_ejemplo()
    fila["datos"]["horario"] = horario
    taller = normalizar_fila(fila)
    assert (taller.hora_inicio, taller.hora_fin) == (time(11, 25), time(12, 45))


@pytest.mark.parametrize("horario", ["11:25 hrs", "11:25 a 12:60", "11:25 a 12:45 texto"])
def test_horarios_incompletos_o_invalidos(horario):
    fila = fila_ejemplo()
    fila["datos"]["horario"] = horario
    assert not normalizar_filas([fila])["talleres"]


@pytest.mark.parametrize("tipo", [int, float, str])
def test_serial_sheets_solo_con_opcion_explicita(tipo):
    fila = fila_ejemplo()
    serial = (date(2026, 9, 23) - date(1899, 12, 30)).days
    fila["datos"]["fecha"] = tipo(serial)
    assert not normalizar_filas([fila])["talleres"]
    resultado = normalizar_filas([fila], fecha_serial_sheets=True)
    assert resultado["errores"] == []
    assert resultado["talleres"][0]["taller"].fecha == date(2026, 9, 23)


@pytest.mark.parametrize("valor", [True, -1, 45000.5, "31/02/2026", 10**20])
def test_serial_sheets_invalido(valor):
    fila = fila_ejemplo()
    fila["datos"]["fecha"] = valor
    assert not normalizar_filas([fila], fecha_serial_sheets=True)["talleres"]


@pytest.mark.parametrize("valor", ["39.0", "39,0", "39"])
def test_enteros_formateados(valor):
    fila = fila_ejemplo()
    fila["datos"]["semana"] = valor
    assert normalizar_fila(fila).semana == 39


@pytest.mark.parametrize("valor", ["1.000", "1,000", "12.5", True])
def test_no_interpretar_enteros_ambiguos(valor):
    fila = fila_ejemplo()
    fila["datos"]["total_participantes"] = valor
    assert not normalizar_filas([fila])["talleres"]


def test_semana_negativa_rechazada():
    fila = fila_ejemplo()
    fila["datos"]["semana"] = -3
    assert normalizar_filas([fila])["errores"][0]["errores"][0].startswith("semana:")


def test_textos_normalizados_sin_perder_descripcion():
    fila = fila_ejemplo()
    fila["datos"].update(tutor="  Jose\u0301   Pérez ", descripcion="  Línea 1\nLínea 2  ")
    taller = normalizar_fila(fila)
    assert taller.tutor == "José Pérez"
    assert taller.descripcion == "Línea 1\nLínea 2"


def test_pipeline_desde_sheets():
    from app.services.ingesta import COLUMNAS, extraer_filas_sheets
    from app.services.validacion import validar_talleres

    datos = fila_ejemplo()["datos"]
    datos.update(fecha="23/09/2026", semana="39", dia="Mié", estado="VIGENTE")
    objeto = {encabezado: datos[campo] for encabezado, campo in COLUMNAS.items()}
    objeto["row_number"] = 7
    registros = extraer_filas_sheets([objeto])
    resultado = validar_talleres(normalizar_filas(registros))
    assert resultado["sin_errores_bloqueantes"]
    assert resultado["alertas"] == []
    assert resultado["talleres"][0]["fila"] == 7
