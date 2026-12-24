# Glass Controls (Every Internal App)

This is how buttons, dropdowns, menus, fields, windows and messages look and behave in every TCHB and KPI DRIVER app. It adds to [`APP-STANDARD.md`](APP-STANDARD.md). Where the two differ on a control, this file wins; for the header, page width and layout, `APP-STANDARD.md` and `HEADER.md` still win.

| File | What it is |
| --- | --- |
| `app-kit/tokens.css` | The shared colors, fonts and glass values. Already in every app. |
| `app-kit/glass.css` | The look of every control. Uses only the tokens, so light, dark, TCHB and KPI DRIVER all work. |
| `app-kit/glass.js` | The behavior. No dependencies, about 13 KB. |
| `app-kit/glass-demo.html` | Every control, live, with its markup. Open it before changing an app. |

## 1. Rules

1. **Looks and interactions only.** Don't change what a button does, wording, data, permissions, saved values or page layout. If a control's behavior seems wrong, list it for Remy; don't fix it in the same change.
2. **No browser-default controls.** No native dropdown list, checkbox, radio, tooltip, error bubble, `alert()`, `confirm()` or `prompt()`.
3. **One red button per area**, for the main action. Indigo confirms. Glass is for everything else. Green stays for money, success and 100%.
4. **Never type a color.** If something is missing, add it to `glass.css` in the Hub first, then copy it to the apps.
5. **Every control has all its states:** normal, hover, pressed, keyboard focus, disabled, and error where it can fail.
6. **Nothing covers what the person needs.** Lists turn upward when there's no room, and messages sit at the bottom.
7. **Keyboard, touch and screen readers work.** Touch targets are at least 44 px on phones. Text and its background have a contrast of at least 4.5 to 1.
8. **Glass goes on controls, menus and windows.** Cards stay solid, and a long list never has blur on every row, because that makes scrolling slow.

## 2. Adding It to an App

1. Copy `glass.css` and `glass.js` into the app beside `tokens.css`. Keep them exactly as they are, so they can be updated later. Don't link to them on GitHub: browsers refuse to load them from there.
2. Load `tokens.css`, then the app's own styles, then `glass.css`. Load `glass.js` once.
3. Put `class="glass"` on `<html>`. Plain fields, dropdowns, checkboxes, radios and tooltips change on their own. To move one screen at a time, put the class on that screen's outer element.
4. Replace buttons, tabs, menus, windows and messages with the classes in section 3.
5. **Remove the old styling from each control you change**, inline styles included, or it will win over the new one. Keep only styles that place it: width, margin, order, `flex`.
6. Delete the old code this replaces, such as custom dropdowns, toasts and tooltips, once nothing uses it.

To leave one control alone, add `data-native` to it.

## 3. What to Use

| Now | Use |
| --- | --- |
| Main button | `class="g-btn g-primary"` |
| Confirm button | `class="g-btn g-indigo"` |
| Any other button, or a link that looks like one | `class="g-btn"` |
| Remove or delete that opens a question | `class="g-btn g-danger"` |
| Small, round or icon-only button | add `g-sm`, `g-pill` or `g-icon`. Icon-only also needs `title` or `aria-label` |
| Tabs or an either/or choice | `class="g-tabs"` with `aria-pressed`, `aria-selected` or `aria-current` on the chosen one. Add `g-main` for page tabs |
| `<select>` | nothing inside `.glass`; elsewhere `class="g-select"`. Add `g-pill` for the round one |
| Menu, or pick several | `<details class="g-menu">` with a `g-btn` summary and `<div class="g-pop" popover="manual">` holding `g-item` buttons or labels with checkboxes. `data-end` lines it up on the right |
| Field or notes box | nothing inside `.glass`; elsewhere `class="g-field"` |
| Checkbox or radio | nothing inside `.glass`; elsewhere `class="g-check"` |
| On/off switch | `<button class="g-switch" role="switch" aria-checked="false">` |
| Window | `<dialog class="g-window">` opened with `showModal()`, with its buttons in `<div class="g-actions">` |
| `confirm()` | `await Glass.confirm({ title, text, ok: 'Delete', danger: true })`, which gives `true` or `false` |
| `alert()` or a toast | `Glass.toast('Task added')` |
| Delete with Undo | `Glass.toast('Task deleted', { action: 'Undo', onAction: restore })` |
| Browser error bubble | `data-error="Enter their full name."` on the field. For your own checks, `Glass.invalid(field, 'Enter their full name.')` and `Glass.clear(field)` |
| `title="..."` | keep it; inside `.glass` it becomes the glass tip |
| Progress bar | `<div class="g-bar"><span style="width:60%"></span></div>`, with `g-done` on the span at 100% |

