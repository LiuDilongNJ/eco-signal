/**
 * LinkSiteToCollectionsDrawer - 将站点关联到「项目」和/或「具体集合」。
 * - 勾选项目：同时勾选该项目下全部集合；项目级关联（site_project）覆盖未来新建集合。
 * - 勾选/取消集合：若某项目下全部集合已勾选则勾选项目；若取消任一集合则取消项目勾选。
 * - 取消项目：同时取消该项目下全部集合勾选。
 * - 多选时，只有部分站点已关联的项目/集合显示为括号内的勾。不点击则增量更新时忽略该项，原有关联保持不变；
 *   点击在“全部关联”和“全部取消”之间循环，若原本是部分关联，再点一次回到忽略。
 */

import { useEffect, useState } from "react"
import { Button, Collapse, ConfigProvider, CustomScrollArea, FormDrawer, LoadingState, Space, message } from "@/components/ui"
import { ChevronDown, Folder } from "lucide-react"

import { useAppStore } from "@/store/useAppStore"
import { useAntdBrandConfig } from "../../hooks/useAntdBrandConfig"
import { sitesApi } from "../../../../api/endpoints/sites"
import { isSuccessfulDrawerResponse } from "./utils/isSuccessfulDrawerResponse"
import { LinkChoiceControl } from "./LinkChoiceControl"
import {
    buildCollectionLinkTree,
    buildLinkPatchDelta,
    cascadeCollectionChoices,
    choicesFromBatchOptionIds,
    cycleLinkChoice,
    projectChoiceFromCollections,
    type LinkChoice,
    type ProjectTreeItem,
    type RawLinkOptionsData,
} from "./linkSiteSelection"
import "./styles/LinkCollectionsDrawer.css"

const { Panel } = Collapse

function syncProjectCollectionSelection(
    tree: ProjectTreeItem[],
    collectionIds: number[],
    projectIds: number[],
): { collectionIds: number[]; projectIds: number[] } {
    const collectionSet = new Set(collectionIds)
    const projectSet = new Set(projectIds)

    for (const project of tree) {
        if (project.id <= 0 || project.collections.length === 0) continue
        const collectionIdList = project.collections.map((c) => c.id)
        if (projectSet.has(project.id)) {
            for (const id of collectionIdList) collectionSet.add(id)
            continue
        }
        if (collectionIdList.every((id) => collectionSet.has(id))) {
            projectSet.add(project.id)
        }
    }

    return {
        collectionIds: Array.from(collectionSet),
        projectIds: Array.from(projectSet),
    }
}

interface LinkSiteToCollectionsDrawerProps {
    open: boolean
    siteIds: number[]
    projectId: number | null
    onClose: () => void
    onSuccess?: () => void
}

