/**
 * LinkSiteToCollectionsDrawer - 将站点关联到「项目」和/或「具体集合」。
 * - 勾选项目：同时勾选该项目下全部集合；项目级关联（site_project）覆盖未来新建集合。
 * - 勾选/取消集合：若某项目下全部集合已勾选则勾选项目；若取消任一集合则取消项目勾选。
 * - 取消项目：同时取消该项目下全部集合勾选。
 * - 多选时，只有部分站点已关联的项目/集合显示为圆括号中的勾。不点击则更新时忽略该项；
 *   点击在“全部关联”和“全部取消”之间循环，若原本是部分关联，再点一次回到忽略。
 */

import { useEffect, useState } from "react"
import { Button, ConfigProvider, Space, Checkbox, Collapse, message, Tooltip } from "@/components/ui"
import { LoadingState } from "@/components/ui"
import { FormDrawer } from "@/components/ui"

import { CustomScrollArea } from "@/components/ui"
import { ChevronDown, Folder } from "lucide-react"

import { useAppStore } from "@/store/useAppStore"
import { useAntdBrandConfig } from "../../hooks/useAntdBrandConfig"
import { sitesApi } from "../../../../api/endpoints/sites"
import { isSuccessfulDrawerResponse } from "./utils/isSuccessfulDrawerResponse"
import {
    cascadeCollectionChoices,
    choicesFromMembership,
    cycleLinkChoice,
    groupSiteLinkUpdates,
    projectChoiceFromCollections,
    type LinkChoice,
    type SiteLinkSnapshot,
} from "./linkSiteSelection"
import "./styles/LinkCollectionsDrawer.css"

const { Panel } = Collapse
interface ProjectTreeItem {
    id: number
    name: string
    collections: { id: number; name: string }[]
}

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

interface LinkOptionData {
    selected_collection_ids?: number[]
    selected_project_ids?: number[]
    current_project?: LinkOptionProject
    other_projects?: LinkOptionProject[]
    unassigned_collections?: LinkOptionCollection[]
    options?: {
        current_project?: LinkOptionProject
        other_projects?: LinkOptionProject[]
        unassigned_collections?: LinkOptionCollection[]
    }
}

interface LinkOptionProject {
    project_id?: number
    id?: number
    project_name?: string
    name?: string
    collections?: LinkOptionCollection[]
}

interface LinkOptionCollection {
    collection_id?: number
    id?: number
    name?: string
    selected?: boolean
}

function collectionIdOf(collection: LinkOptionCollection): number {
    return Number(collection.collection_id || collection.id)
}

function readSiteLinkSnapshot(siteId: number, data: LinkOptionData): SiteLinkSnapshot {
    const options = data.options || data
    const collectionIds = new Set<number>(data.selected_collection_ids || [])
    const projectIds = new Set<number>(data.selected_project_ids || [])
    const collect = (collections: LinkOptionCollection[] | undefined) => {
        for (const collection of collections || []) {
            if (collection.selected) collectionIds.add(collectionIdOf(collection))
        }
    }
    collect(options.current_project?.collections)
    for (const project of options.other_projects || []) collect(project.collections)
    collect(options.unassigned_collections)
    return {
        siteId,
        collectionIds: Array.from(collectionIds),
        projectIds: Array.from(projectIds),
    }
}

