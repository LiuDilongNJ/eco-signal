/**
 * LinkCollectionToProjectsDrawer - Link one or more collections to manageable projects.
 * When multiple collections are selected, projects linked to a subset display as a bracketed check;
 * untouched items remain unchanged on save, and clicking cycles through link all, unlink all, and keep.
 */

import { useEffect, useState } from "react"
import { Button, ConfigProvider, CustomScrollArea, FormDrawer, LoadingState, Space, message } from "@/components/ui"
import { Folder } from "lucide-react"

import { useAppStore } from "@/store/useAppStore"
import { useAntdBrandConfig } from "../../hooks/useAntdBrandConfig"
import {
    collectionsApi,
    type CollectionLinkProjectOption,
} from "../../../../api/endpoints/collections"
import { isSuccessfulDrawerResponse } from "./utils/isSuccessfulDrawerResponse"
import { LinkChoiceControl } from "./LinkChoiceControl"
import {
    buildLinkPatchDelta,
    choicesFromBatchOptionIds,
    cycleLinkChoice,
    type LinkChoice,
} from "./linkSiteSelection"
import "./styles/LinkCollectionsDrawer.css"

interface LinkCollectionToProjectsDrawerProps {
    open: boolean
    collectionIds: number[]
    projectId: number | null
    onClose: () => void
    onSuccess?: () => void
}

