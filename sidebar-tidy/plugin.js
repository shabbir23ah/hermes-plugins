/**
 * Sidebar tidy — collapsible, drag-to-reorder top navigation for Hermes Desktop.
 *
 * - Only the first three nav rows (New session, Capabilities, … in YOUR order) show by default;
 *   a "More (n)" row expands the rest, "Less" collapses them. The row for the page you are on
 *   always stays visible.
 * - Drag any row up or down to reorder (a plain click still opens it). "New session" moves by its
 *   ⠿ grip only, since dragging that row is the app's own split gesture. Every row shows while you
 *   drag. Keyboard: focus a grip, ArrowUp / ArrowDown.
 * - Order and expanded state persist in plugin storage. Disabling the plugin restores the
 *   default sidebar exactly.
 *
 * DOM-only: the core sidebar exposes no ordering API, so this reads the nav rows by their
 * stable `data-tour="sidebar-nav-<id>"` hooks and applies CSS `order` / a hide attribute.
 */

export const VISIBLE = 3
const ATTR = 'data-navtidy'
const STYLE_ID = 'navtidy-style'

// ---- pure helpers (unit-tested with node --test) -----------------------------------------

/** Stored order reconciled with what is on screen: known ids in stored order, new ones appended. */
export function reconcile(stored, domIds) {
  const dom = new Set(domIds)
  const kept = (Array.isArray(stored) ? stored : []).filter((id, i, a) => dom.has(id) && a.indexOf(id) === i)
  return [...kept, ...domIds.filter(id => !kept.includes(id))]
}

/** Ids to show: first `limit` when collapsed (plus the active one), all when expanded. */
export function shownIds(order, expanded, activeId, limit = VISIBLE) {
  if (expanded) return new Set(order)
  const s = new Set(order.slice(0, limit))
  if (activeId && order.includes(activeId)) s.add(activeId)
  return s
}

/** Move `id` to index `to` (clamped). Returns a new array. */
export function moveId(order, id, to) {
  const from = order.indexOf(id)
  if (from < 0) return order.slice()
  const out = order.slice()
  out.splice(from, 1)
  out.splice(Math.max(0, Math.min(to, out.length)), 0, id)
  return out
}

/** Index the dragged row should take given the pointer Y and the other rows' vertical midpoints. */
export function dropIndex(midpoints, y) {
  let i = 0
  while (i < midpoints.length && y > midpoints[i]) i += 1
  return i
}

// ---- DOM layer --------------------------------------------------------------------------

const CSS = String.raw`
ul[${ATTR}] > li[${ATTR}-hidden] { display: none !important; }
ul[${ATTR}] > li[${ATTR}-row] { position: relative; }
ul[${ATTR}] > li[${ATTR}-dragging] { opacity: .55; }
ul[${ATTR}] > li[${ATTR}-dragging] > button { background: var(--ui-control-hover-background); }
.navtidy-grip {
  position: absolute; left: -10px; top: 50%; transform: translateY(-50%);
  width: 11px; height: 22px; display: flex; align-items: center; justify-content: center;
  font-size: 10px; line-height: 1; letter-spacing: -1px; color: var(--ui-text-tertiary, currentColor);
  cursor: grab; opacity: 0; border-radius: 3px; user-select: none; -webkit-app-region: no-drag;
  transition: opacity .1s ease-out; z-index: 2;
}
ul[${ATTR}] > li:hover > .navtidy-grip, .navtidy-grip:focus-visible, li[${ATTR}-dragging] > .navtidy-grip { opacity: .8; }
.navtidy-grip:active { cursor: grabbing; }
.navtidy-grip:focus-visible { outline: 1px solid var(--ui-accent); }
.navtidy-more {
  display: flex; height: 1.5rem; width: 100%; align-items: center; gap: .5rem; padding: 0 .5rem;
  border-radius: .375rem; border: 1px solid transparent; background: transparent; text-align: left;
  font-size: .75rem; font-weight: 500; color: var(--ui-text-tertiary, var(--ui-text-secondary));
  cursor: pointer; -webkit-app-region: no-drag;
}
.navtidy-more:hover { background: var(--ui-control-hover-background); color: var(--foreground); }
.navtidy-more svg { width: 1rem; height: 1rem; flex-shrink: 0; transition: transform .12s ease-out; }
.navtidy-more[aria-expanded="true"] svg { transform: rotate(180deg); }
`