function LinkChoiceControl({
    choice,
    label,
    onCycle,
}: {
    choice: LinkChoice
    label: string
    onCycle: () => void
}) {
    if (choice === "keep") {
        return (
            <Tooltip title="Some selected sites are linked. Leave this unchanged, or click to link all and click again to unlink all.">
                <button
                    type="button"
                    className="link-partial-choice"
                    role="checkbox"
                    aria-checked="mixed"
                    aria-label={`${label}. Some selected sites are linked`}
                    onClick={onCycle}
                >
                    (<span aria-hidden="true">✓</span>)
                </button>
            </Tooltip>
        )
    }
    return (
        <Checkbox
            checked={choice === "all"}
            aria-label={label}
            onChange={onCycle}
        />
    )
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
    const [siteSnapshots, setSiteSnapshots] = useState<SiteLinkSnapshot[]>([])
    const [collectionChoices, setCollectionChoices] = useState<Record<number, LinkChoice>>({})
    const [projectChoices, setProjectChoices] = useState<Record<number, LinkChoice>>({})
    const [initialCollectionChoices, setInitialCollectionChoices] = useState<Record<number, LinkChoice>>({})
    const [initialProjectChoices, setInitialProjectChoices] = useState<Record<number, LinkChoice>>({})
    const [activeKeys, setActiveKeys] = useState<(string | number)[]>([])
    const targetSiteIds = Array.from(new Set(siteIds.filter((siteId) => siteId > 0)))
    const siteKey = targetSiteIds.join(",")
    const isBatch = targetSiteIds.length > 1

    useEffect(() => {
        if (!open || !siteKey || !projectId) return
        let cancelled = false

        const fetchData = async () => {
            setLoading(true)
            try {
                const responses = await Promise.all(
                    targetSiteIds.map(async (siteId) => {
                        const res = await sitesApi.getLinkOptions(siteId, { project_id: Number(projectId) })
                        return { siteId, res }
                    }),
                )
                if (cancelled) return

                const failed = responses.find((item) => item.res.code !== 0 && item.res.code !== 200)
                if (failed) {
                    message.error(failed.res.message || "Failed to load link data")
                    setTreeData([])
                    setSiteSnapshots([])
                    return
                }

                const snapshots = responses.map((item) =>
                    readSiteLinkSnapshot(item.siteId, (item.res.data || {}) as LinkOptionData),
                )
                const firstData = (responses[0]?.res.data || {}) as LinkOptionData
                const options = firstData.options || firstData
                const newTreeData: ProjectTreeItem[] = []
                const processCollections = (cols: LinkOptionCollection[] | undefined) =>
                    (cols || []).map((collection) => ({
                        id: collectionIdOf(collection),
                        name: String(collection.name ?? ""),
                    }))

                if (options.current_project) {
                    const currentProject = options.current_project
                    newTreeData.push({
                        id: Number(currentProject.project_id || currentProject.id),
                        name: `Current Project: ${currentProject.project_name || currentProject.name}`,
                        collections: processCollections(currentProject.collections),
                    })
                }
                for (const project of options.other_projects || []) {
                    newTreeData.push({
                        id: Number(project.project_id || project.id),
                        name: String(project.project_name || project.name || ""),
                        collections: processCollections(project.collections),
                    })
                }
                if (options.unassigned_collections && options.unassigned_collections.length > 0) {
                    newTreeData.push({
                        id: -2,
                        name: "Unassigned Collections",
                        collections: processCollections(options.unassigned_collections),
                    })
                }

                const collectionCounts = new Map<number, number>()
                const projectCounts = new Map<number, number>()
                for (const snapshot of snapshots) {
                    for (const id of snapshot.collectionIds) {
                        collectionCounts.set(id, (collectionCounts.get(id) ?? 0) + 1)
                    }
                    for (const id of snapshot.projectIds) {
                        projectCounts.set(id, (projectCounts.get(id) ?? 0) + 1)
                    }
                }

                const collectionIds = newTreeData.flatMap((project) => project.collections.map((collection) => collection.id))
                const projectIds = newTreeData.filter((project) => project.id > 0).map((project) => project.id)
                let nextCollectionChoices = choicesFromMembership(collectionIds, collectionCounts, snapshots.length)
                let nextProjectChoices = choicesFromMembership(projectIds, projectCounts, snapshots.length)

                if (snapshots.length === 1) {
                    const synced = syncProjectCollectionSelection(
                        newTreeData,
                        snapshots[0]?.collectionIds ?? [],
                        snapshots[0]?.projectIds ?? [],
                    )
                    nextCollectionChoices = Object.fromEntries(
                        collectionIds.map((id) => [id, synced.collectionIds.includes(id) ? "all" : "none"]),
                    )
                    nextProjectChoices = Object.fromEntries(
                        projectIds.map((id) => [id, synced.projectIds.includes(id) ? "all" : "none"]),
                    )
                }

                setTreeData(newTreeData)
                setSiteSnapshots(snapshots)
                setCollectionChoices(nextCollectionChoices)
                setProjectChoices(nextProjectChoices)
                setInitialCollectionChoices(nextCollectionChoices)
                setInitialProjectChoices(nextProjectChoices)
                setActiveKeys(
                    newTreeData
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
        const currentProject = projectChoices[parentProject.id] ?? initialProjectChoices[parentProject.id] ?? "none"
        setProjectChoices({
            ...projectChoices,
            [parentProject.id]: projectChoiceFromCollections(childChoices, currentProject, nextChoice),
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
        if (targetSiteIds.length === 0 || siteSnapshots.length === 0 || !projectId || loading) return
        setSaving(true)
        try {
            const groups = groupSiteLinkUpdates(
                siteSnapshots,
                collectionChoices,
                projectChoices,
                treeData.flatMap((project) => project.collections.map((collection) => collection.id)),
                treeData.filter((project) => project.id > 0).map((project) => project.id),
            )
            for (const group of groups) {
                const res = await sitesApi.updateSiteCollections(group.siteIds, Number(projectId), {
                    collection_ids: group.collectionIds,
                    project_ids: group.projectIds,
                })
                if (!isSuccessfulDrawerResponse(res.code, res.message)) {
                    message.error(res.message || "Update failed")
                    return
                }
            }
            message.success(isBatch ? `Links updated for ${targetSiteIds.length} sites` : "Links updated")
            onSuccess?.()
            onClose()
        } catch (error) {
            console.error("Save link collections error:", error)
            message.error("Save failed")
        } finally {
            setSaving(false)
        }
    }

    return (
        <ConfigProvider theme={drawerTheme}>
            <FormDrawer
                maskClosable={false}
                closable={false}
                title={isBatch ? `Link ${targetSiteIds.length} Sites to Projects & Collections` : "Link Site to Projects & Collections"}
                placement="right"
                open={open}
                onClose={onClose}
                styles={{
                    wrapper: {
                        width: 640,
                    },
                    header: {
                        borderBottom: "none",
                        color: "var(--text-main)",
                    },
                    body: {
                        padding: 0,
                        overflow: "hidden",
                    },
                    mask: { backdropFilter: "blur(4px)" },
                }}
                extra={
                    <Space>
                        <Button onClick={onClose}>Cancel</Button>
                        <Button
                            type="primary"
                            loading={saving}
                            onClick={handleSave}
                            style={{ background: "var(--brand)", borderColor: "var(--brand)" }}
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
                                                <div
                                                    style={{
                                                        display: "flex",
                                                        alignItems: "flex-start",
                                                        gap: 12,
                                                        flexWrap: "wrap",
                                                    }}
                                                    onClick={(e) => e.stopPropagation()}
                                                >
                                                    {hasProjectToggle ? (
                                                        <LinkChoiceControl
                                                            choice={projectChoices[project.id] ?? "none"}
                                                            label={project.name}
                                                            onCycle={() => cycleProject(project.id)}
                                                        />
                                                    ) : (
                                                        <span style={{ width: 16 }} />
                                                    )}
                                                    <Space size={8} style={{ marginLeft: 0 }}>
                                                        <Folder size={16} color="var(--brand)" style={{ opacity: 0.9 }} />
                                                        <span>{project.name}</span>
                                                    </Space>
                                                </div>
                                            }
                                            key={project.id}
                                        >
                                            {project.collections.map((col) => (
                                                <div key={col.id} className="collection-item">
                                                    <LinkChoiceControl
                                                        choice={collectionChoices[col.id] ?? "none"}
                                                        label={col.name}
                                                        onCycle={() => cycleCollection(col.id)}
                                                    />
                                                    <span className="collection-name">{col.name}</span>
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
