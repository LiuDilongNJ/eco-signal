import type { ColumnDef } from "./DataPageLayout"

export const MEDIA_TYPE_COLUMN: ColumnDef = {
    key: "media_type",
    label: "Media Type",
    type: "text",
    width: "150px",
    sortable: true,
    filterable: true,
    filterAllLabel: "all",
    filterOptions: ["audio", "photo"],
}

export const FILE_TYPE_COLUMN: ColumnDef = {
    key: "is_metadata",
    label: "Type",
    type: "text",
    width: "150px",
    sortable: true,
    filterable: true,
    filterAllLabel: "all",
    filterOptions: ["file", "metadata"],
    renderCell: (value) => value === true ? "metadata" : "file",
}
