<script setup>
import {nextTick, onBeforeUnmount, onMounted, ref} from 'vue'
import {GridStack, Utils} from 'gridstack'
import 'gridstack/dist/gridstack.min.css'

// The grid of the charts. GridStack turns it into a dashboard: the
// tiles can be moved by the grip and resized at the
// corner. The app remembers the arrangement — a separate key per
// dashboard, so the two views do not get in each other's way.
const props = defineProps({
    // The key in local storage.
    storageKey: {type: String, required: true},
    // The starting grid: applies as long as nothing is saved and after
    // a "reset layout".
    defaults: {type: Array, default: () => []},
    // Columns of the grid.
    columns: {type: Number, default: 20},
    // Height of a grid row in pixels.
    cellHeight: {type: Number, default: 20},
})

// The gap between two tiles: half a tile of space each.
const MARGIN = 8

// Where the grid gets narrower. GridStack counts the columns itself —
// the app needs the same numbers to bring the tiles to the right
// column count beforehand.
const BREAKPOINTS = [
  {w: 1100, c: 10},
  {w: 700, c: 5},
]

const root = ref(null)
let grid = null

function readLayout() {
    try {
        const raw = window.localStorage.getItem(props.storageKey)
        if (!raw) return null
        const parsed = JSON.parse(raw)
        return Array.isArray(parsed) ? parsed : null
    } catch (_) {
        // A broken or blocked storage is no reason for an error.
        return null
    }
}

function writeLayout(items) {
    try {
        if (items) window.localStorage.setItem(props.storageKey, JSON.stringify(items))
        else window.localStorage.removeItem(props.storageKey)
    } catch (_) { /* blocked storage: the layout only applies to this session */ }
}

// The column count the grid is currently in. GridStack calculates with
// this number; the app calculates with the starting grid. Both numbers must
// match, otherwise the layout shifts as soon as the window gets narrower
// or wider.
function currentColumns() {
    const width = root.value?.clientWidth || 0
    let columns = props.columns
    for (const bp of BREAKPOINTS) {
        if (width && width <= bp.w) columns = bp.c
        else break
    }
    return columns
}

// Convert a layout: from one column count to the other. The arrangement
// stays the same, only the numbers change.
function scaleLayout(items, factor) {
    if (!items?.length || factor === 1) return items
    return items.map(item => ({
        ...item,
        x: Math.round((item.x || 0) * factor),
        w: Math.max(1, Math.round((item.w || 1) * factor)),
        minW: item.minW ? Math.max(1, Math.round(item.minW * factor)) : item.minW,
    }))
}

// Always store the layout in the column count of the starting grid. Otherwise
// a narrow window destroys the arrangement that was meant for wide
// windows.
function save() {
    if (!grid) return
    const factor = props.columns / (grid.getColumn() || props.columns)
    const items = grid.engine.nodes.map(node => {
        // The minimum width is in the starting grid: it belongs to the tile,
        // not to the window it is currently in.
        const fallback = props.defaults.find(item => item.id === node.id)
        return {
            id: node.id,
            x: Math.round((node.x || 0) * factor),
            y: node.y,
            w: Math.max(1, Math.round((node.w || 1) * factor)),
            h: node.h,
            minW: fallback?.minW,
        }
    })
    writeLayout(items)
}

// Restore the starting grid.
function reset() {
    writeLayout(null)
    if (grid && props.defaults.length) {
        const factor = (grid.getColumn() || props.columns) / props.columns
        grid.load(scaleLayout(props.defaults.map(item => ({...item})), factor), false)
        save()
    }
}

// Measure again after a data change: the tiles grow with their content.
function refresh() {
    if (!grid) return
    grid.batchUpdate()
    grid.engine.nodes.forEach(node => {
        if (Utils.shouldSizeToContent(node)) grid.resizeToContent(node.el)
    })
    grid.batchUpdate(false)
}

// GridStack builds the grid from the heights the tiles get in the
// markup. But those are wrong: a tile is as high as its content,
// and only the browser knows that. So it is measured beforehand — otherwise
// the grid would first be skewed until the tiles had measured themselves.
function measureTiles(columns) {
    const board = root.value
    if (!board) return
    board.querySelectorAll('.grid-stack-item').forEach(el => {
        const tile = el.querySelector('.grid-stack-item-content > .tile')
        // Tiles with a fixed height get their height from the grid.
        if (!tile || tile.classList.contains('gs-fixed')) return
        const w = Number(el.getAttribute('gs-w')) || 1
        // The width is only fixed after the build. For the measurement it
        // must already be right, otherwise the text wraps differently.
        el.style.width = (w / columns * 100) + '%'
        const height = tile.getBoundingClientRect().height + MARGIN * 2
        el.setAttribute('gs-h', String(Math.max(1, Math.ceil(height / props.cellHeight))))
    })
}

// Bring the tiles to the column count the grid is in.
function scaleTiles(columns) {
    const factor = columns / props.columns
    if (factor === 1) return
    root.value?.querySelectorAll('.grid-stack-item').forEach(el => {
        const w = Number(el.getAttribute('gs-w')) || 1
        const minW = Number(el.getAttribute('gs-min-w')) || 0
        el.setAttribute('gs-w', String(Math.max(1, Math.round(w * factor))))
        if (minW) el.setAttribute('gs-min-w', String(Math.max(1, Math.round(minW * factor))))
    })
}

onMounted(async () => {
    await nextTick()
    // Let the fonts load first: otherwise the grid measures with the
    // fallback font and the tiles are wrong.
    try {
        await Promise.race([document.fonts?.ready, new Promise(resolve => setTimeout(resolve, 800))])
    } catch (_) { /* it works without fonts too */ }
    const columns = currentColumns()
    scaleTiles(columns)
    measureTiles(columns)
    grid = GridStack.init({
        column: props.columns,
        cellHeight: props.cellHeight,
        margin: MARGIN,
        // The tiles stay where the user put them.
        mode: 'float',
        animate: true,
        // The height of a tile follows its content: a list with three
        // rows is as high as three rows, not as the neighbouring tile.
        sizeToContent: true,
        // Only the grip moves a tile — text stays selectable.
        handle: '.gs-grip',
        alwaysShowResizeHandle: false,
        // Narrow windows get fewer columns; the tiles scale
        // along, their arrangement is kept.
        columnOpts: {
            columnMax: props.columns,
            breakpoints: BREAKPOINTS,
        },
    }, root.value)
    if (!grid) return
    grid.on('change', save)
    grid.on('resizestop', save)
    // The saved layout — otherwise the starting grid.
    const factor = columns / props.columns
    grid.load(scaleLayout(readLayout() || props.defaults.map(item => ({...item})), factor), false)
    // Measure once more after the first build: the content is then
    // final.
    requestAnimationFrame(refresh)
})

onBeforeUnmount(() => {
    if (grid) {
        grid.destroy(false)
        grid = null
    }
})

defineExpose({refresh, reset})
</script>

<template>
  <div ref="root" class="grid-stack gs-board">
    <slot/>
  </div>
</template>
