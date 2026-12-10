import uuid
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import ConfigDict, PositiveInt, field_serializer, model_validator
from sqlmodel import Field, SQLModel

from app.schemas.coordinates import Latitude, Longitude
from app.schemas.capability import SiteCapabilities


class SiteCreate(SQLModel):
    """Schema for creating a new site."""
    name: str
    location_method: Optional[Literal["coordinates", "administrative"]] = None
    longitude: Optional[Longitude] = None
    latitude: Optional[Latitude] = None
    topography_m: Optional[float] = None
    freshwater_depth_m: Optional[float] = None
    realm_id: Optional[int] = None
    biome_id: Optional[int] = None
    functional_type_id: Optional[int] = None
    iho_id: Optional[int] = None
    gadm0_gid: Optional[str] = None
    gadm1_gid: Optional[str] = None
    gadm2_gid: Optional[str] = None
    collection_id: Optional[int] = None   # Bind to single collection (takes priority)
    project_id: Optional[int] = None      # Bind to all collections under this project

    @model_validator(mode="after")
    def check_collection_or_project(self) -> "SiteCreate":
        """Ensure at least one of collection_id or project_id is provided."""
        if self.collection_id is None and self.project_id is None:
            raise ValueError("At least one of collection_id or project_id must be provided")
        has_manual = self.longitude is not None and self.latitude is not None
        has_iho = self.iho_id is not None
        has_gadm = self.gadm0_gid is not None and self.gadm0_gid.strip() != ""

        if (self.longitude is None) != (self.latitude is None):
            raise ValueError("longitude and latitude must be provided together")

        if self.location_method == "administrative":
            if has_manual:
                raise ValueError("coordinates must be empty for administrative location")
            if has_gadm and has_iho:
                raise ValueError("Only one of GADM or IHO can be selected for administrative location")
            if not (has_gadm or has_iho):
                raise ValueError("Either GADM or IHO must be selected for administrative location")
        elif self.location_method == "coordinates":
            if not has_manual:
                raise ValueError("longitude and latitude are required for coordinate-based location")
        else:
            if not any([has_manual, has_iho, has_gadm]):
                raise ValueError("At least one of coordinates, gadm0_gid, or iho_id must be provided")

        if (self.gadm1_gid or self.gadm2_gid) and not has_gadm:
            raise ValueError("gadm0_gid is required when gadm1_gid or gadm2_gid is provided")
        return self


class SiteCreateResponse(SQLModel):
    """Schema for site creation response data."""
    site_id: int = Field(..., description="ID of the newly created site")


class SiteUpdate(SQLModel):
    """Schema for updating an existing site. All fields are optional."""
    name: Optional[str] = None
    location_method: Optional[Literal["coordinates", "administrative"]] = None
    longitude: Optional[Longitude] = None
    latitude: Optional[Latitude] = None
    topography_m: Optional[float] = None
    freshwater_depth_m: Optional[float] = None
    realm_id: Optional[int] = None
    biome_id: Optional[int] = None
    functional_type_id: Optional[int] = None
    iho_id: Optional[int] = None
    gadm0_gid: Optional[str] = None
    gadm1_gid: Optional[str] = None
    gadm2_gid: Optional[str] = None

    @model_validator(mode="after")
    def check_geo_selection_rules(self) -> "SiteUpdate":
        """Validate optional geo selection combinations for update."""
        has_gadm0 = self.gadm0_gid is not None and self.gadm0_gid.strip() != ""
        has_coords = self.longitude is not None and self.latitude is not None
        has_iho = self.iho_id is not None
        if self.location_method == "coordinates" and not has_coords:
            raise ValueError("longitude and latitude are required for coordinate-based location")
        if self.location_method == "administrative":
            if has_coords:
                raise ValueError("coordinates must be empty for administrative location")
            if has_gadm0 and has_iho:
                raise ValueError("Only one of GADM or IHO can be selected for administrative location")
        if (self.longitude is None) != (self.latitude is None):
            raise ValueError("longitude and latitude must be provided together")
        if (self.gadm1_gid or self.gadm2_gid) and not has_gadm0:
            raise ValueError("gadm0_gid is required when gadm1_gid or gadm2_gid is provided")
        return self


class SiteBatchUpdateFields(SQLModel):
    """Fields eligible for batch updating sites."""

    topography_m: float | None = None
    freshwater_depth_m: float | None = None
    realm_id: int | None = None
    biome_id: int | None = None
    functional_type_id: int | None = None
    iho_id: int | None = None
    gadm0_gid: str | None = None
    gadm1_gid: str | None = None
    gadm2_gid: str | None = None

    @model_validator(mode="after")
    def check_admin_selection_rules(self) -> "SiteBatchUpdateFields":
        has_gadm0 = self.gadm0_gid is not None and self.gadm0_gid.strip() != ""
        has_iho = self.iho_id is not None
        if has_gadm0 and has_iho:
            raise ValueError("Only one of GADM or IHO can be selected for administrative location")
        if (self.gadm1_gid or self.gadm2_gid) and not has_gadm0:
            raise ValueError("gadm0_gid is required when gadm1_gid or gadm2_gid is provided")
        return self


class SiteBatchUpdateRequest(SQLModel):
    """Request body for batch updating site records."""

    site_ids: list[PositiveInt] = Field(min_length=1, max_length=500)
    updates: SiteBatchUpdateFields


