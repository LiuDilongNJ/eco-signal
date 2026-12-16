/**
 * Link Site 多选时的勾选状态。
 * - all：选中的站点都已关联，或用户选择全部关联
 * - none：都未关联，或用户选择全部取消
 * - keep：只有一部分已关联。不点击时更新请求忽略该项，原有关联保持不变。
 */

export type LinkChoice = "all" | "none" | "keep"

export interface LinkPatchDelta {
    addIds: number[]
    removeIds: number[]
}

export interface ProjectTreeItem {
    id: number
    name: string
    isCurrent?: boolean
    collections: {
        id: number
        name: string
    }[]
}

export interface RawLinkOptionCollection {
    collection_id?: number
    id?: number
    name?: string
    selected?: boolean
    partial?: boolean
}

export interface RawLinkOptionProject {
    project_id?: number
    id?: number
    project_name?: string
    name?: string
    collections?: RawLinkOptionCollection[]
}

export interface RawLinkOptionsData {
    total_count?: number
    selected_collection_ids?: number[]
    partial_collection_ids?: number[]
    selected_project_ids?: number[]
    partial_project_ids?: number[]
    current_project?: RawLinkOptionProject
    other_projects?: RawLinkOptionProject[]
    unassigned_collections?: RawLinkOptionCollection[]
    options?: {
        current_project?: RawLinkOptionProject
        other_projects?: RawLinkOptionProject[]
        unassigned_collections?: RawLinkOptionCollection[]
    }
}

export function buildCollectionLinkTree(data: RawLinkOptionsData): {
    treeData: ProjectTreeItem[]
    selectedCollectionIds: number[]
    partialCollectionIds: number[]
    selectedProjectIds: number[]
    partialProjectIds: number[]
} {
    const options = data.options || data
    const treeData: ProjectTreeItem[] = []
    const fallbackSelected = new Set<number>(data.selected_collection_ids ?? [])
    const fallbackPartial = new Set<number>(data.partial_collection_ids ?? [])

    const mapCollections = (cols: RawLinkOptionCollection[] | undefined) =>
        (cols ?? []).map((collection) => {
            const id = Number(collection.collection_id ?? collection.id)
            if (collection.selected) fallbackSelected.add(id)
            if (collection.partial) fallbackPartial.add(id)
            return {
                id,
                name: String(collection.name ?? ""),
            }
        })

    if (options.current_project) {
        const currentProject = options.current_project
        const projectName = String(currentProject.project_name ?? currentProject.name ?? "")
        treeData.push({
            id: Number(currentProject.project_id ?? currentProject.id ?? -1),
            name: projectName,
            isCurrent: true,
            collections: mapCollections(currentProject.collections),
        })
    }

    for (const project of options.other_projects ?? []) {
        treeData.push({
            id: Number(project.project_id ?? project.id),
            name: String(project.project_name ?? project.name ?? ""),
            isCurrent: false,
            collections: mapCollections(project.collections),
        })
    }

    if (options.unassigned_collections && options.unassigned_collections.length > 0) {
        treeData.push({
            id: -2,
            name: "Unassigned Collections",
            isCurrent: false,
            collections: mapCollections(options.unassigned_collections),
        })
    }

    return {
        treeData,
        selectedCollectionIds: Array.from(fallbackSelected),
        partialCollectionIds: Array.from(fallbackPartial),
        selectedProjectIds: Array.from(new Set(data.selected_project_ids ?? [])),
        partialProjectIds: Array.from(new Set(data.partial_project_ids ?? [])),
    }
}

export function initialLinkChoice(linkedCount: number, selectedCount: number): LinkChoice {
    if (selectedCount <= 0 || linkedCount <= 0) return "none"
    if (linkedCount >= selectedCount) return "all"
    return "keep"
}

export function choicesFromBatchOptionIds(
    knownIds: readonly number[],
    selectedIds: readonly number[],
    partialIds: readonly number[],
): Record<number, LinkChoice> {
    const selectedSet = new Set(selectedIds)
    const partialSet = new Set(partialIds)
    const choices: Record<number, LinkChoice> = {}
    for (const id of knownIds) {
        if (selectedSet.has(id)) {
            choices[id] = "all"
        } else if (partialSet.has(id)) {
            choices[id] = "keep"
        } else {
            choices[id] = "none"
        }
    }
    return choices
}

export function buildLinkPatchDelta(
    initialChoices: Record<number, LinkChoice>,
    currentChoices: Record<number, LinkChoice>,
    knownIds: readonly number[],
): LinkPatchDelta {
    const addIds: number[] = []
    const removeIds: number[] = []
    for (const id of Array.from(new Set(knownIds))) {
        const initial = initialChoices[id] ?? "none"
        const current = currentChoices[id] ?? initial
        if (current === initial || current === "keep") continue
        if (current === "all") {
            addIds.push(id)
        } else {
            removeIds.push(id)
        }
    }
    addIds.sort((a, b) => a - b)
    removeIds.sort((a, b) => a - b)
    return { addIds, removeIds }
}

/** 部分关联：keep → 全部关联 → 全部取消 → keep。全有或全无只在 all / none 之间切换。 */
export function cycleLinkChoice(current: LinkChoice, initial: LinkChoice): LinkChoice {
    if (current === "keep") return "all"
    if (current === "all") return "none"
    return initial === "keep" ? "keep" : "all"
}

export function cascadeCollectionChoices(
    projectChoice: LinkChoice,
    collectionIds: number[],
    initialCollectionChoices: Record<number, LinkChoice>,
): Record<number, LinkChoice> {
    const next: Record<number, LinkChoice> = {}
    for (const id of collectionIds) {
        next[id] = projectChoice === "keep" ? (initialCollectionChoices[id] ?? "none") : projectChoice
    }
    return next
}

/**
 * 集合勾选变化后同步项目勾选。
 * 全部集合都明确关联时项目变为全部关联；全部明确取消时项目变为全部取消。
 * 只有用户把某个集合明确取消时，才把原本“全部关联”的项目降为全部取消。
 * 部分关联的集合被点成全部关联时，项目原状态保持不变。
 */
export function projectChoiceFromCollections(
    collectionChoices: LinkChoice[],
    currentProjectChoice: LinkChoice,
    changedTo: LinkChoice,
    initialProjectChoice: LinkChoice = currentProjectChoice,
    initialCollectionChoices?: LinkChoice[],
): LinkChoice {
    if (collectionChoices.length === 0) return currentProjectChoice
    if (collectionChoices.every((choice) => choice === "all")) return "all"
    if (collectionChoices.every((choice) => choice === "none")) return "none"
    if (
        initialCollectionChoices &&
        initialCollectionChoices.length === collectionChoices.length &&
        collectionChoices.every((choice, idx) => choice === initialCollectionChoices[idx])
    ) {
        return initialProjectChoice
    }
    if (
        initialProjectChoice === "keep" &&
        changedTo === "keep" &&
        collectionChoices.every((choice) => choice === "keep")
    ) {
        return "keep"
    }
    if (currentProjectChoice === "all" && changedTo === "none") return "none"
    return currentProjectChoice
}
