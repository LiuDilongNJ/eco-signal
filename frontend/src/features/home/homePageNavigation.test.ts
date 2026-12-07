import { describe, expect, it } from "vitest"

import { homePageKeyDirection } from "./homePageNavigation"

function keyEvent(
    key: string,
    target: EventTarget | null = document.body,
    modifiers: Partial<Pick<KeyboardEvent, "altKey" | "ctrlKey" | "metaKey" | "shiftKey" | "code" | "keyCode">> = {},
) {
    return {
        key,
        code: modifiers.code ?? "",
        keyCode: modifiers.keyCode ?? 0,
        altKey: false,
        ctrlKey: false,
        metaKey: false,
        shiftKey: false,
        target,
        ...modifiers,
    }
}

describe("homepage page up/down navigation", () => {
    it("turns Page Down and Page Up into page changes", () => {
        expect(homePageKeyDirection(keyEvent("PageDown"))).toBe("next")
        expect(homePageKeyDirection(keyEvent("PageUp"))).toBe("prev")
    })

    it("accepts the physical page keys and the arrow keys", () => {
        expect(homePageKeyDirection(keyEvent("Unidentified", document.body, { code: "PageDown", keyCode: 34 }))).toBe("next")
        expect(homePageKeyDirection(keyEvent("ArrowDown"))).toBe("next")
        expect(homePageKeyDirection(keyEvent("ArrowUp"))).toBe("prev")
    })

    it("leaves modified page keys alone", () => {
        expect(homePageKeyDirection(keyEvent("PageDown", document.body, { shiftKey: true }))).toBeNull()
    })

    it("does not steal the keys from an editable field or the map", () => {
        const input = document.createElement("input")
        document.body.append(input)
        expect(homePageKeyDirection(keyEvent("PageDown", input))).toBeNull()
        input.remove()

        const map = document.createElement("div")
        map.className = "leaflet-container"
        const mapChild = document.createElement("div")
        map.append(mapChild)
        document.body.append(map)
        expect(homePageKeyDirection(keyEvent("ArrowDown", mapChild))).toBeNull()
        map.remove()
    })

    it("does not change pages while a visible dialog is focused", () => {
        const dialog = document.createElement("div")
        dialog.setAttribute("role", "dialog")
        dialog.setAttribute("aria-modal", "true")
        dialog.textContent = "open"
        document.body.append(dialog)
        expect(homePageKeyDirection(keyEvent("PageDown", dialog))).toBeNull()
        dialog.remove()
    })

    it("ignores a closed dialog that stays in the page", () => {
        const hidden = document.createElement("div")
        hidden.setAttribute("aria-hidden", "true")
        const dialog = document.createElement("div")
        dialog.setAttribute("role", "dialog")
        dialog.setAttribute("aria-modal", "true")
        hidden.append(dialog)
        document.body.append(hidden)
        expect(homePageKeyDirection(keyEvent("PageUp"))).toBe("prev")
        hidden.remove()
    })
})
