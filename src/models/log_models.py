"""The shape of a loguru serialized record, read back to write one flat JSON line per log."""

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class SerializedLogLevel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str


class SerializedLogTime(BaseModel):
    model_config = ConfigDict(extra="ignore")

    repr: str


class SerializedLogException(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: str | None = Field(default=None)
    value: str | None = Field(default=None)


class SerializedLogRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    time: SerializedLogTime
    level: SerializedLogLevel
    message: str
    name: str | None = Field(default=None)
    function: str
    line: int
    extra: dict[str, JsonValue] = Field(default_factory=dict)
    exception: SerializedLogException | None = Field(default=None)


class SerializedLogLine(BaseModel):
    """What loguru writes to a sink added with serialize=True."""

    model_config = ConfigDict(extra="ignore")

    text: str
    record: SerializedLogRecord