export function LinkSiteToCollectionsDrawer({
    open,
    siteIds,
    projectId,
    onClose,
    onSuccess,
}: LinkSiteToCollectionsDrawerProps) {
    const isDark = useAppStore((s) => s.effectiveTheme === "dark")
    const drawerTheme = useAntdBrandConfig(isDark)
    const [loading, setLoading] = useState(false)
    const [saving, setSaving] = useState(false)
    const [treeData, setTreeData] = useState<ProjectTreeItem[]>([])
    const [collectionChoices, setCollectionChoices] = useState<Record<number, LinkChoice>>({})
    const [projectChoices, setProjectChoices] = useState<Record<number, LinkChoice>>({})
    const [initialCollectionChoices, setInitialCollectionChoices] = useState<Record<number, LinkChoice>>({})
    const [initialProjectChoices, setInitialProjectChoices] = useState<Record<number, LinkChoice>>({})
    const [activeKeys, setActiveKeys] = useState<(string | number)[]>([])
    const targetSiteIds = Array.from(new Set(siteIds.filter((siteId) => siteId > 0)))
    const siteKey = targetSiteIds.join(",")
    const isBatch = targetSiteIds.length > 1

    useEffect(() => {
        if (!open || !siteKey || !projectId) {
            if (!open) {
                setTreeData([])
                setCollectionChoices({})
                setProjectChoices({})
                setInitialCollectionChoices({})
                setInitialProjectChoices({})
                setActiveKeys([])
                setLoading(false)
            }
            return
        }
        let cancelled = false
        const requestIds = siteKey.split(",").map(Number)

        const fetchData = async () => {
            setLoading(true)
            try {
                const res = await sitesApi.getBatchLinkOptions(requestIds, { project_id: Number(projectId) })
                if (cancelled) return

                if (res.code !== 0 && res.code !== 200) {
                    message.error(res.message || "Failed to load link data")
                    setTreeData([])
                    return
                }

                const rawData = (res.data || {}) as RawLinkOptionsData
                const parsed = buildCollectionLinkTree(rawData)
                const allCollectionIds = parsed.treeData.flatMap((project) =>
                    project.collections.map((collection) => collection.id),
                )
                const allProjectIds = parsed.treeData
                    .filter((project) => project.id > 0)
                    .map((project) => project.id)

                let nextCollectionChoices = choicesFromBatchOptionIds(
                    allCollectionIds,
                    parsed.selectedCollectionIds,
                    parsed.partialCollectionIds,
                )
                let nextProjectChoices = choicesFromBatchOptionIds(
                    allProjectIds,
                    parsed.selectedProjectIds,
                    parsed.partialProjectIds,
                )

                if (requestIds.length === 1) {
                    const synced = syncProjectCollectionSelection(
                        parsed.treeData,
                        parsed.selectedCollectionIds,
                        parsed.selectedProjectIds,
                    )
                    nextCollectionChoices = choicesFromBatchOptionIds(allCollectionIds, synced.collectionIds, [])
                    nextProjectChoices = choicesFromBatchOptionIds(allProjectIds, synced.projectIds, [])
                }

                setTreeData(parsed.treeData)
                setCollectionChoices(nextCollectionChoices)
                setProjectChoices(nextProjectChoices)
                setInitialCollectionChoices(nextCollectionChoices)
                setInitialProjectChoices(nextProjectChoices)
                setActiveKeys(
                    parsed.treeData
                        .filter((project) => {
                            const projectLinked = project.id > 0 && nextProjectChoices[project.id] !== "none"
                            const collectionLinked = project.collections.some(
                                (collection) => nextCollectionChoices[collection.id] !== "none",
                            )
                            return projectLinked || collectionLinked
                        })
                        .map((project) => project.id),
                )
            } catch (error) {
                if (cancelled) return
                console.error("Failed to fetch link data:", error)
                message.error("Failed to load link data")
            } finally {
                if (!cancelled) setLoading(false)
            }
        }

        void fetchData()
        return () => {
            cancelled = true
        }
    }, [open, siteKey, projectId])

    const cycleCollection = (id: number) => {
        const initial = initialCollectionChoices[id] ?? "none"
        const nextChoice = cycleLinkChoice(collectionChoices[id] ?? initial, initial)
        const nextCollections = { ...collectionChoices, [id]: nextChoice }
        setCollectionChoices(nextCollections)

        const parentProject = treeData.find(
            (project) => project.id > 0 && project.collections.some((collection) => collection.id === id),
        )
        if (!parentProject) return
        const childChoices = parentProject.collections.map(
            (collection) => nextCollections[collection.id] ?? initialCollectionChoices[collection.id] ?? "none",
        )
        const initialChildChoices = parentProject.collections.map(
            (collection) => initialCollectionChoices[collection.id] ?? "none",
        )
        const currentProject = projectChoices[parentProject.id] ?? initialProjectChoices[parentProject.id] ?? "none"
        const initialProject = initialProjectChoices[parentProject.id] ?? "none"
        setProjectChoices({
            ...projectChoices,
            [parentProject.id]: projectChoiceFromCollections(
                childChoices,
                currentProject,
                nextChoice,
                initialProject,
                initialChildChoices,
            ),
        })
    }

    const cycleProject = (projectNumericId: number) => {
        if (projectNumericId < 0) return
        const project = treeData.find((item) => item.id === projectNumericId)
        if (!project) return
        const initial = initialProjectChoices[projectNumericId] ?? "none"
        const nextChoice = cycleLinkChoice(projectChoices[projectNumericId] ?? initial, initial)
        setProjectChoices({ ...projectChoices, [projectNumericId]: nextChoice })
        if (project.collections.length > 0) {
            setCollectionChoices({
                ...collectionChoices,
                ...cascadeCollectionChoices(
                    nextChoice,
                    project.collections.map((collection) => collection.id),
                    initialCollectionChoices,
                ),
            })
        }
        if (nextChoice === "all") {
            setActiveKeys((prev) => (prev.includes(projectNumericId) ? prev : [...prev, projectNumericId]))
        }
    }

    const handleSave = async () => {
        if (targetSiteIds.length === 0 || !projectId || loading) return
        const allCollectionIds = treeData.flatMap((project) =>
            project.collections.map((collection) => collection.id),
        )
        const allProjectIds = treeData.filter((project) => project.id > 0).map((project) => project.id)
        const collectionDelta = buildLinkPatchDelta(initialCollectionChoices, collectionChoices, allCollectionIds)
        const projectDelta = buildLinkPatchDelta(initialProjectChoices, projectChoices, allProjectIds)

        if (
            collectionDelta.addIds.length === 0 &&
            collectionDelta.removeIds.length === 0 &&
            projectDelta.addIds.length === 0 &&
            projectDelta.removeIds.length === 0
        ) {
            onClose()
            return
        }

        setSaving(true)
        try {
            const res = await sitesApi.patchSiteCollections(targetSiteIds, Number(projectId), {
                add_collection_ids: collectionDelta.addIds,
                remove_collection_ids: collectionDelta.removeIds,
                add_project_ids: projectDelta.addIds,
                remove_project_ids: projectDelta.removeIds,
            })
            if (!isSuccessfulDrawerResponse(res.code, res.message)) {
                message.error(res.message || "Update failed")
                return
            }
            message.success(isBatch ? `Links updated for ${targetSiteIds.length} sites` : "Links updated")
            onSuccess?.()
            onClose()
        } catch (error: any) {
            console.error("Save link collections error:", error)
            message.error(error?.message || "Save failed")
        } finally {
            setSaving(false)
        }
    }

    const handleClose = () => {
        if (!saving) onClose()
    }

    return (
        <ConfigProvider theme={drawerTheme}>
            <FormDrawer
                rootClassName="link-collections-drawer"
                maskClosable={false}
                closable={false}
                title={isBatch ? `Link ${targetSiteIds.length} Sites to Projects & Collections` : "Link Site to Projects & Collections"}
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
                    mask: { backdropFilter: "blur(4px)" },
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
                                className="link-collapse link-site-tree"
                                activeKey={activeKeys}
                                onChange={(keys) => setActiveKeys(Array.isArray(keys) ? keys : [keys])}
                            >
                                {treeData.map((project) => {
                                    const hasProjectToggle = project.id > 0

                                    return (
                                        <Panel
                                            header={
                                                <div className="link-collapse-header-row">
                                                    {hasProjectToggle ? (
                                                        <span
                                                            className="project-link-control"
                                                            onClick={(e) => e.stopPropagation()}
                                                        >
                                                            <LinkChoiceControl
                                                                choice={projectChoices[project.id] ?? "none"}
                                                                label={project.name}
                                                                entityLabel="sites"
                                                                onCycle={() => cycleProject(project.id)}
                                                            />
                                                        </span>
                                                    ) : (
                                                        <span style={{ width: 16, flexShrink: 0 }} />
                                                    )}
                                                    <Folder
                                                        size={16}
                                                        color={drawerTheme.token?.colorPrimary as string}
                                                        fill={`${drawerTheme.token?.colorPrimary}44`}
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
                                                            entityLabel="sites"
                                                            onCycle={() => cycleCollection(col.id)}
                                                        />
                                                    </span>
                                                    <span className="collection-name" title={col.name}>
                                                        {col.name}
                                                    </span>
                                                </div>
                                            ))}
                                        </Panel>
                                    )
                                })}
                            </Collapse>
                        )}
                    </div>
                </CustomScrollArea>
            </FormDrawer>
        </ConfigProvider>
    )
}
