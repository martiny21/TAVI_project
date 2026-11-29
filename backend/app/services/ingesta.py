import unicodedata
import warnings
from pathlib import Path
from typing import TypedDict


COLUMNAS = {
    "Área": "area",
    "Nombre taller": "nombre",
    "Nombre del tutor/a o mentor/a": "tutor",
    "Facultad/Carrera/Transversal": "destinatarios",
    "Descripción taller": "descripcion",
    "Semana": "semana",
    "Fecha": "fecha",
    "Día": "dia",
    "Horario": "horario",
    "Observaciones": "observaciones",
    "Número de sala (EDITADO SOLO POR SARA G.)": "sala",
    "Estado taller (EDITADO POR SARA G.)": "estado",
    "Total participantes (EDITADO POR SARA G.)": "total_participantes",
    "Ingresado en Permanencia (EDITADO POR SARA G.)": "ingresado_permanencia",
    "Revisión Linktree  (EDITADO POR SARA G.)": "revision_linktree",
}

class FilaExcel(TypedDict):
    fila: int
    datos: dict[str, object]


class AdvertenciaIngesta(UserWarning):
    """Incidencia no bloqueante en la estructura de la fuente."""


def normalizar_encabezado(texto: str) -> str:
    texto = unicodedata.normalize("NFC", texto)
    return " ".join(texto.split()).casefold()


def es_celda_fisicamente_vacia(valor: object) -> bool:
    return valor is None or (
        isinstance(valor, str) and not valor.strip()
    )


def es_celda_vacia(valor: object) -> bool:
    # Vacío semántico; no modifica el dato original.
    return es_celda_fisicamente_vacia(valor) or (
        isinstance(valor, str) and valor.strip() == "-"
    )


def _advertir(mensaje: str, incidencias: list[str] | None) -> None:
    if incidencias is None:
        warnings.warn(mensaje, AdvertenciaIngesta, stacklevel=3)
    else:
        incidencias.append(mensaje)


def _columnas_esperadas() -> dict[str, str]:
    return {
        normalizar_encabezado(nombre): campo
        for nombre, campo in COLUMNAS.items()
    }


def _buscar_encabezado(filas: list[list[object]]) -> int:
    esperadas = _columnas_esperadas()

    # Se busca la primera fila que contiene al menos la mitad
    # redondeada hacia arriba de los encabezados conocidos.
    minimo = (len(esperadas) + 1) // 2
    for indice, fila in enumerate(filas):
        reconocidas = {
            normalizar_encabezado(valor)
            for valor in fila
            if isinstance(valor, str)
            and normalizar_encabezado(valor) in esperadas
        }
        if len(reconocidas) >= minimo:
            return indice

    raise ValueError("No se encontró una fila de encabezados reconocible")


def _resolver_columnas(
    encabezados: list[object],
    incidencias: list[str] | None
) -> tuple[dict[str, int], set[int]]:
    esperadas = _columnas_esperadas()
    indices: dict[str, int] = {}
    auxiliares: set[int] = set()
    duplicadas: set[str] = set()

    for indice, encabezado in enumerate(encabezados):
        if es_celda_fisicamente_vacia(encabezado):
            continue

        clave = normalizar_encabezado(str(encabezado))
        campo = esperadas.get(clave)

        if campo is None:
            auxiliares.add(indice)
            _advertir(
                f"Columna auxiliar ignorada: {encabezado}", incidencias
            )
        elif campo in indices:
            duplicadas.add(campo)
        else:
            indices[campo] = indice

    faltantes = set(COLUMNAS.values()) - set(indices)
    errores = []
    if duplicadas:
        errores.append(
            f"Columna duplicada: {', '.join(sorted(duplicadas))}"
        )
    if faltantes:
        errores.append(
            f"Columnas faltantes: {', '.join(sorted(faltantes))}"
        )
    if errores:
        raise ValueError("; ".join(errores))

    return indices, auxiliares


def _extraer_registro(
    numero: int,
    fila: list[object],
    indices: dict[str, int],
    auxiliares: set[int],
    incidencias: list[str] | None
) -> FilaExcel | None:
    if all(es_celda_fisicamente_vacia(valor) for valor in fila):
        return None

    conocidas = set(indices.values()) | auxiliares
    for indice, valor in enumerate(fila):
        if indice not in conocidas and not es_celda_fisicamente_vacia(valor):
            _advertir(
                f"Fila {numero}: dato en columna sin encabezado "
                f"(columna {indice + 1})",
                incidencias
            )

    datos = {
        campo: fila[indice] if indice < len(fila) else None
        for campo, indice in indices.items()
    }

    # Una nota auxiliar no es un taller. Una fila con guiones en
    # columnas conocidas sí se conserva para validar sus datos.
    if all(es_celda_fisicamente_vacia(v) for v in datos.values()):
        _advertir(f"Fila {numero}: sin datos de taller; omitida", incidencias)
        return None

    return {"fila": numero, "datos": datos}


def extraer_filas(
    filas: list[list[object]],
    *,
    incidencias: list[str] | None = None
) -> list[FilaExcel]:
    if not filas:
        raise ValueError("La hoja está vacía")

    encabezado = _buscar_encabezado(filas)
    indices, auxiliares = _resolver_columnas(filas[encabezado], incidencias)

    registros: list[FilaExcel] = []
    for numero, fila in enumerate(filas[encabezado + 1:], start=encabezado + 2):
        registro = _extraer_registro(numero, fila, indices, auxiliares, incidencias)
        if registro is not None:
            registros.append(registro)

    return registros


def extraer_filas_sheets(
    objetos: list[dict[str, object]],
    *,
    incidencias: list[str] | None = None
) -> list[FilaExcel]:
    """Adaptador para objetos de n8n con row_number real de la hoja."""
    if not objetos:
        return []

    # La unión permite que una fila omita celdas vacías. Si una
    # columna falta en todos los objetos, no asumimos que exista.
    encabezados = list(dict.fromkeys(
        clave for objeto in objetos for clave in objeto if clave != "row_number"
    ))
    indices, auxiliares = _resolver_columnas(encabezados, incidencias)

    registros: list[FilaExcel] = []
    filas_vistas: set[int] = set()
    for objeto in objetos:
        numero = objeto.get("row_number")
        if type(numero) is not int or numero < 1:
            raise ValueError("row_number debe ser un entero positivo de la hoja")
        if numero in filas_vistas:
            raise ValueError(f"row_number duplicado: {numero}")
        filas_vistas.add(numero)

        fila = [objeto.get(clave) for clave in encabezados]
        registro = _extraer_registro(numero, fila, indices, auxiliares, incidencias)
        if registro is not None:
            registros.append(registro)

    return registros


def leer_excel(
    ruta: str | Path,
    nombre_hoja: str,
    *,
    incidencias: list[str] | None = None
) -> list[FilaExcel]:
    ruta = Path(ruta)
    if not ruta.is_file():
        raise FileNotFoundError(f"No se encontró el archivo: {ruta}")

    from python_calamine import CalamineWorkbook

    with CalamineWorkbook.from_path(str(ruta)) as libro:
        if nombre_hoja not in libro.sheet_names:
            raise ValueError(f"Hoja no encontrada: {nombre_hoja}")
        hoja = libro.get_sheet_by_name(nombre_hoja)
        filas = hoja.to_python(skip_empty_area=False)

    return extraer_filas(filas, incidencias=incidencias)