export function LinkCollectionToProjectsDrawer({
    open,
    collectionIds,
    projectId,
    onClose,
    onSuccess,
}: LinkCollectionToProjectsDrawerProps) {
    const isDark = useAppStore((s) => s.effectiveTheme === "dark")
    const antdAppTheme = useAntdBrandConfig(isDark)
    const [loading, setLoading] = useState(false)
    const [saving, setSaving] = useState(false)
    const [projects, setProjects] = useState<CollectionLinkProjectOption[]>([])
    const [projectChoices, setProjectChoices] = useState<Record<number, LinkChoice>>({})
    const [initialProjectChoices, setInitialProjectChoices] = useState<Record<number, LinkChoice>>({})

    const targetCollectionIds = Array.from(
        new Set(
            collectionIds
                .map((id) => Number(id))
                .filter((id) => Number.isFinite(id) && id > 0),
        ),
    )
    const collectionKey = targetCollectionIds.join(",")
    const isBatch = targetCollectionIds.length > 1

    useEffect(() => {
        if (!open || !collectionKey) {
            if (!open) {
                setProjects([])
                setProjectChoices({})
                setInitialProjectChoices({})
                setLoading(false)
            }
            return
        }
        let cancelled = false
        const requestIds = collectionKey.split(",").map(Number)

        const fetchData = async () => {
            setLoading(true)
            try {
                const params =
                    projectId != null && Number.isFinite(projectId) && projectId > 0
                        ? { project_id: Number(projectId) }
                        : undefined
                const res = await collectionsApi.getProjectLinkOptions(requestIds, params)
                if (cancelled) return

                if (res.code !== 0 && res.code !== 200) {
                    message.error(res.message || "Failed to fetch link data")
                    setProjects([])
                    setProjectChoices({})
                    setInitialProjectChoices({})
                    return
                }

                const nextProjects = res.data?.projects ?? []
                const allProjectIds = nextProjects.map((project) => project.project_id)
                const selectedIds = res.data?.selected_project_ids ?? []
                const partialIds = res.data?.partial_project_ids ?? []
                const nextChoices = choicesFromBatchOptionIds(
                    allProjectIds,
                    selectedIds,
                    partialIds,
                )

                setProjects(nextProjects)
                setProjectChoices(nextChoices)
                setInitialProjectChoices(nextChoices)
            } catch (error) {
                if (cancelled) return
                console.error("Failed to fetch collection project link options:", error)
                message.error("Failed to fetch link data")
                setProjects([])
                setProjectChoices({})
                setInitialProjectChoices({})
            } finally {
                if (!cancelled) setLoading(false)
            }
        }

        void fetchData()
        return () => {
            cancelled = true
        }
    }, [open, collectionKey, projectId])

    const cycleProject = (id: number) => {
        const initial = initialProjectChoices[id] ?? "none"
        const nextChoice = cycleLinkChoice(projectChoices[id] ?? initial, initial)
        setProjectChoices((prev) => ({ ...prev, [id]: nextChoice }))
    }

    const handleSave = async () => {
        if (targetCollectionIds.length === 0 || loading) return
        const allProjectIds = projects.map((project) => project.project_id)
        const { addIds, removeIds } = buildLinkPatchDelta(
            initialProjectChoices,
            projectChoices,
            allProjectIds,
        )
        if (addIds.length === 0 && removeIds.length === 0) {
            onClose()
            return
        }

        setSaving(true)
        try {
            const res = await collectionsApi.patchCollectionProjects(targetCollectionIds, {
                add_project_ids: addIds,
                remove_project_ids: removeIds,
            })
            if (!isSuccessfulDrawerResponse(res.code, res.message)) {
                message.error(res.message || "Update failed")
                return
            }
            message.success(
                isBatch
                    ? `Links updated for ${targetCollectionIds.length} collections`
                    : res.message || "Links updated successfully",
            )
            onSuccess?.()
            onClose()
        } catch (error: any) {
            console.error("Save collection project links error:", error)
            message.error(error?.message || "Update failed")
        } finally {
            setSaving(false)
        }
    }

    const handleClose = () => {
        if (!saving) onClose()
    }

    return (
        <ConfigProvider theme={antdAppTheme}>
            <FormDrawer
                rootClassName="link-collections-drawer"
                maskClosable={false}
                closable={false}
                title={
                    <span>
                        {isBatch
                            ? `Link ${targetCollectionIds.length} Collections to Projects`
                            : "Link Collection to Projects"}
                    </span>
                }
                placement="right"
                open={open}
                onClose={handleClose}
                styles={{
                    wrapper: {
                        width: 480,
                    },
                    header: {
                        background: isDark ? "var(--bg-surface)" : undefined,
                        borderBottomColor: isDark ? "var(--border-color)" : undefined,
                        color: "var(--text-main)",
                    },
                    body: {
                        background: isDark ? "var(--bg-surface)" : undefined,
                        padding: 0,
                        overflow: "hidden",
                    },
                    mask: {
                        backdropFilter: "blur(4px)",
                    },
                }}
                extra={
                    <Space>
                        <Button onClick={handleClose} disabled={saving}>Cancel</Button>
                        <Button
                            type="primary"
                            loading={saving}
                            disabled={loading}
                            onClick={handleSave}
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
                                label="Loading projects..."
                                variant="inline"
                                className="link-collections-loading"
                            />
                        ) : projects.length === 0 ? (
                            <div className="project-link-empty">No manageable projects available</div>
                        ) : (
                            projects.map((project) => (
                                <div
                                    key={project.project_id}
                                    className="collection-item project-link-item"
                                    onClick={() => cycleProject(project.project_id)}
                                >
                                    <span
                                        className="project-link-control"
                                        onClick={(e) => e.stopPropagation()}
                                    >
                                        <LinkChoiceControl
                                            choice={projectChoices[project.project_id] ?? "none"}
                                            label={project.name}
                                            entityLabel="collections"
                                            onCycle={() => cycleProject(project.project_id)}
                                        />
                                    </span>
                                    <Folder
                                        size={16}
                                        color={antdAppTheme.token?.colorPrimary as string}
                                        fill={`${antdAppTheme.token?.colorPrimary}44`}
                                        style={{ flexShrink: 0 }}
                                    />
                                    <span className="collection-name" title={project.name}>{project.name}</span>
                                    {project.is_current ? (
                                        <span className="project-link-badge project-link-badge--current">
                                            Current
                                        </span>
                                    ) : null}
                                    {!project.public ? (
                                        <span className="project-link-badge project-link-badge--private">
                                            Private
                                        </span>
                                    ) : null}
                                </div>
                            ))
                        )}
                    </div>
                </CustomScrollArea>
            </FormDrawer>
        </ConfigProvider>
    )
}
