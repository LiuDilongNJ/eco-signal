import uuid as uuid_lib
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import ConfigDict, PositiveInt, field_serializer, field_validator, model_validator
from sqlmodel import Field, SQLModel

from app.utils import validate_required_http_url
from app.csv_import import ImportResult


def _normalize_required_device_name(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Name is required")
    return value.strip()


def _normalize_optional_serial_number(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("serial_number must be a string")
    stripped = value.strip()
    return stripped or None


class RecorderOption(SQLModel):
    """Recorder option for dropdown menus."""
    recorder_id: int
    name: str


class MicrophoneOption(SQLModel):
    """Microphone option for dropdown menus."""
    microphone_id: int
    name: str


class SiteOption(SQLModel):
    """Site option for dropdown menus."""
    site_id: int
    name: str


class LicenseOption(SQLModel):
    """License option for dropdown menus."""
    license_id: int
    name: str


class SensorOption(SQLModel):
    """Sensor option for dropdown menus."""
    sensor_id: int
    name: str
    sensor_type: str
    serial_number: Optional[str] = None


class CameraOption(SQLModel):
    """Camera option for dropdown menus."""
    camera_id: int
    name: str


class LensOption(SQLModel):
    """Lens option for dropdown menus."""
    lens_id: int
    name: str


DeviceImportResponse = ImportResult



class LicenseCreate(SQLModel):
    """Schema for creating a license."""
    name: str
    link: str

    @field_validator("link")
    @classmethod
    def validate_link(cls, value: str) -> str:
        return validate_required_http_url(value)


class LicenseUpdate(SQLModel):
    """Schema for updating a license."""
    name: Optional[str] = None
    link: Optional[str] = None

    @field_validator("link")
    @classmethod
    def validate_link(cls, value: Optional[str]) -> str:
        return validate_required_http_url(value)


class LicensePublic(SQLModel):
    """Public license response schema."""
    license_id: int
    name: str
    link: str



class RecorderMicrophoneInfo(SQLModel):
    """Microphone info embedded in recorder detail."""
    microphone_id: int
    name: Optional[str] = None
    notes: Optional[str] = None


class RecorderCreate(SQLModel):
    """Schema for creating a recorder."""
    name: Optional[str] = None
    version: Optional[str] = None
    brand: Optional[str] = None


class RecorderUpdate(SQLModel):
    """Schema for updating a recorder."""
    name: Optional[str] = None
    version: Optional[str] = None
    brand: Optional[str] = None


class RecorderPublic(SQLModel):
    """Public recorder response schema."""
    recorder_id: int
    uuid: uuid_lib.UUID
    name: Optional[str] = None
    version: Optional[str] = None
    brand: Optional[str] = None
    microphones: list[RecorderMicrophoneInfo] = []


class RecorderListItem(SQLModel):
    """Recorder list item schema (without microphone detail)."""
    recorder_id: int
    uuid: uuid_lib.UUID
    name: Optional[str] = None
    version: Optional[str] = None
    brand: Optional[str] = None
    microphone_count: int = 0


class RecorderMicrophoneCreate(SQLModel):
    """Schema for associating a microphone with a recorder."""
    model_config = ConfigDict(extra="forbid")

    microphone_id: int
    notes: Optional[str] = None



class MicrophoneCreate(SQLModel):
    """Schema for creating a microphone."""
    name: Optional[str] = None
    microphone_element: Optional[str] = None
    sensitivity: Optional[int] = None
    signal_to_noise_ratio: Optional[int] = None


class MicrophoneUpdate(SQLModel):
    """Schema for updating a microphone."""
    name: Optional[str] = None
    microphone_element: Optional[str] = None
    sensitivity: Optional[int] = None
    signal_to_noise_ratio: Optional[int] = None


class MicrophonePublic(SQLModel):
    """Public microphone response schema."""
    microphone_id: int
    uuid: uuid_lib.UUID
    name: Optional[str] = None
    microphone_element: Optional[str] = None
    sensitivity: Optional[int] = None
    signal_to_noise_ratio: Optional[int] = None


class MicrophoneListItem(SQLModel):
    """Microphone list item schema."""
    microphone_id: int
    uuid: uuid_lib.UUID
    name: Optional[str] = None
    microphone_element: Optional[str] = None
    sensitivity: Optional[int] = None
    signal_to_noise_ratio: Optional[int] = None



class CameraLensInfo(SQLModel):
    """Lens info embedded in camera detail."""
    lens_id: int
    name: Optional[str] = None
    notes: Optional[str] = None


class CameraCreate(SQLModel):
    """Schema for creating a camera."""
    name: str = Field(max_length=100)
    version: Optional[str] = None
    brand: Optional[str] = None

    _normalize_name = field_validator("name")(_normalize_required_device_name)


class CameraUpdate(SQLModel):
    """Schema for updating a camera."""
    name: Optional[str] = None
    version: Optional[str] = None
    brand: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def validate_name_when_provided(cls, data: Any) -> Any:
        if isinstance(data, dict) and "name" in data:
            return {**data, "name": _normalize_required_device_name(data["name"])}
        return data


class CameraPublic(SQLModel):
    """Public camera response schema."""
    camera_id: int
    uuid: uuid_lib.UUID
    name: Optional[str] = None
    version: Optional[str] = None
    brand: Optional[str] = None
    lenses: list[CameraLensInfo] = []


class CameraListItem(SQLModel):
    """Camera list item schema (without lens detail)."""
    camera_id: int
    uuid: uuid_lib.UUID
    name: Optional[str] = None
    version: Optional[str] = None
    brand: Optional[str] = None
    lens_count: int = 0


class CameraLensCreate(SQLModel):
    """Schema for associating a lens with a camera."""
    model_config = ConfigDict(extra="forbid")

    lens_id: int
    notes: Optional[str] = None



class LensCreate(SQLModel):
    """Schema for creating a lens."""
    name: str = Field(max_length=100)
    focal_length: Optional[str] = None
    max_aperture: Optional[str] = None
    brand: Optional[str] = None

    _normalize_name = field_validator("name")(_normalize_required_device_name)


class LensUpdate(SQLModel):
    """Schema for updating a lens."""
    name: Optional[str] = None
    focal_length: Optional[str] = None
    max_aperture: Optional[str] = None
    brand: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def validate_name_when_provided(cls, data: Any) -> Any:
        if isinstance(data, dict) and "name" in data:
            return {**data, "name": _normalize_required_device_name(data["name"])}
        return data


class LensPublic(SQLModel):
    """Public lens response schema."""
    lens_id: int
    uuid: uuid_lib.UUID
    name: Optional[str] = None
    focal_length: Optional[str] = None
    max_aperture: Optional[str] = None
    brand: Optional[str] = None


class LensListItem(SQLModel):
    """Lens list item schema."""
    lens_id: int
    uuid: uuid_lib.UUID
    name: Optional[str] = None
    focal_length: Optional[str] = None
    max_aperture: Optional[str] = None
    brand: Optional[str] = None



class SensorCreate(SQLModel):
    """Schema for creating a sensor."""
    model_config = ConfigDict(extra="forbid")

    name: str
    sensor_type: Literal["audio", "photo"]
    recorder_id: Optional[int] = None
    microphone_id: Optional[int] = None
    camera_id: Optional[int] = None
    lens_id: Optional[int] = None
    description: Optional[str] = None
    serial_number: Optional[str] = Field(default=None, max_length=100)

    _normalize_serial_number = field_validator("serial_number")(_normalize_optional_serial_number)


class SensorUpdate(SQLModel):
    """Schema for updating a sensor."""
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = None
    sensor_type: Optional[Literal["audio", "photo"]] = None
    recorder_id: Optional[int] = None
    microphone_id: Optional[int] = None
    camera_id: Optional[int] = None
    lens_id: Optional[int] = None
    description: Optional[str] = None
    serial_number: Optional[str] = Field(default=None, max_length=100)

    _normalize_serial_number = field_validator("serial_number")(_normalize_optional_serial_number)


class SensorPublic(SQLModel):
    """Public sensor response schema with device names."""
    sensor_id: int
    uuid: uuid_lib.UUID
    name: str
    sensor_type: str
    recorder_id: Optional[int] = None
    recorder_name: Optional[str] = None
    microphone_id: Optional[int] = None
    microphone_name: Optional[str] = None
    camera_id: Optional[int] = None
    camera_name: Optional[str] = None
    lens_id: Optional[int] = None
    lens_name: Optional[str] = None
    description: Optional[str] = None
    serial_number: Optional[str] = None
    creation_date: datetime

    @field_serializer("creation_date")
    @classmethod
    def serialize_creation_date(cls, value: datetime) -> str:
        return value.strftime("%Y-%m-%d %H:%M:%S")


class CameraBatchUpdateFields(SQLModel):
    """Fields allowed for batch camera updates."""

    model_config = ConfigDict(extra="forbid")

    version: str | None = Field(default=None, max_length=100)
    brand: str | None = Field(default=None, max_length=100)


class CameraBatchUpdateRequest(SQLModel):
    """Payload for batch updating cameras."""

    model_config = ConfigDict(extra="forbid")

    camera_ids: list[int] = Field(..., min_length=1)
    updates: CameraBatchUpdateFields


class LensBatchUpdateFields(SQLModel):
    """Fields allowed for batch lens updates."""

    model_config = ConfigDict(extra="forbid")

    focal_length: str | None = Field(default=None, max_length=50)
    max_aperture: str | None = Field(default=None, max_length=20)
    brand: str | None = Field(default=None, max_length=100)


class LensBatchUpdateRequest(SQLModel):
    """Payload for batch updating lenses."""

    model_config = ConfigDict(extra="forbid")

    lens_ids: list[int] = Field(..., min_length=1)
    updates: LensBatchUpdateFields


class RecorderBatchUpdateFields(SQLModel):
    """Fields allowed for batch recorder updates."""

    model_config = ConfigDict(extra="forbid")

    version: str | None = Field(default=None, max_length=100)
    brand: str | None = Field(default=None, max_length=100)


class RecorderBatchUpdateRequest(SQLModel):
    """Payload for batch updating recorders."""

    model_config = ConfigDict(extra="forbid")

    recorder_ids: list[int] = Field(..., min_length=1)
    updates: RecorderBatchUpdateFields


class MicrophoneBatchUpdateFields(SQLModel):
    """Fields allowed for batch microphone updates."""

    model_config = ConfigDict(extra="forbid")

    microphone_element: str | None = Field(default=None, max_length=100)
    sensitivity: int | None = None
    signal_to_noise_ratio: int | None = None


class MicrophoneBatchUpdateRequest(SQLModel):
    """Payload for batch updating microphones."""

    model_config = ConfigDict(extra="forbid")

    microphone_ids: list[int] = Field(..., min_length=1)
    updates: MicrophoneBatchUpdateFields


class SensorBatchUpdateFields(SQLModel):
    """Fields allowed for batch sensor updates."""

    model_config = ConfigDict(extra="forbid")

    recorder_id: int | None = None
    microphone_id: int | None = None
    camera_id: int | None = None
    lens_id: int | None = None
    description: str | None = None


class SensorBatchUpdateRequest(SQLModel):
    """Payload for batch updating sensors."""

    model_config = ConfigDict(extra="forbid")

    sensor_ids: list[int] = Field(..., min_length=1)
    updates: SensorBatchUpdateFields


class RecorderMicrophoneLinkOption(SQLModel):
    """Microphone option item for recorder-microphone association drawer."""

    microphone_id: int
    name: Optional[str] = None
    microphone_element: Optional[str] = None
    notes: Optional[str] = None
    selected: bool = False
    partial: bool = False


class RecorderMicrophoneLinkOptionsResponse(SQLModel):
    """Response schema for recorder-microphone link options."""

    total_count: int = 1
    microphones: list[RecorderMicrophoneLinkOption] = Field(default_factory=list)
    selected_microphone_ids: list[int] = Field(default_factory=list)
    partial_microphone_ids: list[int] = Field(default_factory=list)


def _normalize_notes_map(
    notes_map: dict[int, Optional[str]],
    *,
    field_name: str,
    target_ids: list[int],
    remove_ids: list[int],
) -> dict[int, Optional[str]]:
    if not notes_map:
        return {}
    if len(dict.fromkeys(target_ids)) != 1:
        raise ValueError(f"{field_name} is only supported when updating a single device")
    if set(notes_map.keys()) & set(remove_ids):
        raise ValueError(f"{field_name} cannot reference removed IDs")
    normalized: dict[int, Optional[str]] = {}
    for item_id, raw_note in notes_map.items():
        if raw_note is None:
            normalized[item_id] = None
            continue
        trimmed = raw_note.strip()
        if len(trimmed) > 500:
            raise ValueError("Notes must be at most 500 characters")
        normalized[item_id] = trimmed or None
    return normalized


class RecorderMicrophoneLinksPatchRequest(SQLModel):
    """Schema for incrementally adding/removing recorder-microphone links and updating notes."""

    recorder_ids: list[PositiveInt] = Field(min_length=1, max_length=500)
    add_microphone_ids: list[PositiveInt] = Field(default_factory=list)
    remove_microphone_ids: list[PositiveInt] = Field(default_factory=list)
    notes_by_microphone_id: dict[PositiveInt, Optional[str]] = Field(default_factory=dict)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_patch_payload(self) -> "RecorderMicrophoneLinksPatchRequest":
        if not (self.add_microphone_ids or self.remove_microphone_ids or self.notes_by_microphone_id):
            raise ValueError(
                "At least one of add_microphone_ids, remove_microphone_ids, or notes_by_microphone_id must be non-empty"
            )
        if set(self.add_microphone_ids) & set(self.remove_microphone_ids):
            raise ValueError("add_microphone_ids and remove_microphone_ids cannot overlap")
        self.notes_by_microphone_id = _normalize_notes_map(
            self.notes_by_microphone_id,
            field_name="notes_by_microphone_id",
            target_ids=self.recorder_ids,
            remove_ids=self.remove_microphone_ids,
        )
        return self


class CameraLensLinkOption(SQLModel):
    """Lens option item for camera-lens association drawer."""

    lens_id: int
    name: Optional[str] = None
    brand: Optional[str] = None
    focal_length: Optional[str] = None
    notes: Optional[str] = None
    selected: bool = False
    partial: bool = False


class CameraLensLinkOptionsResponse(SQLModel):
    """Response schema for camera-lens link options."""

    total_count: int = 1
    lenses: list[CameraLensLinkOption] = Field(default_factory=list)
    selected_lens_ids: list[int] = Field(default_factory=list)
    partial_lens_ids: list[int] = Field(default_factory=list)


class CameraLensLinksPatchRequest(SQLModel):
    """Schema for incrementally adding/removing camera-lens links and updating notes."""

    camera_ids: list[PositiveInt] = Field(min_length=1, max_length=500)
    add_lens_ids: list[PositiveInt] = Field(default_factory=list)
    remove_lens_ids: list[PositiveInt] = Field(default_factory=list)
    notes_by_lens_id: dict[PositiveInt, Optional[str]] = Field(default_factory=dict)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_patch_payload(self) -> "CameraLensLinksPatchRequest":
        if not (self.add_lens_ids or self.remove_lens_ids or self.notes_by_lens_id):
            raise ValueError(
                "At least one of add_lens_ids, remove_lens_ids, or notes_by_lens_id must be non-empty"
            )
        if set(self.add_lens_ids) & set(self.remove_lens_ids):
            raise ValueError("add_lens_ids and remove_lens_ids cannot overlap")
        self.notes_by_lens_id = _normalize_notes_map(
            self.notes_by_lens_id,
            field_name="notes_by_lens_id",
            target_ids=self.camera_ids,
            remove_ids=self.remove_lens_ids,
        )
        return self
