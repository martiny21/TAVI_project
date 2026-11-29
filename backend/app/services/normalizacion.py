import re
import unicodedata
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import TypedDict

from pydantic import ValidationError

from app.schemas.taller import Taller
from app.services.ingesta import FilaExcel, es_celda_vacia


class TallerNormalizado(TypedDict):
    fila: int
    taller: Taller


class FilaConError(TypedDict):
    fila: int
    datos: dict[str, object]
    errores: list[str]


class ResultadoNormalizacion(TypedDict):
    talleres: list[TallerNormalizado]
    errores: list[FilaConError]


class ErrorNormalizacion(ValueError):
    """Agrupa errores independientes de una fila."""

    def __init__(self, errores: list[str]):
        self.errores = errores.copy()
        super().__init__("; ".join(self.errores))


# Solo se usan estas equivalencias para campos de vocabulario controlado.
DIAS_CANONICOS = {
    "lunes": "Lunes", "lun": "Lunes",
    "martes": "Martes", "mar": "Martes",
    "miercoles": "Miércoles", "mie": "Miércoles", "mier": "Miércoles",
    "jueves": "Jueves", "jue": "Jueves",
    "viernes": "Viernes", "vie": "Viernes",
    "sabado": "Sábado", "sab": "Sábado",
    "domingo": "Domingo", "dom": "Domingo",
}

ESTADOS_CANONICOS = {
    "vigente": "Vigente",
    "suspendido": "Suspendido",
    "suspendida": "Suspendido",
    "cancelado": "Cancelado",
    "cancelada": "Cancelado",
}


def clave_vocabulario(texto: str) -> str:
    """Clave sin tildes, mayúsculas ni punto final para días y estados."""
    texto = " ".join(texto.split()).casefold().rstrip(".").strip()
    return "".join(
        c for c in unicodedata.normalize("NFD", texto)
        if not unicodedata.combining(c)
    )


def normalizar_fecha(
    valor: object, *, fecha_serial_sheets: bool = False
) -> date:
    if isinstance(valor, datetime):
        if valor.time() != time(0, 0) or valor.tzinfo is not None:
            raise ValueError(
                "fecha: se esperaba una fecha sin hora ni zona horaria"
            )
        return valor.date()

    if isinstance(valor, date):
        return valor

    if isinstance(valor, str):
        texto = valor.strip()
        for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(texto, formato).date()
            except ValueError:
                continue

        # Convención explícita para este proyecto: años de dos cifras
        # se interpretan en el intervalo 2000-2099.
        corta = re.fullmatch(r"([0-9]{1,2})([/\-])([0-9]{1,2})\2([0-9]{2})", texto)
        if corta:
            dia, _, mes, anio = corta.groups()
            try:
                return date(2000 + int(anio), int(mes), int(dia))
            except ValueError as error:
                raise ValueError("fecha: formato o valor inválido") from error

    # Solo cuando el llamador confirma que la fuente usa seriales de Sheets.
    if fecha_serial_sheets:
        try:
            dias = normalizar_entero(valor, "fecha")
            if dias < 0:
                raise ValueError("serial negativo")
            return date(1899, 12, 30) + timedelta(days=dias)
        except (ValueError, OverflowError) as error:
            raise ValueError("fecha: formato o serial de Sheets inválido") from error

    raise ValueError("fecha: formato o valor inválido")


def normalizar_horario(valor: object) -> tuple[time, time]:
    if not isinstance(valor, str):
        raise ValueError("horario: se esperaba un texto")

    hora = r"([0-9]{1,2})[:.]([0-9]{2})(?:\s*(?:h|hrs?\.?|horas?))?"
    patron = hora + r"\s*(?:a|-|–|—)\s*" + hora
    coincidencia = re.fullmatch(patron, valor.strip(), flags=re.IGNORECASE)

    if coincidencia is None:
        raise ValueError("horario: formato inválido")

    hi, mi, hf, mf = map(int, coincidencia.groups())
    try:
        return time(hi, mi), time(hf, mf)
    except ValueError as error:
        raise ValueError("horario: horas o minutos fuera de rango") from error


def normalizar_entero(valor: object, campo: str) -> int:
    if isinstance(valor, bool):
        raise ValueError(f"{campo}: no se acepta un booleano")
    if isinstance(valor, int):
        return valor
    if isinstance(valor, float) and valor.is_integer():
        return int(valor)
    if isinstance(valor, str):
        texto = valor.strip()
        # Admite texto entero o un único cero decimal. No interpreta
        # separadores de miles ambiguos (por ejemplo, "1.000").
        coincidencia = re.fullmatch(r"([+-]?[0-9]+)(?:[.,]0)?", texto)
        if coincidencia:
            try:
                return int(coincidencia.group(1))
            except ValueError as error:
                raise ValueError(f"{campo}: entero fuera de formato") from error
    raise ValueError(f"{campo}: se esperaba un número entero")


def normalizar_participantes(valor: object) -> int | None:
    if es_celda_vacia(valor):
        return None
    return normalizar_entero(valor, "total_participantes")


def normalizar_permanencia(valor: object) -> bool | None:
    if es_celda_vacia(valor):
        return None
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, str):
        texto = unicodedata.normalize("NFC", valor.strip()).casefold()
        if texto in ("sí", "si"):
            return True
        if texto == "no":
            return False
    raise ValueError("ingresado_permanencia: se esperaba Sí o No")


