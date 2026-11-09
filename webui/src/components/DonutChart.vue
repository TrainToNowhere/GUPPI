<script setup>
import {onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {ArcElement, Chart, DoughnutController, Tooltip} from 'chart.js'

// Only what the ring needs: the rest of the library (bars, lines,
// radar) would only bloat the file.
Chart.register(DoughnutController, ArcElement, Tooltip)

// The pie chart of the statistics page. Chart.js draws the ring; the
// app supplies the slices (colour, count, name) and the legend next to it.
const props = defineProps({
    // The slices of the ring: {label, value, color}.
    slices: {type: Array, default: () => []},
    // The number in the middle: the ring stands for the total, so it belongs
    // in the middle.
    centerValue: {type: String, default: ''},
    // The label below the number.
    centerLabel: {type: String, default: ''},
})

const canvas = ref(null)
const box = ref(null)
const tip = ref(null)
let chart = null
let observer = null

// The app's colours are CSS variables; the canvas does not know
// them. So they are read out here once.
function theme(name, fallback) {
    const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
    return value || fallback
}

// The number in the middle of the ring. Chart.js brings nothing for that,
// so this little plugin paints it.
const centerText = {
    id: 'centerText',
    afterDraw(chart) {
        const {ctx, chartArea} = chart
        if (!chartArea) return
        const meta = chart.getDatasetMeta(0)
        const arc = meta.data[0]
        // The hole of the ring: the text has to fit into it.
        const hole = (arc?.innerRadius || chartArea.width * 0.3) * 2 * 0.88
        if (hole <= 0) return
        const x = (chartArea.left + chartArea.right) / 2
        const y = (chartArea.top + chartArea.bottom) / 2
        const font = theme('--font', 'sans-serif')
        ctx.save()
        ctx.textAlign = 'center'
        ctx.textBaseline = 'middle'
        // A long number or a long label is made smaller until it fits.
        let size = Math.round(chartArea.width * 0.18)
        ctx.font = `600 ${size}px ${font}`
        while (ctx.measureText(props.centerValue).width > hole && size > 9) {
            size -= 1
            ctx.font = `600 ${size}px ${font}`
        }
        ctx.fillStyle = theme('--text', '#f7f3ed')
        ctx.fillText(props.centerValue, x, y - hole * 0.1)
        let labelSize = Math.round(hole * 0.16)
        ctx.font = `500 ${labelSize}px ${font}`
        while (ctx.measureText(props.centerLabel).width > hole && labelSize > 8) {
            labelSize -= 1
            ctx.font = `500 ${labelSize}px ${font}`
        }
        ctx.fillStyle = theme('--text-faint', '#a2988e')
        ctx.fillText(props.centerLabel, x, y + hole * 0.24)
        ctx.restore()
    },
}

// The tooltip is a small box of the app, not a canvas drawing: on the canvas
// it would lie over the number in the middle.
function showTip(context) {
    const el = tip.value
    if (!el) return
    const {tooltip} = context
    if (!tooltip.opacity) {
        el.style.opacity = '0'
        return
    }
    const title = tooltip.title?.[0] || ''
    const line = tooltip.body?.[0]?.lines?.join(' ') || ''
    el.replaceChildren()
    if (title) {
        const strong = document.createElement('b')
        strong.textContent = title
        el.appendChild(strong)
    }
    if (line) {
        const span = document.createElement('span')
        span.textContent = line
        el.appendChild(span)
    }
    // Next to the pointer, but never outside the tile.
    const canvas = context.chart.canvas
    const bounds = box.value.getBoundingClientRect()
    const x = canvas.offsetLeft + (tooltip.caretX || 0)
    const y = canvas.offsetTop + (tooltip.caretY || 0)
    const half = el.offsetWidth / 2 || 60
    el.style.left = Math.min(Math.max(x, half + 4), bounds.width - half - 4) + 'px'
    el.style.top = (y < 36 ? y + 26 : y - 14) + 'px'
    el.style.opacity = '1'
}

function build() {
    if (!canvas.value) return
    chart?.destroy()
    const slices = props.slices || []
    chart = new Chart(canvas.value, {
        type: 'doughnut',
        data: {
            labels: slices.map(slice => slice.label),
            datasets: [{
                data: slices.map(slice => slice.value),
                backgroundColor: slices.map(slice => slice.color),
                // There is a gap between the slices: without it the colours
                // blend at the edges.
                borderColor: theme('--surface', '#252528'),
                borderWidth: 2,
                borderRadius: 4,
                spacing: 1,
                hoverOffset: 6,
            }],
        },
        options: {
            // The size is not left to Chart.js: the ring should be as big as
            // the tile is high, and the tile is resized by the user.
            responsive: false,
            maintainAspectRatio: false,
            // How thick the ring is: the middle stays free for the number.
            cutout: '64%',
            animation: {duration: 350},
            layout: {padding: 4},
            plugins: {
                // The app builds the legend itself — it knows the colours and
                // the numbers of the app.
                legend: {display: false},
                tooltip: {
                    enabled: false,
                    external: showTip,
                    callbacks: {
                        label: (context) => {
                            const total = context.dataset.data.reduce((sum, value) => sum + Number(value || 0), 0)
                            const share = total ? (Number(context.parsed) / total) * 100 : 0
                            return `${context.formattedValue} · ${share < 0.5 && share > 0 ? '<1' : Math.round(share)} %`
                        },
                    },
                },
            },
        },
        plugins: [centerText],
    })
}

// The ring is a square as big as the smaller side of its box: it fills the
// height of the tile and grows with it.
function fit() {
    if (!box.value || !chart) return
    const rect = box.value.getBoundingClientRect()
    const size = Math.max(80, Math.floor(Math.min(rect.width, rect.height)))
    chart.resize(size, size)
}

onMounted(() => {
    build()
    observer = new ResizeObserver(fit)
    observer.observe(box.value)
    fit()
})
// New numbers: the ring is redrawn.
watch(() => props.slices, build, {deep: true})
watch(() => props.centerValue, () => chart?.update('none'))
watch(() => props.centerLabel, () => chart?.update('none'))

onBeforeUnmount(() => {
    observer?.disconnect()
    observer = null
    chart?.destroy()
    chart = null
})
</script>

<template>
  <div ref="box" class="donut">
    <canvas ref="canvas"></canvas>
    <div ref="tip" class="donut-tip"></div>
  </div>
</template>
