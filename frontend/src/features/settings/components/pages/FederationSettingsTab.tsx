import { Input as ESInput, Button as ESButton, FormHelpIcon, Label, Tooltip } from "@/components/ui"
import { LoadingState } from "@/components/ui"
import { useCallback, useEffect, useState } from "react"
import { message, Modal, Switch } from "@/components/ui"
import { AlertCircle, HardDrive, RefreshCw } from "lucide-react"
import { ApiError } from "../../../../api/client"
import { networkApi, type NetworkSettings } from "../../../../api/endpoints/network"
import { useStorageMonitor } from "@/components/storage/StorageMonitor"
import {
    renderRequiredLabel,
    validateFederationUrl,
    validateRequiredFederationUrl,
    validateOptionalCoordRange,
    validateRequiredCoordRange,
} from "../../utils/formValidation"
import "../style/settings-forms.css"
import { formatStorageBytes, storageHealthLabel } from "../../utils/storageStatus"

type FederationField = "server_name" | "app_url" | "host_url" | "latStr" | "lonStr"

const FEDERATION_HELP = {
    server_name:
        "Display name of this instance, shown on the network map and in the node lists of other instances.",
    app_url:
        "Public address of this instance, without a trailing path (for example https://my-server.example.org). It identifies this node on the network, so it must match the URL users actually open. Changing it on a child node creates a new entry on the hub; turn Public off and save first to avoid leaving a duplicate.",
    host_url:
        "Address of the main (hub) server this instance reports to, for example https://hub.example.org. Leave empty if this instance is the hub. Do not include /index or /api.",
    latitude:
        "Position of this instance on the network map, in decimal degrees (-90 to 90). Required when Public is on.",
    longitude:
        "Position of this instance on the network map, in decimal degrees (-180 to 180). Required when Public is on.",
    public:
        "When on, this instance is listed for everyone on the hub's map and node list. When off, the hub still keeps a record but does not display it. Only name, location and aggregate counts are shared, never data, media or users.",
    secret:
        "Shared password between the hub and its child instances. It signs registration requests (and offline collection bundles) and is never sent over the network. Use the same value on every instance. Generating a new secret on the hub immediately blocks child registration and update requests until they receive the new value.",
    saveChild: "Save settings, register this node with the hub, and refresh the map.",
    saveHub: "Save federation settings for this hub.",
    sync: "Refresh the map with the latest public node list from the hub without saving changes.",
} as const

function isChildNodeConfig(appUrl: string, hostUrl: string): boolean {
    const normalizedApp = appUrl.trim().replace(/\/+$/, "")
    const normalizedHost = hostUrl.trim().replace(/\/+$/, "")
    return Boolean(normalizedApp && normalizedHost && normalizedHost !== normalizedApp)
}

function FieldHelp({ text }: { text: string }) {
    return (
        <Tooltip title={text}>
            <button type="button" className="settings-form__help" aria-label={text}>
                <FormHelpIcon size={15} />
            </button>
        </Tooltip>
    )
}

function parseOptionalCoord(s: string): number | null {
    const t = s.trim()
    if (t === "") return null
    const n = Number(t)
    return Number.isFinite(n) ? n : null
}

