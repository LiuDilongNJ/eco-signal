const EDITABLE_TAGS = new Set(["input", "textarea", "select"])

export type HomePageKeyDirection = "next" | "prev"

function isPageDown(event: Pick<KeyboardEvent, "key" | "code" | "keyCode">): boolean {
    return event.key === "PageDown" || event.code === "PageDown" || event.keyCode === 34
}

function isPageUp(event: Pick<KeyboardEvent, "key" | "code" | "keyCode">): boolean {
    return event.key === "PageUp" || event.code === "PageUp" || event.keyCode === 33
}

function isArrowDown(event: Pick<KeyboardEvent, "key" | "code" | "keyCode">): boolean {
    return event.key === "ArrowDown" || event.code === "ArrowDown" || event.keyCode === 40
}

function isArrowUp(event: Pick<KeyboardEvent, "key" | "code" | "keyCode">): boolean {
    return event.key === "ArrowUp" || event.code === "ArrowUp" || event.keyCode === 38
}

function isVisibleDialog(dialog: HTMLElement): boolean {
    if (dialog.getAttribute("aria-hidden") === "true") return false
    if (dialog.closest("[aria-hidden='true']")) return false
    const style = window.getComputedStyle(dialog)
    if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") return false
    const parent = dialog.parentElement
    if (parent) {
        const parentStyle = window.getComputedStyle(parent)
        if (
            parentStyle.display === "none" ||
            parentStyle.visibility === "hidden" ||
            parentStyle.opacity === "0" ||
            parentStyle.pointerEvents === "none"
        ) {
            return false
        }
    }
    return true
}

/** Page Up/Down 与上下方向键翻首页整页。输入框、地图、组合键和打开的对话框里不拦截。 */
export function homePageKeyDirection(
    event: Pick<KeyboardEvent, "key" | "code" | "keyCode" | "altKey" | "ctrlKey" | "metaKey" | "shiftKey" | "target">,
): HomePageKeyDirection | null {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return null
    const pageDown = isPageDown(event)
    const pageUp = isPageUp(event)
    const arrowDown = isArrowDown(event)
    const arrowUp = isArrowUp(event)
    if (!pageDown && !pageUp && !arrowDown && !arrowUp) return null

    const target = event.target
    if (target instanceof HTMLElement) {
        const tag = target.tagName.toLowerCase()
        if (EDITABLE_TAGS.has(tag) || target.isContentEditable) return null
        if (target.closest(".leaflet-container")) return null
        const dialog = target.closest<HTMLElement>("[role='dialog'], [aria-modal='true']")
        if (dialog && isVisibleDialog(dialog)) return null
    }
    if (pageDown || arrowDown) return "next"
    return "prev"
}
