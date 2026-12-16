import { useEffect, useMemo, useState, type ReactNode } from "react"
import { Button, ConfigProvider, CustomScrollArea, FormDrawer, Input, LoadingState, Space, message } from "@/components/ui"
import { Search } from "lucide-react"

import { useAppStore } from "@/store/useAppStore"
import { useAppDefaultAntdBrandConfig } from "../../project/hooks/useAntdBrandConfig"
import { LinkChoiceControl } from "../../project/components/modals/LinkChoiceControl"
import {
    buildLinkPatchDelta,
    choicesFromBatchOptionIds,
    cycleLinkChoice,
    type LinkChoice,
} from "../../project/components/modals/linkSiteSelection"
import { isSuccessfulDrawerResponse } from "../../project/components/modals/utils/isSuccessfulDrawerResponse"
import {
    SETTINGS_DRAWER_WIDTH_COMPACT,
    SettingsDrawerTitle,
    getSettingsStageDrawerStyles,
} from "./settingsDrawerUi"
import "../../project/components/modals/styles/LinkCollectionsDrawer.css"
import "./style/camera-settings.css"

export interface DeviceAssociationOptionItem {
    id: number
    name: string
    meta?: string | null
    notes?: string | null
}

export interface DeviceAssociationLoadResult {
    options: DeviceAssociationOptionItem[]
    selectedIds: number[]
    partialIds: number[]
}

export interface DeviceAssociationSavePayload {
    targetIds: number[]
    addIds: number[]
    removeIds: number[]
    notesById: Record<number, string | null>
}

interface DeviceAssociationDrawerProps {
    open: boolean
    targetIds: number[]
    sourcePluralLabel: string
    optionLabel: string
    optionPluralLabel: string
    renderOptionIcon?: (color: string) => ReactNode
    loadOptions: (targetIds: number[]) => Promise<{
        code: number
        message?: string
        data?: DeviceAssociationLoadResult
    }>
    saveLinks: (payload: DeviceAssociationSavePayload) => Promise<{
        code: number
        message?: string
    }>
    onClose: () => void
    onSuccess?: () => void
}

function normalizeNote(value: string | null | undefined): string | null {
    const trimmed = (value ?? "").trim()
    return trimmed ? trimmed : null
}