A dropdown stays a real `<select>`: same value, same `name`, same `change` event. Existing code and forms don't need to change.

## 4. Behavior to Keep

- **Hover:** a button lifts 1 px and a soft shine crosses it once. **Press:** it shrinks slightly. Phones get the press only.
- **Lists:** open in 160 ms, show a green check on the current choice, close after a choice, and close on Escape or a click outside. Arrows, Home, End and typing move through them.
- **Escape** closes the list first, then the window.
- **Deleting:** the question names what will be deleted, and Cancel is selected first. If it can be undone, skip the question and offer Undo.
- **Errors** say what to do, under the field, and disappear once the person starts fixing it.
- **Messages** last about 3 seconds, or 7 with a button (`ms` changes it). They're for confirmation only: an error the person must act on belongs on the page.
- People who turn off motion or see-through surfaces on their device get neither.

## 5. Frameworks

- **React, Vue and similar:** use the classes as they are. `glass.js` listens on the whole page, so load it once and don't wrap it. A dropdown remains your own controlled `<select>`. `Glass.invalid()` adds a line after the field; if the framework draws its own errors, use `class="g-error"` on that line and `g-invalid` on the field.
- **Component libraries** that draw their own dropdowns: restyle them with these values, or switch to `<select>`. Don't run both on the same control.
- **The app's own windows** that aren't `<dialog>` work too: lists open above them.
- **Dates:** the field gets the glass look, but the browser still draws its own calendar. Where the app already has its own calendar, as the Hub does, put it in a `g-pop`. Where it doesn't, list it for Remy.
- **Older browsers** without popover support keep their own dropdown lists, and everything still works.

## 6. The Hub

- Edit the readable source, not `index.html`: `node tools/bundle.mjs unpack`, edit `app/app.dc.html`, then `node tools/bundle.mjs pack`. The two kit files go inside the source, as the tokens do today.
- The Hub has no native dropdowns, checkboxes or `confirm()`: it draws its own, with inline styles. So most of the work is swapping repeated inline styles for the classes and removing the old ones.
- Keep its own menus, calendar and drag and drop working as they do now. Give them the `g-pop`, `g-item`, `g-btn` and `g-check` look.
- About 70 `title` tips become glass tips with no change.
- The Undo message moves to `Glass.toast` with `action`. The Hub's Undo lasts 6 seconds today, so pass `ms: 6000`, and it must undo exactly what it does now.
- The header, Live clock, rings and cards stay as they are.

## 7. Changes to APP-STANDARD.md

Make these when the Hub's version is approved, so new apps start with it:

- **Top list:** add "The controls: `docs/GLASS-UI.md`, with `docs/app-kit/glass.css` and `glass.js`".
- **The Look, Tokens:** add "Load `glass.css` after it."
- **The Look, Glass:** change to "The header, controls, menus, pills and windows are frosted glass, from `glass.css`. Cards are solid `--surface-card` with `--border-default` and `--shadow-card`."
- **The Look, Motion:** change to "Short and quiet, as in `glass.css`. Buttons get one soft shine on hover. Only the Live clock keeps moving."
- **New app prompt:** add `docs/GLASS-UI.md` to the files it reads.

## 8. Before It Goes Live

- [ ] Compare every screen before and after: same buttons, wording, order and results
- [ ] Search the code for `<select`, `type="checkbox"`, `type="radio"`, `alert(`, `confirm(`, `prompt(` and `title=`; each one is glass or on a short list of exceptions
- [ ] Light and dark, and both companies where the app has them
- [ ] 390, 820 and 1360 px wide, with no sideways scrolling and nothing cut off
- [ ] Keyboard only: every control can be reached, used and left, and focus is always visible
- [ ] A dropdown inside a window, one near the bottom of the screen and one in a scrolling list
- [ ] A real iPhone and a real Android phone: dropdowns open the glass list, not the phone's own
- [ ] The longest list still scrolls smoothly
- [ ] Forms still save the same values, and the app's tests pass
- [ ] Nothing red shows in the browser's console
