import { CustomScrollArea } from "@/components/ui"
import { useCallback, useEffect, useState } from "react"
import { Button, ConfigProvider, Descriptions, Form, Input, Modal, Select, Space, message } from "@/components/ui"
import { FormDrawer } from "@/components/ui"

import { Camera, FileUp, Link2, Plus } from "lucide-react"
import { ApiError } from "../../../../api/client"
import { camerasApi, type CameraListItem, type CameraPublic } from "../../../../api/endpoints/cameras"
import { useAppDefaultAntdBrandConfig } from "../../../project/hooks/useAntdBrandConfig"
import { DataPageLayout } from "../../../project/components/data/DataPageLayout"
import type { ColumnDef, FormFieldDef, RowData, TableState } from "../../../project/components/data/DataPageLayout"
import { collectAllPages } from "../../../project/components/data/headerSelectStep"
import { useAppStore } from "@/store/useAppStore"
import {
    SETTINGS_DRAWER_BODY_PADDING,
    SETTINGS_DRAWER_WIDTH_COMPACT,
    SettingsDetailLoading,
    SettingsDrawerCancelExtra,
    SettingsDrawerFormExtra,
    SettingsDrawerTitle,
    getSettingsStageDrawerStyles,
} from "../settingsDrawerUi"
import "../../../project/components/modals/styles/FormDrawer.css"
import "../style/settings-forms.css"
import "../style/camera-settings.css"
import { downloadFile } from "@/utils/download"
import { renderSettingsRelationPills } from "../settingsRelationPills"
import { SettingsRelationDetailList } from "../SettingsRelationDetailList"
import { buildCameraWritePayload } from "../../utils/settingsPayload"
import { useSettingsCsvImport } from "../../utils/useSettingsCsvImport"
import { renderRequiredLabel } from "../../utils/formValidation"
import { extractBatchTargets } from "../../../project/components/modals/batchEditUtils"
import { BatchEditSettingsDrawer, type SettingsBatchFieldSpec } from "../BatchEditSettingsDrawer"
import { useTableFetchScheduler } from "@/hooks/useTableFetchScheduler"
import { fetchLensListAll, type LensListItem } from "../../../../api/endpoints/lenses"

type CameraLensFormValues = {
    lens_id: number
    notes?: string
}

const COLUMNS: ColumnDef[] = [
    { key: "camera_id", label: "ID", type: "number", width: "80px", sortable: true, filterable: true },
    { key: "uuid", label: "UUID", type: "text", width: "220px", sortable: true, filterable: true },
    { key: "name", label: "Name", type: "text", width: "160px", sortable: true, filterable: true },
    { key: "version", label: "Version", type: "text", width: "140px", sortable: true, filterable: true },
    { key: "brand", label: "Brand", type: "text", width: "120px", sortable: true, filterable: true },
    {
        key: "lens_count",
        label: "Lenses",
        tooltip: "Number of lenses associated with this camera",
        type: "number",
        width: "220px",
        sortable: true,
        filterable: true,
        renderCell: renderSettingsRelationPills,
    },
]

const FORM_FIELDS: FormFieldDef[] = [
    { key: "name", label: "Name", type: "text" },
    { key: "version", label: "Version", type: "text" },
    { key: "brand", label: "Brand", type: "text" },
]

function orderByForApi(sortKey: string | null): string {
    if (
        sortKey === "camera_id" ||
        sortKey === "uuid" ||
        sortKey === "name" ||
        sortKey === "version" ||
        sortKey === "brand" ||
        sortKey === "lens_count"
    ) return sortKey
    return "camera_id"
}

const CAMERA_BATCH_FIELDS: readonly SettingsBatchFieldSpec[] = [
    { key: "version", label: "Version", kind: "text", maxLength: 100 },
    { key: "brand", label: "Brand", kind: "text", maxLength: 100 },
]