def normalizar_texto_opcional(
    valor: object, campo: str, *, colapsar_espacios: bool = False
) -> str | None:
    if es_celda_vacia(valor):
        return None
    if not isinstance(valor, str):
        raise ValueError(f"{campo}: se esperaba un texto")
    texto = unicodedata.normalize("NFC", valor.strip())
    if colapsar_espacios:
        texto = " ".join(texto.split())
    return texto


def normalizar_texto_obligatorio(
    valor: object, campo: str, *, colapsar_espacios: bool = True
) -> str:
    texto = normalizar_texto_opcional(
        valor, campo, colapsar_espacios=colapsar_espacios
    )
    if texto is None:
        raise ValueError(f"{campo}: campo obligatorio sin información")
    return texto


def normalizar_dia(valor: object) -> str:
    texto = normalizar_texto_obligatorio(valor, "dia")
    canonico = DIAS_CANONICOS.get(clave_vocabulario(texto))
    if canonico is None:
        raise ValueError(f"dia: valor no reconocido: {texto}")
    return canonico


def normalizar_estado(valor: object) -> str | None:
    texto = normalizar_texto_opcional(valor, "estado", colapsar_espacios=True)
    if texto is None:
        return None
    # Los estados desconocidos se conservan para revisión de negocio.
    # No se infiere que un estado desconocido esté vigente o suspendido.
    return ESTADOS_CANONICOS.get(clave_vocabulario(texto), texto)


def mensajes_pydantic(error: ValidationError) -> list[str]:
    return [
        f"{'.'.join(map(str, e['loc'])) or 'taller'}: {e['msg']}"
        for e in error.errors()
    ]


def normalizar_fila(
    registro: FilaExcel, *, fecha_serial_sheets: bool = False
) -> Taller:
    datos = registro["datos"].copy()
    errores: list[str] = []
    fallidos: set[str] = set()

    # Horario es especial: una columna produce dos atributos del esquema.
    horario = datos.pop("horario", None)
    try:
        datos["hora_inicio"], datos["hora_fin"] = normalizar_horario(horario)
    except ValueError as error:
        errores.append(str(error))
        fallidos.update(("hora_inicio", "hora_fin"))
        datos.pop("hora_inicio", None)
        datos.pop("hora_fin", None)

    # Cada conversión se ejecuta independientemente de las demás.
    conversiones: dict[str, Callable[[object], object]] = {
        "fecha": lambda v: normalizar_fecha(v, fecha_serial_sheets=fecha_serial_sheets),
        "semana": lambda v: normalizar_entero(v, "semana"),
        "total_participantes": normalizar_participantes,
        "ingresado_permanencia": normalizar_permanencia,
        "dia": normalizar_dia,
        "estado": normalizar_estado,
    }
    for campo in ("area", "nombre", "tutor", "destinatarios", "descripcion"):
        conversiones[campo] = lambda v, c=campo: normalizar_texto_obligatorio(
            v, c, colapsar_espacios=c != "descripcion"
        )
    for campo in ("observaciones", "sala", "revision_linktree"):
        conversiones[campo] = lambda v, c=campo: normalizar_texto_opcional(
            v, c, colapsar_espacios=c != "observaciones"
        )

    for campo, convertir in conversiones.items():
        try:
            datos[campo] = convertir(datos.get(campo))
        except ValueError as error:
            errores.append(str(error))
            fallidos.add(campo)
            datos.pop(campo, None)

    # Pydantic sigue siendo la autoridad para restricciones estructurales.
    # Si no hubo errores de conversión, se conserva el ValidationError original.
    if not errores:
        return Taller.model_validate(datos)

    # Incluso si hubo errores manuales, comprobar los demás campos.
    # No repetir los errores artificiales de campos retirados arriba.
    try:
        Taller.model_validate(datos)
    except ValidationError as error:
        for e in error.errors():
            ubicacion = e["loc"]
            if ubicacion and ubicacion[0] in fallidos and e["type"] == "missing":
                continue
            campo = ".".join(map(str, ubicacion)) or "taller"
            errores.append(f"{campo}: {e['msg']}")

    # Nunca devolver un Taller parcial como válido, aunque Pydantic
    # haya aplicado un valor por defecto a un campo opcional fallido.
    raise ErrorNormalizacion(errores)


def normalizar_filas(
    registros: list[FilaExcel], *, fecha_serial_sheets: bool = False
) -> ResultadoNormalizacion:
    resultado: ResultadoNormalizacion = {"talleres": [], "errores": []}
    for registro in registros:
        try:
            taller = normalizar_fila(registro, fecha_serial_sheets=fecha_serial_sheets)
        except ErrorNormalizacion as error:
            mensajes = error.errores.copy()
        except ValidationError as error:
            mensajes = mensajes_pydantic(error)
        except ValueError as error:
            mensajes = [str(error)]
        else:
            resultado["talleres"].append({"fila": registro["fila"], "taller": taller})
            continue

        resultado["errores"].append({
            "fila": registro["fila"],
            "datos": registro["datos"].copy(),
            "errores": mensajes,
        })
    return resultado