export function FederationSettingsTab() {
    const [loading, setLoading] = useState(true)
    const [saving, setSaving] = useState(false)
    const [syncing, setSyncing] = useState(false)
    const [forbidden, setForbidden] = useState(false)
    const [savedIsChildNode, setSavedIsChildNode] = useState(false)
    const [hubError, setHubError] = useState<{ title: string; detail: string } | null>(null)
    const { storage, loading: storageLoading, error: storageError, refresh: loadStorage } = useStorageMonitor()
    const [form, setForm] = useState({
        server_name: "",
        app_url: "",
        host_url: "",
        latStr: "",
        lonStr: "",
        shared: false,
        federation_secret: "",
    })
    const [fieldErrors, setFieldErrors] = useState<Partial<Record<FederationField, string>>>({})

    const applySettings = useCallback((d: NetworkSettings) => {
        setForm({
            server_name: d.server_name ?? "",
            app_url: d.app_url ?? "",
            host_url: d.host_url ?? "",
            latStr: d.latitude != null ? String(d.latitude) : "",
            lonStr: d.longitude != null ? String(d.longitude) : "",
            shared: Boolean(d.shared),
            federation_secret: d.federation_secret ?? "",
        })
        setSavedIsChildNode(isChildNodeConfig(d.app_url ?? "", d.host_url ?? ""))
    }, [])

    const load = useCallback(async () => {
        try {
            setLoading(true)
            setForbidden(false)
            setHubError(null)
            const res = await networkApi.getSettings()
            if (res.code !== 0 && res.code !== 200) {
                message.error(res.message || "Failed to load federation settings")
                return
            }
            if (res.data) applySettings(res.data)
        } catch (e: unknown) {
            if (e instanceof ApiError && e.status === 403) {
                setForbidden(true)
                return
            }
            message.error(e instanceof Error ? e.message : "Failed to load federation settings")
        } finally {
            setLoading(false)
        }
    }, [applySettings])

    useEffect(() => {
        void load()
    }, [load])

    const validateForm = (): boolean => {
        const nextErrors: Partial<Record<FederationField, string>> = {}
        const serverNameError = form.server_name.trim() ? null : "Server name is required"
        const appUrlError = validateRequiredFederationUrl(form.app_url, "App URL")
        const hostUrlError = validateFederationUrl(form.host_url, "Host URL")
        const validateCoord = form.shared ? validateRequiredCoordRange : validateOptionalCoordRange
        const latError = validateCoord(form.latStr, "Latitude", -90, 90)
        const lonError = validateCoord(form.lonStr, "Longitude", -180, 180)

        if (serverNameError) nextErrors.server_name = serverNameError
        if (appUrlError) nextErrors.app_url = appUrlError
        if (latError) nextErrors.latStr = latError
        if (lonError) nextErrors.lonStr = lonError

        if (hostUrlError) nextErrors.host_url = hostUrlError

        setFieldErrors(nextErrors)
        return Object.keys(nextErrors).length === 0
    }

    const updateField = <K extends keyof typeof form>(key: K, value: (typeof form)[K]) => {
        setForm((p) => ({ ...p, [key]: value }))
        const errorKey = key as FederationField
        if (fieldErrors[errorKey]) {
            setFieldErrors((prev) => {
                const next = { ...prev }
                delete next[errorKey]
                return next
            })
        }
    }

    const handleSave = async () => {
        if (!validateForm()) return

        try {
            setSaving(true)
            const res = await networkApi.updateSettings({
                server_name: form.server_name.trim(),
                app_url: form.app_url.trim(),
                host_url: form.host_url.trim(),
                latitude: parseOptionalCoord(form.latStr),
                longitude: parseOptionalCoord(form.lonStr),
                shared: form.shared,
                federation_secret: form.federation_secret.trim(),
            })
            if (res.code !== 0 && res.code !== 200) {
                message.error(res.message || "Update failed")
                return
            }
            if (res.data) applySettings(res.data)
            const registration = res.data?.registration
            if (registration?.status === "failed") {
                const reason = registration.error?.trim() || "Could not reach the hub."
                setHubError({
                    title: "Settings saved locally, but registration with the hub failed",
                    detail: reason,
                })
                message.error("Settings saved locally, but hub registration failed")
                return
            }
            setHubError(null)
            message.success(
                registration?.status === "succeeded"
                    ? "Federation settings saved and synced with hub"
                    : "Federation settings saved",
            )
        } catch (e: unknown) {
            if (e instanceof ApiError && e.status === 403) {
                message.error("Administrator access required")
                return
            }
            message.error(e instanceof Error ? e.message : "Failed to save settings")
        } finally {
            setSaving(false)
        }
    }

    const handleSync = async () => {
        try {
            setSyncing(true)
            const res = await networkApi.syncNodes()
            if (res.code !== 0 && res.code !== 200) {
                message.error(res.message || "Failed to sync nodes from the hub")
                return
            }
            if (res.data?.ok === false) {
                const reason = res.data.message?.trim() || "Could not reach the hub."
                setHubError({
                    title: "Failed to sync nodes from the hub",
                    detail: reason,
                })
                message.error("Failed to sync nodes from the hub")
                return
            }
            setHubError(null)
            const count = res.data?.synced ?? 0
            message.success(`Synced ${count} remote ${count === 1 ? "node" : "nodes"} from hub`)
        } catch (e: unknown) {
            if (e instanceof ApiError && e.status === 403) {
                message.error("Administrator access required")
                return
            }
            message.error(e instanceof Error ? e.message : "Failed to sync nodes from the hub")
        } finally {
            setSyncing(false)
        }
    }

    const handleGenerateSecret = () => {
        Modal.confirm({
            title: "Generate new federation secret?",
            content:
                "The current secret stops working immediately. All child nodes must use the new secret before they can register again.",
            okText: "Generate",
            cancelText: "Cancel",
            okButtonProps: { className: "settings-form-modal-ok" },
            cancelButtonProps: { className: "settings-form-modal-cancel" },
            onOk: async () => {
                try {
                    const res = await networkApi.generateFederationSecret()
                    if (res.code !== 0 && res.code !== 200) {
                        message.error(res.message || "Failed to generate secret")
                        return
                    }
                    message.success(res.message || "New federation secret generated")
                    if (res.data) applySettings(res.data)
                } catch (e: unknown) {
                    if (e instanceof ApiError && e.status === 403) {
                        message.error("Administrator access required")
                        return
                    }
                    message.error(e instanceof Error ? e.message : "Failed to generate secret")
                }
            },
        })
    }

    if (loading && !forbidden) {
        return <LoadingState label="Loading federation settings..." variant="inline" className="settings-form__status" />
    }

    if (forbidden) {
        return (
            <div className="settings-form__status settings-form__status--error">
                You do not have permission to view or edit federation settings (administrator required).
            </div>
        )
    }

    return (
        <div className="settings-form">
            <section className="settings-storage" aria-labelledby="server-storage-title">
                <div className="settings-storage__header">
                    <div className="settings-storage__title">
                        <HardDrive size={18} aria-hidden />
                        <h3 id="server-storage-title">Server Disk Space</h3>
                    </div>
                    <ESButton appearance="unstyled"
                        type="button"
                        className="settings-storage__refresh"
                        onClick={() => void loadStorage()}
                        disabled={storageLoading}
                    >
                        <RefreshCw size={15} aria-hidden />
                        Refresh
                    </ESButton>
                </div>

                {storageLoading ? (
                    <LoadingState label="Loading storage status..." variant="inline" size="sm" />
                ) : storageError || !storage ? (
                    <div className="settings-form__status settings-form__status--error" role="alert">
                        {storageError || "Storage status is unavailable"}
                    </div>
                ) : (
                    <div className="settings-storage__content">
                        {storage.filesystems.filter(item => item.scope === "container_root").map(item => (
                            <div key={item.scope}>
                                <strong>Container storage</strong>
                                {item.available ? <>
                                    <div className="settings-storage__summary">
                                        <span>Used: {formatStorageBytes(item.used_bytes ?? 0)} / {formatStorageBytes(item.total_bytes ?? 0)}</span>
                                        <span>Free: {formatStorageBytes(item.free_bytes ?? 0)}</span>
                                    </div>
                                    <div className="settings-storage__progress-row">
                                        <div className={`settings-storage__progress settings-storage__progress--${item.status}`}
                                            role="progressbar" aria-label={`${item.scope} disk usage`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={item.used_percent ?? 0}>
                                            <span style={{ width: `${item.used_percent ?? 0}%` }} />
                                        </div>
                                        <span className={`settings-storage__status settings-storage__status--${item.status}`}>{storageHealthLabel(item.status)}</span>
                                    </div>
                                    <div className="settings-storage__percent">{item.used_percent?.toFixed(1)}% full</div>
                                </> : <p>Storage status is unavailable</p>}
                            </div>
                        ))}
                    </div>
                )}
            </section>

            <div className="settings-form__field">
                <div className="settings-form__label-row">
                    <Label className="settings-form__label" htmlFor="fed-server-name">
                        {renderRequiredLabel("Server name")}
                    </Label>
                    <FieldHelp text={FEDERATION_HELP.server_name} />
                </div>
                <ESInput appearance="unstyled"
                    id="fed-server-name"
                    className={`settings-form__input${
                        fieldErrors.server_name ? " settings-form__input--error" : ""
                    }`}
                    type="text"
                    value={form.server_name}
                    aria-required="true"
                    onChange={(e) => updateField("server_name", e.target.value)}
                />
                {fieldErrors.server_name ? (
                    <div className="settings-form__error">{fieldErrors.server_name}</div>
                ) : null}
            </div>

            <div className="settings-form__field">
                <div className="settings-form__label-row">
                    <Label className="settings-form__label" htmlFor="fed-app-url">
                        {renderRequiredLabel("App URL")}
                    </Label>
                    <FieldHelp text={FEDERATION_HELP.app_url} />
                </div>
                <ESInput appearance="unstyled"
                    id="fed-app-url"
                    className={`settings-form__input${fieldErrors.app_url ? " settings-form__input--error" : ""}`}
                    type="url"
                    value={form.app_url}
                    aria-required="true"
                    onChange={(e) => updateField("app_url", e.target.value)}
                />
                {fieldErrors.app_url ? <div className="settings-form__error">{fieldErrors.app_url}</div> : null}
            </div>

            <div className="settings-form__field">
                <div className="settings-form__label-row">
                    <Label className="settings-form__label" htmlFor="fed-host-url">
                        Host URL
                    </Label>
                    <FieldHelp text={FEDERATION_HELP.host_url} />
                </div>
                <ESInput appearance="unstyled"
                    id="fed-host-url"
                    className={`settings-form__input${fieldErrors.host_url ? " settings-form__input--error" : ""}`}
                    type="url"
                    value={form.host_url}
                    onChange={(e) => updateField("host_url", e.target.value)}
                />
                {fieldErrors.host_url ? <div className="settings-form__error">{fieldErrors.host_url}</div> : null}
            </div>

            <div className="settings-form__grid-2">
                <div className="settings-form__field">
                    <div className="settings-form__label-row">
                        <Label className="settings-form__label" htmlFor="fed-lat">
                            {form.shared ? renderRequiredLabel("Latitude") : "Latitude"}
                        </Label>
                        <FieldHelp text={FEDERATION_HELP.latitude} />
                    </div>
                    <ESInput appearance="unstyled"
                        id="fed-lat"
                        className={`settings-form__input${fieldErrors.latStr ? " settings-form__input--error" : ""}`}
                        type="number"
                        inputMode="decimal"
                        min={-90}
                        max={90}
                        step="any"
                        value={form.latStr}
                        aria-required={form.shared}
                        onChange={(e) => updateField("latStr", e.target.value)}
                    />
                    {fieldErrors.latStr ? <div className="settings-form__error">{fieldErrors.latStr}</div> : null}
                </div>
                <div className="settings-form__field">
                    <div className="settings-form__label-row">
                        <Label className="settings-form__label" htmlFor="fed-lon">
                            {form.shared ? renderRequiredLabel("Longitude") : "Longitude"}
                        </Label>
                        <FieldHelp text={FEDERATION_HELP.longitude} />
                    </div>
                    <ESInput appearance="unstyled"
                        id="fed-lon"
                        className={`settings-form__input${fieldErrors.lonStr ? " settings-form__input--error" : ""}`}
                        type="number"
                        inputMode="decimal"
                        min={-180}
                        max={180}
                        step="any"
                        value={form.lonStr}
                        aria-required={form.shared}
                        onChange={(e) => updateField("lonStr", e.target.value)}
                    />
                    {fieldErrors.lonStr ? <div className="settings-form__error">{fieldErrors.lonStr}</div> : null}
                </div>
            </div>

            <div className="settings-form__field">
                <div className="settings-form__switch-row">
                    <span className="settings-form__label-row">
                        <span className="settings-form__label">Public</span>
                        <FieldHelp text={FEDERATION_HELP.public} />
                    </span>
                    <Switch checked={form.shared} onChange={(checked) => updateField("shared", checked)} />
                </div>
            </div>

            <div className="settings-form__field">
                <div className="settings-form__label-row">
                    <Label className="settings-form__label" htmlFor="fed-secret">
                        Federation secret
                    </Label>
                    <FieldHelp text={FEDERATION_HELP.secret} />
                </div>
                <ESInput appearance="unstyled"
                    id="fed-secret"
                    className="settings-form__input settings-form__input--mono"
                    type="text"
                    autoComplete="off"
                    spellCheck={false}
                    value={form.federation_secret}
                    onChange={(e) => updateField("federation_secret", e.target.value)}
                />
            </div>

            {hubError ? (
                <div className="settings-form__alert settings-form__alert--error" role="alert">
                    <AlertCircle size={16} aria-hidden className="settings-form__alert-icon" />
                    <div className="settings-form__alert-body">
                        <strong>{hubError.title}</strong>
                        <span>{hubError.detail}</span>
                    </div>
                </div>
            ) : null}

            <div className="settings-form__actions">
                <Tooltip
                    title={isChildNodeConfig(form.app_url, form.host_url) ? FEDERATION_HELP.saveChild : FEDERATION_HELP.saveHub}
                    trigger={["hover", "focus"]}
                >
                    <ESButton
                        appearance="unstyled"
                        type="button"
                        className="settings-form__btn-primary"
                        onClick={() => void handleSave()}
                        disabled={saving || syncing}
                    >
                        {saving ? "Saving..." : "Save"}
                    </ESButton>
                </Tooltip>
                {savedIsChildNode ? (
                    <Tooltip title={FEDERATION_HELP.sync} trigger={["hover", "focus"]}>
                        <ESButton
                            appearance="unstyled"
                            type="button"
                            className="settings-form__btn-secondary"
                            onClick={() => void handleSync()}
                            disabled={saving || syncing}
                        >
                            {syncing ? "Syncing..." : "Sync now"}
                        </ESButton>
                    </Tooltip>
                ) : null}
                <ESButton
                    appearance="unstyled"
                    type="button"
                    className="settings-form__btn-secondary"
                    onClick={handleGenerateSecret}
                    disabled={saving || syncing}
                >
                    Generate new secret
                </ESButton>
            </div>
        </div>
    )
}