export function CameraSettingsTab() {
    const isDark = useAppStore((s) => s.effectiveTheme === "dark")
    const drawerTheme = useAppDefaultAntdBrandConfig(isDark)
    const [forbidden, setForbidden] = useState(false)
    const [rows, setRows] = useState<RowData[]>([])
    const [totalRows, setTotalRows] = useState(0)
    const [loading, setLoading] = useState(true)
    const [tableState, setTableState] = useState<TableState | null>(null)

    const [formOpen, setFormOpen] = useState(false)
    const [formMode, setFormMode] = useState<"create" | "edit">("create")
    const [editingId, setEditingId] = useState<number | null>(null)
    const [formSaving, setFormSaving] = useState(false)
    const [batchEditIds, setBatchEditIds] = useState<number[]>([])
    const [batchEditRecords, setBatchEditRecords] = useState<RowData[]>([])
    const [form] = Form.useForm<{ name?: string; version?: string; brand?: string }>()

    const [detailOpen, setDetailOpen] = useState(false)
    const [detailCamera, setDetailCamera] = useState<CameraPublic | null>(null)
    const [detailLoading, setDetailLoading] = useState(false)
    const [relationFormOpen, setRelationFormOpen] = useState(false)
    const [relationSaving, setRelationSaving] = useState(false)
    const [relationLoading, setRelationLoading] = useState(false)
    const [removingLensId, setRemovingLensId] = useState<number | null>(null)
    const [relationCameraId, setRelationCameraId] = useState<number | null>(null)
    const [availableLenses, setAvailableLenses] = useState<LensListItem[]>([])
    const [relationForm] = Form.useForm<CameraLensFormValues>()
    const csvImport = useSettingsCsvImport("cameras", camerasApi.importCsv, () => tableState && handleTableChange(tableState))

    const queryCameras = useCallback(async (state: TableState) => {
        const order_by = orderByForApi(state.sortKey)
        const order_dir = state.sortDir === "desc" ? "desc" : "asc"
        const res = await camerasApi.list({
            page: state.page,
            page_size: state.pageSize,
            name: (state.searchQuery?.trim() || state.filters.name?.trim()) || undefined,
            brand: state.filters.brand?.trim() || undefined,
            version: state.filters.version?.trim() || undefined,
            camera_id: state.filters.camera_id || undefined,
            uuid: state.filters.uuid?.trim() || undefined,
            lens_count: state.filters.lens_count || undefined,
            order_by,
            order_dir,
        })
        if (res.code !== 0 && res.code !== 200) {
            throw new Error(res.message || "Failed to load cameras")
        }
        const list = res.data ?? []
        return {
            rows: list.map((r: CameraListItem) => ({
                ...r,
                id: r.camera_id,
            })) as RowData[],
            total: res.page_info?.total ?? list.length,
        }
    }, [])

    const fetchTableData = useCallback(async (state: TableState) => {
        setLoading(true)
        try {
            const { rows: nextRows, total } = await queryCameras(state)
            setRows(nextRows)
            setTotalRows(total)
            setForbidden(false)
        } catch (e: unknown) {
            if (e instanceof ApiError && e.status === 403) {
                setForbidden(true)
                setRows([])
                setTotalRows(0)
                return
            }
            message.error(e instanceof Error ? e.message : "Failed to load cameras")
            setRows([])
            setTotalRows(0)
        } finally {
            setLoading(false)
        }
    }, [queryCameras])

    const loadAllMatchingRows = useCallback((state: TableState) => {
        return collectAllPages(state.pageSize, (page, pageSize) => queryCameras({ ...state, page, pageSize }))
    }, [queryCameras])

    const scheduleTableFetch = useTableFetchScheduler(fetchTableData)

    const handleTableChange = useCallback((state: TableState) => {
        setTableState(state)
        scheduleTableFetch(state)
    }, [scheduleTableFetch])

    const openCreate = () => {
        setFormMode("create")
        setEditingId(null)
        form.resetFields()
        setFormOpen(true)
    }

    const handleEdit = (selectedKeys: unknown[], selectedRecords?: RowData[]) => {
        if (selectedKeys.length === 0) {
            message.warning("Please select at least one camera to edit")
            return
        }
        if (selectedKeys.length > 1) {
            const { ids, records } = extractBatchTargets(selectedKeys, selectedRecords ?? rows, "id")
            setBatchEditIds(ids)
            setBatchEditRecords(records)
            return
        }
        const id = selectedKeys[0] as number
        const source = selectedRecords ?? rows
        const row = source.find((r) => r.id === id || r.camera_id === id)
        setFormMode("edit")
        setEditingId(id)
        form.setFieldsValue({
            name: row?.name != null ? String(row.name) : "",
            version: row?.version != null ? String(row.version) : "",
            brand: row?.brand != null ? String(row.brand) : "",
        })
        setFormOpen(true)
    }

    useEffect(() => {
        if (formOpen && formMode === "edit" && editingId) {
            const row = rows.find((r) => r.id === editingId || r.camera_id === editingId)
            if (row) {
                form.setFieldsValue({
                    name: row.name != null ? String(row.name) : "",
                    version: row.version != null ? String(row.version) : "",
                    brand: row.brand != null ? String(row.brand) : "",
                })
            }
        }
    }, [formOpen, formMode, editingId, rows, form])

    const submitForm = async () => {
        try {
            const vals = await form.validateFields()
            setFormSaving(true)
            const payload = buildCameraWritePayload(vals)
            if (formMode === "create") {
                const res = await camerasApi.create(payload)
                if (res.code !== 0 && res.code !== 200) {
                    message.error(res.message || "Create failed")
                    return
                }
                message.success("Camera created")
            } else if (editingId != null) {
                const res = await camerasApi.update(editingId, payload)
                if (res.code !== 0 && res.code !== 200) {
                    message.error(res.message || "Update failed")
                    return
                }
                message.success("Saved")
            }
            setFormOpen(false)
            if (tableState) handleTableChange(tableState)
            if (detailOpen && detailCamera && editingId === detailCamera.camera_id) {
                const detailResponse = await camerasApi.get(detailCamera.camera_id)
                if (detailResponse.code === 0 || detailResponse.code === 200) {
                    setDetailCamera(detailResponse.data!)
                }
            }
        } catch (e: unknown) {
            if (e && typeof e === "object" && "errorFields" in e) return
            message.error(e instanceof Error ? e.message : "Save failed")
        } finally {
            setFormSaving(false)
        }
    }

    const openDetail = async (cameraId: number) => {
        setDetailOpen(true)
        setDetailLoading(true)
        setDetailCamera(null)
        try {
            const res = await camerasApi.get(cameraId)
            if (res.code !== 0 && res.code !== 200) {
                message.error(res.message || "Failed to load detail")
                setDetailOpen(false)
                return
            }
            setDetailCamera(res.data!)
        } catch (e: unknown) {
            message.error(e instanceof Error ? e.message : "Failed to load detail")
            setDetailOpen(false)
        } finally {
            setDetailLoading(false)
        }
    }

    const reloadDetail = async () => {
        if (!detailCamera) return
        const response = await camerasApi.get(detailCamera.camera_id)
        if (response.code === 0 || response.code === 200) setDetailCamera(response.data!)
    }

    const openRelationForm = async (cameraId: number) => {
        setRelationCameraId(cameraId)
        relationForm.resetFields()
        setRelationFormOpen(true)
        setRelationLoading(true)
        try {
            const [cameraResponse, lensResponse] = await Promise.all([
                camerasApi.get(cameraId),
                fetchLensListAll({ order_by: "name", order_dir: "asc" }),
            ])
            if (cameraResponse.code !== 0 && cameraResponse.code !== 200) {
                message.error(cameraResponse.message || "Failed to load camera")
                setAvailableLenses([])
                return
            }
            if (lensResponse.errorMessage) {
                message.error(lensResponse.errorMessage)
                setAvailableLenses([])
                return
            }
            setDetailCamera(cameraResponse.data!)
            const linkedIds = new Set(cameraResponse.data?.lenses.map((lens) => lens.lens_id) ?? [])
            setAvailableLenses(lensResponse.data.filter((lens) => !linkedIds.has(lens.lens_id)))
        } catch (e: unknown) {
            message.error(e instanceof Error ? e.message : "Failed to load lenses")
            setAvailableLenses([])
        } finally {
            setRelationLoading(false)
        }
    }

    const submitRelation = async () => {
        if (relationCameraId == null) return
        try {
            const values = await relationForm.validateFields()
            setRelationSaving(true)
            const response = await camerasApi.addLens(relationCameraId, {
                lens_id: values.lens_id,
                notes: values.notes?.trim() || null,
            })
            if (response.code !== 0 && response.code !== 200) {
                message.error(response.message || "Failed to associate lens")
                return
            }
            message.success("Lens associated")
            setRelationFormOpen(false)
            if (detailCamera?.camera_id === relationCameraId) await reloadDetail()
            if (tableState) handleTableChange(tableState)
        } catch (e: unknown) {
            if (e && typeof e === "object" && "errorFields" in e) return
            message.error(e instanceof Error ? e.message : "Failed to associate lens")
        } finally {
            setRelationSaving(false)
        }
    }

    const confirmRemoveLens = (lensId: number, lensName?: string | null) => {
        Modal.confirm({
            title: "Remove lens association?",
            content: `Remove ${lensName || `Lens #${lensId}`} from this camera?`,
            okText: "Remove",
            cancelText: "Cancel",
            okButtonProps: { danger: true, className: "settings-form-modal-ok" },
            cancelButtonProps: { className: "settings-form-modal-cancel" },
            onOk: async () => {
                if (!detailCamera) return
                setRemovingLensId(lensId)
                try {
                    const response = await camerasApi.removeLens(detailCamera.camera_id, lensId)
                    if (response.code !== 0 && response.code !== 200) {
                        message.error(response.message || "Failed to remove association")
                        return
                    }
                    message.success("Lens association removed")
                    await reloadDetail()
                    if (tableState) handleTableChange(tableState)
                } catch (e: unknown) {
                    message.error(e instanceof Error ? e.message : "Failed to remove association")
                } finally {
                    setRemovingLensId(null)
                }
            },
        })
    }

    const handleDelete = async (selectedKeys: unknown[]) => {
        const hideLoading = message.loading(`Deleting ${selectedKeys.length} record(s)...`, 0)
        try {
            for (const id of selectedKeys) {
                const res = await camerasApi.delete(id as number)
                if (res.code !== 0 && res.code !== 200) {
                    message.error(res.message || "Delete failed")
                    return
                }
            }
            message.success(`Deleted ${selectedKeys.length} record(s)`)
            if (detailCamera && selectedKeys.includes(detailCamera.camera_id)) {
                setDetailOpen(false)
                setDetailCamera(null)
            }
            if (tableState) handleTableChange(tableState)
        } catch (e: unknown) {
            message.error(e instanceof Error ? e.message : "Delete failed")
        } finally {
            hideLoading()
        }
    }

    const handleExport = async () => {
        if (!tableState) {
            message.warning("Table is not ready yet.")
            return
        }
        const hide = message.loading("Exporting cameras…", 0)
        try {
            const order_by = orderByForApi(tableState.sortKey)
            const order_dir: "asc" | "desc" = tableState.sortDir === "desc" ? "desc" : "asc"
            const base = {
                name: tableState.filters.name?.trim() || undefined,
                brand: tableState.filters.brand?.trim() || undefined,
                version: tableState.filters.version?.trim() || undefined,
                camera_id: tableState.filters.camera_id || undefined,
                uuid: tableState.filters.uuid?.trim() || undefined,
                lens_count: tableState.filters.lens_count || undefined,
                order_by,
                order_dir,
            }
            const download = await camerasApi.exportCsv(base)
            downloadFile(download)
            message.success("Export successful")
        } catch (e: unknown) {
            message.error(e instanceof Error ? e.message : "Export failed")
        } finally {
            hide()
        }
    }

    if (forbidden) {
        return (
            <div className="settings-form__status settings-form__status--error">
                You do not have permission to manage cameras (admin required). Contact an administrator if you need
                access.
            </div>
        )
    }

    return (
        <ConfigProvider theme={drawerTheme}>
            {csvImport.input}
            <DataPageLayout
                title="Cameras"
                icon={Camera}
                columns={COLUMNS}
                rows={rows}
                defaultSortKey="camera_id"
                defaultSortDir="asc"
                formFields={FORM_FIELDS}
                antdThemeOverride={drawerTheme}
                loading={loading}
                serverSide={true}
                totalRows={totalRows}
                rowKey="id"
                onTableStateChange={handleTableChange}
                loadAllMatchingRows={loadAllMatchingRows}
                addDropdownItems={[
                    { key: "new", label: "New Camera", icon: <Plus size={14} />, onClick: openCreate },
                    { type: "divider" as const },
                    { key: "import", label: "Import Data", icon: <FileUp size={14} />, onClick: () => csvImport.showInstructions() },
                ]}
                addDisabled={csvImport.importing}
                allowMultiEdit={true}
                onEditCustom={handleEdit}
                onDeleteCustom={handleDelete}
                onExportCustom={handleExport}
                renderCustomActions={(selectedRows) => {
                    const selectedCameraId = selectedRows.size === 1 ? Number(Array.from(selectedRows)[0]) : undefined
                    return (
                        <Button
                            appearance="unstyled"
                            type="button"
                            className="data-btn"
                            title="Link a lens to the selected camera"
                            disabled={selectedCameraId == null || !Number.isFinite(selectedCameraId)}
                            onClick={() => selectedCameraId != null && void openRelationForm(selectedCameraId)}
                        >
                            <Link2 size={14} /> Link
                        </Button>
                    )
                }}
                onViewCustom={(selectedKeys) => void openDetail(selectedKeys[0] as number)}
            />

            <FormDrawer
                closable={false}
                title={
                    <SettingsDrawerTitle>
                        {formMode === "create" ? "New Camera" : "Edit Camera"}
                    </SettingsDrawerTitle>
                }
                open={formOpen}
                maskClosable={false}
                onClose={() => setFormOpen(false)}
                destroyOnClose
                styles={getSettingsStageDrawerStyles(isDark, SETTINGS_DRAWER_WIDTH_COMPACT)}
                extra={
                    <SettingsDrawerFormExtra
                        onClose={() => setFormOpen(false)}
                        onSave={() => void submitForm()}
                        saving={formSaving}
                    />
                }
            >
                <CustomScrollArea variant="fill">
                    <div style={{ padding: SETTINGS_DRAWER_BODY_PADDING }}>
                <Form form={form} layout="vertical" requiredMark={false} className="shared-drawer-form">
                    <Form.Item
                        name="name"
                        label={renderRequiredLabel("Name")}
                        rules={[
                            { required: true, whitespace: true, message: "Name is required" },
                            { max: 100, message: "Name must be at most 100 characters" },
                        ]}
                    >
                        <Input maxLength={100} />
                    </Form.Item>
                    <Form.Item name="version" label="Version" rules={[{ max: 100, message: "Version must be at most 100 characters" }]}>
                        <Input maxLength={100} />
                    </Form.Item>
                    <Form.Item name="brand" label="Brand" rules={[{ max: 100, message: "Brand must be at most 100 characters" }]}>
                        <Input maxLength={100} />
                    </Form.Item>
                </Form>
            </div>
                </CustomScrollArea>
            </FormDrawer>

            <FormDrawer
                closable={false}
                title={<SettingsDrawerTitle>Camera Details</SettingsDrawerTitle>}
                open={detailOpen}
                maskClosable={false}
                onClose={() => {
                    setDetailOpen(false)
                    setDetailCamera(null)
                }}
                destroyOnClose
                styles={getSettingsStageDrawerStyles(isDark, SETTINGS_DRAWER_WIDTH_COMPACT)}
                extra={
                    <SettingsDrawerCancelExtra
                        onClose={() => {
                            setDetailOpen(false)
                            setDetailCamera(null)
                        }}
                        disabled={detailLoading}
                    />
                }
            >
                <CustomScrollArea variant="fill">
                    <div style={{ padding: SETTINGS_DRAWER_BODY_PADDING }}>
                        {detailLoading ? (
                            <SettingsDetailLoading />
                        ) : detailCamera ? (
                            <Space direction="vertical" size="large" style={{ width: "100%" }}>
                                <Descriptions column={1} size="small" className="camera-settings__detail-meta" bordered>
                                    <Descriptions.Item label="ID">{detailCamera.camera_id}</Descriptions.Item>
                                    <Descriptions.Item label="UUID">{String(detailCamera.uuid)}</Descriptions.Item>
                                    <Descriptions.Item label="Name">{detailCamera.name || "-"}</Descriptions.Item>
                                    <Descriptions.Item label="Version">{detailCamera.version || "-"}</Descriptions.Item>
                                    <Descriptions.Item label="Brand">{detailCamera.brand || "-"}</Descriptions.Item>
                                </Descriptions>
                                <SettingsRelationDetailList
                                    title="Linked Lenses"
                                    fallbackLabel="Lens"
                                    emptyMessage="No lenses associated with this camera."
                                    isDark={isDark}
                                    onRemove={(lensId) => {
                                        const lens = detailCamera.lenses.find((item) => item.lens_id === lensId)
                                        confirmRemoveLens(lensId, lens?.name)
                                    }}
                                    removingId={removingLensId}
                                    items={detailCamera.lenses.map((lens) => ({
                                        id: lens.lens_id,
                                        name: lens.name,
                                        notes: lens.notes,
                                    }))}
                                />
                            </Space>
                        ) : null}
                    </div>
                </CustomScrollArea>
            </FormDrawer>

            <FormDrawer
                closable={false}
                title={<SettingsDrawerTitle>Associate Lens</SettingsDrawerTitle>}
                open={relationFormOpen}
                maskClosable={false}
                onClose={() => setRelationFormOpen(false)}
                destroyOnClose
                styles={getSettingsStageDrawerStyles(isDark, SETTINGS_DRAWER_WIDTH_COMPACT)}
                extra={
                    <SettingsDrawerFormExtra
                        onClose={() => setRelationFormOpen(false)}
                        onSave={() => void submitRelation()}
                        saving={relationSaving}
                    />
                }
            >
                <CustomScrollArea variant="fill">
                    <div style={{ padding: SETTINGS_DRAWER_BODY_PADDING }}>
                        <Form form={relationForm} layout="vertical" requiredMark={false} className="shared-drawer-form">
                            <Form.Item
                                name="lens_id"
                                label={renderRequiredLabel("Lens")}
                                rules={[{ required: true, message: "Select a lens" }]}
                            >
                                <Select
                                    className="form-drawer-select"
                                    classNames={{ popup: { root: "form-drawer-select-popup" } }}
                                    loading={relationLoading}
                                    showSearch
                                    optionFilterProp="label"
                                    placeholder="Select a lens"
                                    options={availableLenses.map((lens) => ({
                                        value: lens.lens_id,
                                        label: [lens.name || `Lens #${lens.lens_id}`, lens.brand].filter(Boolean).join(" · "),
                                    }))}
                                    notFoundContent={relationLoading ? "Loading lenses…" : "No unlinked lenses available"}
                                />
                            </Form.Item>
                            <Form.Item name="notes" label="Notes" rules={[{ max: 500, message: "Notes must be at most 500 characters" }]}>
                                <Input.TextArea rows={4} maxLength={500} showCount />
                            </Form.Item>
                        </Form>
                    </div>
                </CustomScrollArea>
            </FormDrawer>

            <BatchEditSettingsDrawer
                open={batchEditIds.length > 0}
                title={`Batch Edit Cameras (${batchEditIds.length})`}
                banner="Only modified fields are sent. Untouched fields remain unchanged for every selected camera."
                fields={CAMERA_BATCH_FIELDS}
                records={batchEditRecords}
                successLabel="camera(s)"
                onSubmit={async (updates) => {
                    const res = await camerasApi.batchUpdate({ camera_ids: batchEditIds, updates })
                    return res.updated_count
                }}
                onClose={() => {
                    setBatchEditIds([])
                    setBatchEditRecords([])
                }}
                onSuccess={() => {
                    if (tableState) handleTableChange(tableState)
                }}
            />

        </ConfigProvider>
    )
}
