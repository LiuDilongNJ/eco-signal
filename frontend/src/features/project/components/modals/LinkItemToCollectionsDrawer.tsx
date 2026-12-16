/**
 * LinkItemToCollectionsDrawer - 关联媒体到集合抽屉组件。
 * 多选时，只有部分媒体已关联的集合显示为括号内的勾；不点击则增量更新时忽略该项，
 * 点击在“全部关联”、“全部取消”和“保持原样”之间循环。
 */

import { useEffect, useState } from "react"
import { Button, Collapse, ConfigProvider, CustomScrollArea, FormDrawer, LoadingState, Space, message } from "@/components/ui"
import { ChevronDown, Folder } from "lucide-react"

import { useAppStore } from "@/store/useAppStore"
import { useAntdBrandConfig } from "../../hooks/useAntdBrandConfig"
import { mediaApi } from "../../../../api/endpoints/media"
import { isSuccessfulDrawerResponse } from "./utils/isSuccessfulDrawerResponse"
import { LinkChoiceControl } from "./LinkChoiceControl"
import {
    buildCollectionLinkTree,
    buildLinkPatchDelta,
    choicesFromBatchOptionIds,
    cycleLinkChoice,
    type LinkChoice,
    type ProjectTreeItem,
    type RawLinkOptionsData,
} from "./linkSiteSelection"
import "./styles/LinkCollectionsDrawer.css"

const { Panel } = Collapse

interface LinkItemToCollectionsDrawerProps {
    open: boolean
    mediaId: number | null
    mediaIds?: number[]
    projectId: number | null
    onClose: () => void
    onSuccess?: () => void
}

