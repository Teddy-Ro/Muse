export function createPopover(el) {
  let anchorEl = null
  let onClose = null

  function position(anchor) {
    if (!anchor || !anchor.isConnected) {
      el.style.left = Math.max(8, (window.innerWidth - el.offsetWidth) / 2) + 'px'
      el.style.top = Math.max(8, (window.innerHeight - el.offsetHeight) / 2) + 'px'
      return
    }
    const rect = anchor.getBoundingClientRect()
    const pad = 8
    const gap = 6
    const vw = window.innerWidth
    const vh = window.innerHeight
    const w = el.offsetWidth
    const h = el.offsetHeight

    let left = rect.right - w
    if (left < pad) left = rect.left
    left = Math.max(pad, Math.min(vw - w - pad, left))

    const spaceBelow = vh - rect.bottom - gap - pad
    const spaceAbove = rect.top - gap - pad
    let top =
      spaceBelow >= h || spaceBelow >= spaceAbove
        ? rect.bottom + gap
        : rect.top - h - gap
    top = Math.max(pad, Math.min(vh - h - pad, top))

    el.style.left = `${Math.round(left)}px`
    el.style.top = `${Math.round(top)}px`
  }

  function close() {
    if (el.hidden) return
    try {
      if (el.matches?.(':popover-open')) el.hidePopover?.()
    } catch {
      /* Fallback for browsers without Popover API. */
    }
    el.hidden = true
    el.innerHTML = ''
    el.style.visibility = ''
    anchorEl = null
    const cb = onClose
    onClose = null
    cb?.()
  }

  function open(html, anchor, opts = {}) {
    anchorEl = anchor || null
    onClose = opts.onClose || null
    el.innerHTML = html
    el.style.visibility = 'hidden'
    el.hidden = false
    try {
      if (!el.matches?.(':popover-open')) el.showPopover?.()
    } catch {
      /* Fallback for browsers without Popover API. */
    }
    position(anchorEl)
    el.style.visibility = 'visible'
    el.scrollTop = 0
  }

  function isOpen() {
    return !el.hidden
  }

  function contains(target) {
    return el.contains(target) || (anchorEl ? anchorEl.contains(target) : false)
  }

  function anchor() {
    return anchorEl
  }

  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape' && !el.hidden) {
      ev.preventDefault()
      const prev = anchorEl
      close()
      prev?.focus?.()
    }
  })

  document.addEventListener('click', (ev) => {
    if (el.hidden) return
    if (ev.target.closest?.('#ctxMenu [data-act]')) return
    if (!contains(ev.target)) close()
  })

  window.addEventListener('resize', () => {
    if (!el.hidden) close()
  })

  window.addEventListener(
    'scroll',
    (ev) => {
      if (!el.hidden && !el.contains(ev.target)) close()
    },
    true,
  )

  return { open, close, isOpen, contains, anchor }
}