class SitePublic(SQLModel):
    """Schema for site public response."""
    site_id: int
    uuid: uuid.UUID
    name: str
    longitude: Optional[float] = None
    latitude: Optional[float] = None
    iho_longitude: Optional[float] = None
    iho_latitude: Optional[float] = None
    topography_m: Optional[float] = None
    freshwater_depth_m: Optional[float] = None
    realm_id: Optional[int] = None
    realm_name: Optional[str] = None
    biome_id: Optional[int] = None
    biome_name: Optional[str] = None
    functional_type_id: Optional[int] = None
    functional_type_name: Optional[str] = None
    iho: Optional[str] = None      # IHO sea area name (queried via ID before save)
    gadm0: Optional[str] = None    # Country (queried via ID before save)
    gadm1: Optional[str] = None    # Province/state (queried via ID before save)
    gadm2: Optional[str] = None    # City/district (queried via ID before save)
    gadm0_gid: Optional[str] = None
    gadm1_gid: Optional[str] = None
    gadm2_gid: Optional[str] = None
    creator_id: int
    creator_name: Optional[str] = None
    creation_date: datetime
    collection_ids: list[int] = []
    capabilities: SiteCapabilities = Field(default_factory=SiteCapabilities)

    model_config = ConfigDict(from_attributes=True)

    @field_serializer("creation_date")
    def serialize_datetime(self, dt: Optional[datetime], _info) -> Optional[str]:
        if dt is None:
            return None
        return dt.strftime("%Y-%m-%d %H:%M:%S")


class SiteMapLightPoint(SQLModel):
    latitude: float
    longitude: float


class SiteMapLightGeometry(SQLModel):
    point: Optional[SiteMapLightPoint] = None
    point_source: Optional[str] = None


class SiteMapLightMarker(SQLModel):
    site_id: int
    name: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    gadm0: Optional[str] = None
    gadm1: Optional[str] = None
    gadm2: Optional[str] = None
    iho: Optional[str] = None
    geometry: SiteMapLightGeometry
    media_count: int = 0
    realm_id: Optional[int] = None
    realm_name: Optional[str] = None
    biome_id: Optional[int] = None
    functional_type_id: Optional[int] = None


class SiteMapLightResponse(SQLModel):
    markers: list[SiteMapLightMarker]
    center: Optional["SiteMapCenter"] = None
    count: int


class SiteMapCenter(SQLModel):
    """Schema for map center point."""
    latitude: float
    longitude: float


class SiteMapGeometryItem(SQLModel):
    """Schema for on-demand map geometry payload."""
    site_id: int
    geometry: dict[str, Any]


class SiteMapGeometryResponse(SQLModel):
    """Schema for map geometry-on-demand response."""
    items: list[SiteMapGeometryItem]
    count: int


class SiteCollectionSyncRequest(SQLModel):
    """Schema for syncing site collections."""
    site_ids: list[int] = Field(min_length=1)
    project_ids: list[int] = Field(default_factory=list)
    collection_ids: list[int] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid")


class SiteCollectionPatchRequest(SQLModel):
    """Schema for incrementally adding/removing site collection and project links."""
    site_ids: list[PositiveInt] = Field(min_length=1, max_length=500)
    add_collection_ids: list[PositiveInt] = Field(default_factory=list)
    remove_collection_ids: list[PositiveInt] = Field(default_factory=list)
    add_project_ids: list[PositiveInt] = Field(default_factory=list)
    remove_project_ids: list[PositiveInt] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_patch_payload(self) -> "SiteCollectionPatchRequest":
        if not (
            self.add_collection_ids
            or self.remove_collection_ids
            or self.add_project_ids
            or self.remove_project_ids
        ):
            raise ValueError("At least one add or remove list must be non-empty")
        if set(self.add_collection_ids) & set(self.remove_collection_ids):
            raise ValueError("add_collection_ids and remove_collection_ids cannot overlap")
        if set(self.add_project_ids) & set(self.remove_project_ids):
            raise ValueError("add_project_ids and remove_project_ids cannot overlap")
        return self


class SiteLinkCollectionItem(SQLModel):
    """Collection item used by site-link dialog."""
    collection_id: int
    name: str
    selected: bool = False
    partial: bool = False
    duplicate_project_ids: list[int] = Field(default_factory=list)


class SiteLinkCurrentProject(SQLModel):
    """Current project block for site-link dialog."""
    project_id: int
    project_name: str
    collections: list[SiteLinkCollectionItem] = Field(default_factory=list)


class SiteLinkOtherProject(SQLModel):
    """Other project block for site-link dialog."""
    project_id: int
    project_name: str
    collections: list[SiteLinkCollectionItem] = Field(default_factory=list)


class SiteLinkOptionsResponse(SQLModel):
    """Response schema for site-link dialog options."""
    total_count: int = 1
    current_project: SiteLinkCurrentProject
    other_projects: list[SiteLinkOtherProject] = Field(default_factory=list)
    unassigned_collections: list[SiteLinkCollectionItem] = Field(default_factory=list)
    selected_collection_ids: list[int] = Field(default_factory=list)
    partial_collection_ids: list[int] = Field(default_factory=list)
    selected_project_ids: list[int] = Field(default_factory=list)
    partial_project_ids: list[int] = Field(default_factory=list)


class IucnGetOption(SQLModel):
    """Schema for a single IUCN GET option node."""
    id: int
    name: str
    children: list["IucnGetOption"] = []


IucnGetOption.model_rebuild()


class IucnGetOptionsResponse(SQLModel):
    """Schema for IUCN GET three-level typology options."""
    realms: list[IucnGetOption]