const CHEVRON =
  '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true"><path d="M4 6l4 4 4-4"/></svg>'

function navRows() {
  const spans = document.querySelectorAll('[data-tour^="sidebar-nav-"]')
  const rows = []
  let ul = null
  for (const span of spans) {
    const li = span.closest('li')
    const list = li?.parentElement
    if (!li || !list || list.tagName !== 'UL') continue
    if (ul && list !== ul) continue // the overlay/settings nav uses other hooks; stay on the first list
    ul = list
    rows.push({ id: span.getAttribute('data-tour').slice('sidebar-nav-'.length), li })
  }
  return { ul, rows }
}

// The core nav rows don't set data-active; the active row carries the active-background class.
function activeId(rows) {
  const hit = rows.find(r => {
    const b = r.li.querySelector('button')
    return b && (b.getAttribute('data-active') === 'true' || b.className.includes('ui-control-active-background'))
  })
  return hit ? hit.id : null
}

export default {
  id: 'sidebar-nav',
  name: 'Sidebar tidy',
  description: 'Collapse the top sidebar navigation to three rows and reorder it by dragging.',
  defaultEnabled: true,

  register(ctx) {
    const store = ctx.storage
    let order = store.get('order', [])
    let expanded = store.get('expanded', false)
    let dragging = null // { id, wasExpanded }
    let raf = 0
    let observer = null
    let disposed = false // listeners on core-owned rows outlive us; they check this

    const style = document.createElement('style')
    style.id = STYLE_ID
    style.textContent = CSS
    document.head.appendChild(style)

    const more = document.createElement('li')
    more.setAttribute(`${ATTR}-more`, '')
    const moreBtn = document.createElement('button')
    moreBtn.type = 'button'
    moreBtn.className = 'navtidy-more'
    more.appendChild(moreBtn)
    moreBtn.addEventListener('click', () => {
      expanded = !expanded
      store.set('expanded', expanded)
      apply()
    })

    const save = () => store.set('order', order)

    function ensureGrip(row) {
      let grip = row.li.querySelector(':scope > .navtidy-grip')
      if (grip) return grip
      grip = document.createElement('span')
      grip.className = 'navtidy-grip'
      grip.textContent = '⠿'
      grip.setAttribute('role', 'button')
      grip.setAttribute('tabindex', '0')
      grip.setAttribute('aria-label', 'Drag to reorder')
      grip.title = 'Drag to reorder'
      grip.addEventListener('pointerdown', e => beginPress(e, row.id, { immediate: true }))
      grip.addEventListener('keydown', e => {
        if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return
        e.preventDefault()
        const i = order.indexOf(row.id)
        order = moveId(order, row.id, e.key === 'ArrowUp' ? i - 1 : i + 1)
        save()
        apply()
        grip.focus()
      })
      row.li.appendChild(grip)
      return grip
    }

    // Drag engine. Window capture-phase listeners keep tracking wherever the pointer goes
    // (same approach as the app's own startPointerDrag). `armed` = pointer down, not moved yet.
    function beginPress(e, id, { immediate }) {
      if (e.button !== 0) return
      const startY = e.clientY
      let started = false
      const startNow = () => {
        started = true
        dragging = { id, wasExpanded: expanded }
        expanded = true // show every row while dragging
        document.documentElement.style.cursor = 'grabbing'
        apply()
      }
      const move = ev => {
        if (!started) {
          if (Math.abs(ev.clientY - startY) < 5) return
          startNow()
        }
        ev.preventDefault()
        const { rows } = navRows()
        const others = order.filter(x => x !== id)
        const mids = others.map(x => {
          const r = rows.find(row => row.id === x)?.li.getBoundingClientRect()
          return r ? r.top + r.height / 2 : Number.POSITIVE_INFINITY
        })
        const to = dropIndex(mids, ev.clientY)
        if (order.indexOf(id) !== to) {
          order = moveId(order, id, to)
          apply()
        }
      }
      const stop = () => {
        window.removeEventListener('pointermove', move, true)
        window.removeEventListener('pointerup', stop, true)
        window.removeEventListener('pointercancel', stop, true)
        if (!started) return // a plain click: let the row open its page
        // swallow the click that follows a drag so the row doesn't also navigate
        const swallow = ev => { ev.stopPropagation(); ev.preventDefault() }
        window.addEventListener('click', swallow, { capture: true, once: true })
        setTimeout(() => window.removeEventListener('click', swallow, true), 0)
        document.documentElement.style.cursor = ''
        expanded = dragging.wasExpanded
        dragging = null
        save()
        apply()
      }
      window.addEventListener('pointermove', move, true)
      window.addEventListener('pointerup', stop, true)
      window.addEventListener('pointercancel', stop, true)
      if (immediate) {
        e.preventDefault()
        e.stopPropagation()
        startNow()
      }
    }

    // Whole-row drag. "New session" is excluded: dragging that row is the app's own
    // "drop a new session into a split" gesture, so it keeps only the grip.
    function ensureRowDrag(row) {
      if (row.id === 'new-session' || row.li.hasAttribute(`${ATTR}-rowdrag`)) return
      row.li.setAttribute(`${ATTR}-rowdrag`, '')
      row.li.addEventListener('pointerdown', e => {
        if (disposed || e.target.closest('.navtidy-grip')) return
        beginPress(e, row.id, { immediate: false })
      })
    }

    function apply() {
      if (disposed) return
      const { ul, rows } = navRows()
      if (!ul || rows.length === 0) return
      observer?.disconnect()
      try {
        ul.setAttribute(ATTR, '')
        const next = reconcile(order, rows.map(r => r.id))
        if (next.join() !== order.join()) order = next
        const shown = shownIds(order, expanded, activeId(rows))
        let hidden = 0
        for (const row of rows) {
          row.li.setAttribute(`${ATTR}-row`, '')
          row.li.style.order = String(order.indexOf(row.id))
          ensureGrip(row)
          ensureRowDrag(row)
          if (shown.has(row.id)) row.li.removeAttribute(`${ATTR}-hidden`)
          else {
            row.li.setAttribute(`${ATTR}-hidden`, '')
            hidden += 1
          }
          if (dragging?.id === row.id) row.li.setAttribute(`${ATTR}-dragging`, '')
          else row.li.removeAttribute(`${ATTR}-dragging`)
        }
        const extra = Math.max(0, rows.length - VISIBLE)
        if (extra > 0) {
          more.style.order = String(rows.length + 1)
          moreBtn.setAttribute('aria-expanded', String(expanded))
          moreBtn.innerHTML = `${CHEVRON}<span>${expanded ? 'Less' : `More (${hidden})`}</span>`
          if (more.parentElement !== ul) ul.appendChild(more)
        } else if (more.parentElement) more.remove()
      } finally {
        observe()
      }
    }

    function schedule() {
      if (raf) return
      raf = requestAnimationFrame(() => {
        raf = 0
        apply()
      })
    }

    function observe() {
      observer ??= new MutationObserver(schedule)
      observer.observe(document.body, { childList: true, subtree: true })
    }

    // The active row changes on navigation (a class flip, not a DOM insert): re-apply on route change.
    const onRoute = () => setTimeout(schedule, 50)
    window.addEventListener('hashchange', onRoute)

    apply()
    observe()

    ctx.onDispose(() => {
      disposed = true
      window.removeEventListener('hashchange', onRoute)
      observer?.disconnect()
      if (raf) cancelAnimationFrame(raf)
      more.remove()
      style.remove()
      document.querySelectorAll('.navtidy-grip').forEach(g => g.remove())
      document.querySelectorAll(`[${ATTR}-row]`).forEach(li => {
        li.style.order = ''
        li.removeAttribute(`${ATTR}-row`)
        li.removeAttribute(`${ATTR}-hidden`)
        li.removeAttribute(`${ATTR}-dragging`)
        li.removeAttribute(`${ATTR}-rowdrag`)
      })
      document.querySelectorAll(`ul[${ATTR}]`).forEach(ul => ul.removeAttribute(ATTR))
    })
  }
}
