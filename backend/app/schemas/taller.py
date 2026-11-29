from datetime import date, time
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

class Taller(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid"
    )

    # Información general
    area: str = Field(min_length=1)
    nombre: str = Field(min_length=1)
    tutor: str = Field(min_length=1)
    destinatarios: str = Field(min_length=1)
    descripcion: str = Field(min_length=1)

    # Información de planificación
    semana: int = Field(ge=1, le=53)
    fecha: date
    dia: str = Field(min_length=1)
    hora_inicio: time
    hora_fin: time

    # Información administrativa
    observaciones: str | None = None
    sala: str | None = None
    estado: str | None = None
    total_participantes: int | None = Field(default=None, ge=0)
    ingresado_permanencia: bool | None = None
    revision_linktree: str | None = None


    @field_validator("hora_inicio", "hora_fin")
    @classmethod
    def validar_hora_local(cls, valor: time) -> time:
        if valor.tzinfo is not None:
            raise ValueError("El horario debe ser local, sin zona horaria.")
        return valor

    @field_validator("hora_fin")
    @classmethod
    def validar_horario(cls, valor: time, info: ValidationInfo) -> time:
        # hora_inicio se declara antes de hora_fin y ya fue validada.
        inicio = info.data.get("hora_inicio")
        if inicio is not None and valor <= inicio:
            raise ValueError(
                "La hora de término debe ser posterior a la de inicio."
            )
        return valor