export function LinkItemToCollectionsDrawer({
    open,
    mediaId,
    mediaIds,
    projectId,
    onClose,
    onSuccess,
}: LinkItemToCollectionsDrawerProps) {
    const isDark = useAppStore((s) => s.effectiveTheme === "dark")
    const antdAppTheme = useAntdBrandConfig(isDark)
    const [loading, setLoading] = useState(false)
    const [saving, setSaving] = useState(false)
    const [treeData, setTreeData] = useState<ProjectTreeItem[]>([])
    const [collectionChoices, setCollectionChoices] = useState<Record<number, LinkChoice>>({})
    const [initialCollectionChoices, setInitialCollectionChoices] = useState<Record<number, LinkChoice>>({})
    const [activeKeys, setActiveKeys] = useState<(string | number)[]>([])
    const targetMediaIds = Array.from(
        new Set(
            (mediaIds?.length ? mediaIds : mediaId != null ? [mediaId] : [])
                .map((id) => Number(id))
                .filter((id) => Number.isFinite(id) && id > 0),
        ),
    )
    const mediaKey = targetMediaIds.join(",")
    const isBatch = targetMediaIds.length > 1

    useEffect(() => {
        if (!open || !mediaKey || !projectId) {
            if (!open) {
                setTreeData([])
                setCollectionChoices({})
                setInitialCollectionChoices({})
                setActiveKeys([])
                setLoading(false)
            }
            return
        }
        let cancelled = false
        const requestIds = mediaKey.split(",").map(Number)

        const fetchData = async () => {
            setLoading(true)
            try {
                const res = await mediaApi.getBatchCollectionLinkOptions(requestIds, {
                    project_id: Number(projectId),
                })
                if (cancelled) return

                if (res.code !== 0 && res.code !== 200) {
                    message.error(res.message || "Failed to fetch link data")
                    setTreeData([])
                    return
                }

                const parsed = buildCollectionLinkTree((res.data || {}) as RawLinkOptionsData)
                const allCollectionIds = parsed.treeData.flatMap((project) =>
                    project.collections.map((collection) => collection.id),
                )
                const nextChoices = choicesFromBatchOptionIds(
                    allCollectionIds,
                    parsed.selectedCollectionIds,
                    parsed.partialCollectionIds,
                )

                setTreeData(parsed.treeData)
                setCollectionChoices(nextChoices)
                setInitialCollectionChoices(nextChoices)
                setActiveKeys(
                    parsed.treeData
                        .filter((project) =>
                            project.collections.some((collection) => nextChoices[collection.id] !== "none"),
                        )
                        .map((project) => project.id),
                )
            } catch (error) {
                if (cancelled) return
                console.error("Failed to fetch link data:", error)
                message.error("Failed to fetch link data")
            } finally {
                if (!cancelled) setLoading(false)
            }
        }

        void fetchData()
        return () => {
            cancelled = true
        }
    }, [open, mediaKey, projectId])

    const cycleCollection = (id: number) => {
        const initial = initialCollectionChoices[id] ?? "none"
        const nextChoice = cycleLinkChoice(collectionChoices[id] ?? initial, initial)
        setCollectionChoices((prev) => ({ ...prev, [id]: nextChoice }))
    }

    const handleSave = async () => {
        if (targetMediaIds.length === 0 || !projectId || loading) return
        const allCollectionIds = treeData.flatMap((project) =>
            project.collections.map((collection) => collection.id),
        )
        const { addIds, removeIds } = buildLinkPatchDelta(
            initialCollectionChoices,
            collectionChoices,
            allCollectionIds,
        )
        if (addIds.length === 0 && removeIds.length === 0) {
            onClose()
            return
        }

        setSaving(true)
        try {
            const res = await mediaApi.patchMediaCollectionLinks(targetMediaIds, projectId, {
                add_collection_ids: addIds,
                remove_collection_ids: removeIds,
            })
            if (!isSuccessfulDrawerResponse(res.code, res.message)) {
                message.error(res.message || "Update failed")
                return
            }
            message.success(
                isBatch
                    ? `Links updated for ${targetMediaIds.length} items`
                    : res.message || "Links updated successfully",
            )
            onSuccess?.()
            onClose()
        } catch (error: any) {
            console.error("Save link collections error:", error)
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
                title={<span>{isBatch ? `Link ${targetMediaIds.length} Items to Collections` : "Link Item to Collections"}</span>}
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
                            <LoadingState label="Loading collections..." variant="inline" className="link-collections-loading" />
                        ) : treeData.length === 0 ? (
                            <div className="project-link-empty">No manageable collections available</div>
                        ) : (
                            <Collapse
                                ghost
                                expandIcon={({ isActive }) => (
                                    <ChevronDown
                                        size={14}
                                        style={{
                                            transform: isActive ? "rotate(0deg)" : "rotate(-90deg)",
                                            transition: "0.2s",
                                        }}
                                    />
                                )}
                                className="link-collapse"
                                activeKey={activeKeys}
                                onChange={(keys) => setActiveKeys(Array.isArray(keys) ? keys : [keys])}
                            >
                                {treeData.map((project) => (
                                    <Panel
                                        header={
                                            <div className="link-collapse-header-row">
                                                <Folder
                                                    size={16}
                                                    color={antdAppTheme.token?.colorPrimary as string}
                                                    fill={`${antdAppTheme.token?.colorPrimary}44`}
                                                    style={{ flexShrink: 0 }}
                                                />
                                                <span className="link-collapse-header-name" title={project.name}>
                                                    {project.name}
                                                </span>
                                                {project.isCurrent ? (
                                                    <span className="project-link-badge project-link-badge--current">
                                                        Current
                                                    </span>
                                                ) : null}
                                            </div>
                                        }
                                        key={project.id}
                                    >
                                        {project.collections.map((col) => (
                                            <div
                                                key={col.id}
                                                className="collection-item"
                                                onClick={() => cycleCollection(col.id)}
                                            >
                                                <span
                                                    className="project-link-control"
                                                    onClick={(e) => e.stopPropagation()}
                                                >
                                                    <LinkChoiceControl
                                                        choice={collectionChoices[col.id] ?? "none"}
                                                        label={col.name}
                                                        entityLabel="items"
                                                        onCycle={() => cycleCollection(col.id)}
                                                    />
                                                </span>
                                                <span className="collection-name" title={col.name}>
                                                    {col.name}
                                                </span>
                                            </div>
                                        ))}
                                    </Panel>
                                ))}
                            </Collapse>
                        )}
                    </div>
                </CustomScrollArea>
            </FormDrawer>
        </ConfigProvider>
    )
}
