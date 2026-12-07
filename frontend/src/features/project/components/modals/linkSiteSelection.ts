/**
 * Link Site 多选时的勾选状态。
 * - all：选中的站点都已关联，或用户选择全部关联
 * - none：都未关联，或用户选择全部取消
 * - keep：只有一部分已关联。不点击时更新请求忽略该项，原有关联保持不变。
 */

export type LinkChoice = "all" | "none" | "keep"

export interface SiteLinkSnapshot {
    siteId: number
    collectionIds: number[]
    projectIds: number[]
}

export interface SiteLinkUpdateGroup {
    siteIds: number[]
    collectionIds: number[]
    projectIds: number[]
}

export function initialLinkChoice(linkedCount: number, selectedCount: number): LinkChoice {
    if (selectedCount <= 0 || linkedCount <= 0) return "none"
    if (linkedCount >= selectedCount) return "all"
    return "keep"
}

/** 部分关联：keep → 全部关联 → 全部取消 → keep。全有或全无只在 all / none 之间切换。 */
export function cycleLinkChoice(current: LinkChoice, initial: LinkChoice): LinkChoice {
    if (current === "keep") return "all"
    if (current === "all") return "none"
    return initial === "keep" ? "keep" : "all"
}

export function choicesFromMembership(
    ids: number[],
    linkedCounts: Map<number, number>,
    selectedCount: number,
): Record<number, LinkChoice> {
    const choices: Record<number, LinkChoice> = {}
    for (const id of ids) {
        choices[id] = initialLinkChoice(linkedCounts.get(id) ?? 0, selectedCount)
    }
    return choices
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
): LinkChoice {
    if (collectionChoices.length === 0) return currentProjectChoice
    if (collectionChoices.every((choice) => choice === "all")) return "all"
    if (collectionChoices.every((choice) => choice === "none")) return "none"
    if (currentProjectChoice === "all" && changedTo === "none") return "none"
    return currentProjectChoice
}

export function resolveLinkIds(
    originalIds: number[],
    choices: Record<number, LinkChoice>,
    knownIds: number[],
): number[] {
    const original = new Set(originalIds)
    const included: number[] = []
    for (const id of knownIds) {
        const choice = choices[id] ?? "none"
        if (choice === "all" || (choice === "keep" && original.has(id))) {
            included.push(id)
        }
    }
    return Array.from(new Set(included)).sort((a, b) => a - b)
}

export function groupSiteLinkUpdates(
    sites: SiteLinkSnapshot[],
    collectionChoices: Record<number, LinkChoice>,
    projectChoices: Record<number, LinkChoice>,
    knownCollectionIds: number[],
    knownProjectIds: number[],
): SiteLinkUpdateGroup[] {
    const groups = new Map<string, SiteLinkUpdateGroup>()
    for (const site of sites) {
        const collectionIds = resolveLinkIds(site.collectionIds, collectionChoices, knownCollectionIds)
        const projectIds = resolveLinkIds(site.projectIds, projectChoices, knownProjectIds)
        const key = `${collectionIds.join(",")}#${projectIds.join(",")}`
        const existing = groups.get(key)
        if (existing) {
            existing.siteIds.push(site.siteId)
            continue
        }
        groups.set(key, { siteIds: [site.siteId], collectionIds, projectIds })
    }
    return Array.from(groups.values())
}