export function DeviceAssociationDrawer({
    open,
    targetIds,
    sourcePluralLabel,
    optionLabel,
    optionPluralLabel,
    renderOptionIcon,
    loadOptions,
    saveLinks,
    onClose,
    onSuccess,
}: DeviceAssociationDrawerProps) {
    const isDark = useAppStore((s) => s.effectiveTheme === "dark")
    const drawerTheme = useAppDefaultAntdBrandConfig(isDark)
    const [loading, setLoading] = useState(false)
    const [saving, setSaving] = useState(false)
    const [searchQuery, setSearchQuery] = useState("")
    const [options, setOptions] = useState<DeviceAssociationOptionItem[]>([])
    const [choices, setChoices] = useState<Record<number, LinkChoice>>({})
    const [initialChoices, setInitialChoices] = useState<Record<number, LinkChoice>>({})
    const [notesById, setNotesById] = useState<Record<number, string>>({})
    const [initialNotesById, setInitialNotesById] = useState<Record<number, string | null>>({})

    const normalizedTargetIds = useMemo(
        () =>
            Array.from(
                new Set(
                    targetIds
                        .map((id) => Number(id))
                        .filter((id) => Number.isFinite(id) && id > 0),
                ),
            ),
        [targetIds],
    )
    const targetKey = normalizedTargetIds.join(",")
    const isBatch = normalizedTargetIds.length > 1

    useEffect(() => {
        if (!open || !targetKey) {
            if (!open) {
                setOptions([])
                setChoices({})
                setInitialChoices({})
                setNotesById({})
                setInitialNotesById({})
                setSearchQuery("")
                setLoading(false)
            }
            return
        }

        let cancelled = false
        const requestIds = targetKey.split(",").map(Number)

        const fetchOptions = async () => {
            setLoading(true)
            setSearchQuery("")
            try {
                const res = await loadOptions(requestIds)
                if (cancelled) return
                if (res.code !== 0 && res.code !== 200) {
                    message.error(res.message || `Failed to load ${optionPluralLabel.toLowerCase()}`)
                    setOptions([])
                    setChoices({})
                    setInitialChoices({})
                    setNotesById({})
                    setInitialNotesById({})
                    return
                }
                const loaded = res.data
                const nextOptions = loaded?.options ?? []
                const knownIds = nextOptions.map((item) => item.id)
                const nextChoices = choicesFromBatchOptionIds(
                    knownIds,
                    loaded?.selectedIds ?? [],
                    loaded?.partialIds ?? [],
                )
                const nextNotes: Record<number, string> = {}
                const nextInitialNotes: Record<number, string | null> = {}
                for (const item of nextOptions) {
                    const normalized = normalizeNote(item.notes)
                    nextInitialNotes[item.id] = normalized
                    if (normalized) {
                        nextNotes[item.id] = normalized
                    }
                }
                setOptions(nextOptions)
                setChoices(nextChoices)
                setInitialChoices(nextChoices)
                setNotesById(nextNotes)
                setInitialNotesById(nextInitialNotes)
            } catch (error: unknown) {
                if (cancelled) return
                message.error(
                    error instanceof Error ? error.message : `Failed to load ${optionPluralLabel.toLowerCase()}`,
                )
                setOptions([])
                setChoices({})
                setInitialChoices({})
                setNotesById({})
                setInitialNotesById({})
            } finally {
                if (!cancelled) setLoading(false)
            }
        }

        void fetchOptions()
        return () => {
            cancelled = true
        }
    }, [open, targetKey, loadOptions, optionPluralLabel])

    const filteredOptions = useMemo(() => {
        const q = searchQuery.trim().toLowerCase()
        if (!q) return options
        return options.filter((item) => {
            const haystack = [item.name, item.meta, notesById[item.id]].filter(Boolean).join(" ").toLowerCase()
            return haystack.includes(q)
        })
    }, [options, searchQuery, notesById])

    const counts = useMemo(() => {
        let linked = 0
        let partial = 0
        for (const item of options) {
            const choice = choices[item.id] ?? "none"
            if (choice === "all") linked += 1
            else if (choice === "keep") partial += 1
        }
        return { linked, partial }
    }, [options, choices])

    const cycleOption = (id: number) => {
        const initial = initialChoices[id] ?? "none"
        const nextChoice = cycleLinkChoice(choices[id] ?? initial, initial)
        setChoices((prev) => ({ ...prev, [id]: nextChoice }))
    }

    const handleSave = async () => {
        if (normalizedTargetIds.length === 0 || loading) return
        const knownIds = options.map((item) => item.id)
        const { addIds, removeIds } = buildLinkPatchDelta(initialChoices, choices, knownIds)

        const changedNotes: Record<number, string | null> = {}
        if (!isBatch) {
            const addedSet = new Set(addIds)
            for (const item of options) {
                if ((choices[item.id] ?? "none") !== "all") continue
                const currentNote = normalizeNote(notesById[item.id])
                const initialNote = initialNotesById[item.id] ?? null
                if (addedSet.has(item.id)) {
                    if (currentNote !== null) {
                        changedNotes[item.id] = currentNote
                    }
                } else if (currentNote !== initialNote) {
                    changedNotes[item.id] = currentNote
                }
            }
        }

        if (addIds.length === 0 && removeIds.length === 0 && Object.keys(changedNotes).length === 0) {
            onClose()
            return
        }

        setSaving(true)
        try {
            const res = await saveLinks({
                targetIds: normalizedTargetIds,
                addIds,
                removeIds,
                notesById: changedNotes,
            })
            if (!isSuccessfulDrawerResponse(res.code, res.message)) {
                message.error(res.message || "Update failed")
                return
            }
            message.success(
                isBatch
                    ? `${optionPluralLabel} updated for ${normalizedTargetIds.length} ${sourcePluralLabel.toLowerCase()}`
                    : `${optionLabel} associations updated`,
            )
            onSuccess?.()
            onClose()
        } catch (error: unknown) {
            message.error(error instanceof Error ? error.message : "Update failed")
        } finally {
            setSaving(false)
        }
    }

    const handleClose = () => {
        if (!saving) onClose()
    }

    const brandColor = (drawerTheme.token?.colorPrimary as string) || "var(--brand)"

    return (
        <ConfigProvider theme={drawerTheme}>
            <FormDrawer
                rootClassName="link-collections-drawer"
                maskClosable={false}
                closable={false}
                title={
                    <SettingsDrawerTitle>
                        {isBatch
                            ? `Link ${normalizedTargetIds.length} ${sourcePluralLabel} to ${optionPluralLabel}`
                            : `Link ${optionPluralLabel}`}
                    </SettingsDrawerTitle>
                }
                placement="right"
                open={open}
                onClose={handleClose}
                destroyOnClose
                styles={getSettingsStageDrawerStyles(isDark, SETTINGS_DRAWER_WIDTH_COMPACT)}
                extra={
                    <Space>
                        <Button onClick={handleClose} disabled={saving}>
                            Cancel
                        </Button>
                        <Button
                            type="primary"
                            loading={saving}
                            disabled={loading}
                            onClick={() => void handleSave()}
                        >
                            Save
                        </Button>
                    </Space>
                }
            >
                <CustomScrollArea variant="fill">
                    <div style={{ padding: "16px" }}>
                        {loading ? (
                            <LoadingState
                                label={`Loading ${optionPluralLabel.toLowerCase()}...`}
                                variant="inline"
                                className="link-collections-loading"
                            />
                        ) : options.length === 0 ? (
                            <div className="project-link-empty">
                                No {optionPluralLabel.toLowerCase()} available
                            </div>
                        ) : (
                            <>
                                <div className="device-assoc-toolbar">
                                    <Input
                                        allowClear
                                        value={searchQuery}
                                        onChange={(e) => setSearchQuery(e.target.value)}
                                        placeholder={`Filter ${optionPluralLabel.toLowerCase()}...`}
                                        prefix={<Search size={14} style={{ color: "var(--text-muted)" }} />}
                                        aria-label={`Filter ${optionPluralLabel.toLowerCase()}`}
                                    />
                                    <div className="device-assoc-summary">
                                        <span>
                                            {counts.linked} linked
                                            {counts.partial > 0 ? ` · ${counts.partial} partial` : ""}
                                        </span>
                                        <span>
                                            {filteredOptions.length} / {options.length}
                                        </span>
                                    </div>
                                </div>
                                {filteredOptions.length === 0 ? (
                                    <div className="project-link-empty">
                                        No matching {optionPluralLabel.toLowerCase()}
                                    </div>
                                ) : (
                                    filteredOptions.map((item) => {
                                        const choice = choices[item.id] ?? "none"
                                        const showNotesInput = !isBatch && choice === "all"
                                        return (
                                            <div
                                                key={item.id}
                                                className="collection-item project-link-item device-assoc-item"
                                                onClick={() => cycleOption(item.id)}
                                            >
                                                <div className="device-assoc-row-main">
                                                    <span
                                                        className="project-link-control"
                                                        onClick={(e) => e.stopPropagation()}
                                                    >
                                                        <LinkChoiceControl
                                                            choice={choice}
                                                            label={item.name}
                                                            entityLabel={sourcePluralLabel.toLowerCase()}
                                                            onCycle={() => cycleOption(item.id)}
                                                        />
                                                    </span>
                                                    {renderOptionIcon ? renderOptionIcon(brandColor) : null}
                                                    <div className="device-assoc-label-group">
                                                        <span className="collection-name" title={item.name}>
                                                            {item.name}
                                                        </span>
                                                        {item.meta ? (
                                                            <span className="device-assoc-meta" title={item.meta}>
                                                                {item.meta}
                                                            </span>
                                                        ) : null}
                                                    </div>
                                                </div>
                                                {showNotesInput ? (
                                                    <div
                                                        className="device-assoc-notes-wrap"
                                                        onClick={(e) => e.stopPropagation()}
                                                    >
                                                        <Input
                                                            size="small"
                                                            className="device-assoc-notes-input"
                                                            maxLength={500}
                                                            placeholder="Notes (optional)"
                                                            aria-label={`Notes for ${item.name}`}
                                                            value={notesById[item.id] ?? ""}
                                                            onChange={(e) => {
                                                                const value = e.target.value
                                                                setNotesById((prev) => ({
                                                                    ...prev,
                                                                    [item.id]: value,
                                                                }))
                                                            }}
                                                        />
                                                    </div>
                                                ) : null}
                                            </div>
                                        )
                                    })
                                )}
                            </>
                        )}
                    </div>
                </CustomScrollArea>
            </FormDrawer>
        </ConfigProvider>
    )
}
