<script setup>
import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {renderMarkdown} from '../markdown'

// Renders markdown-it HTML and upgrades mermaid fences to diagrams. The
// dynamic import keeps mermaid out of the initial bundle: most notes never
// contain a diagram.
const props = defineProps({source: {type: String, default: ''}})
const root = ref(null)
const html = computed(() => renderMarkdown(props.source))

let mermaidReady = false

// The app's colours are CSS variables; mermaid needs plain values. So they
// are read out here, with the old literals as fallback.
function theme(name, fallback) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return value || fallback
}

async function drawDiagrams() {
  await nextTick()
  const nodes = root.value ? [...root.value.querySelectorAll('pre.mermaid')] : []
  if (!nodes.length) return
  try {
    const {default: mermaid} = await import('mermaid')
    if (!mermaidReady) {
      mermaid.initialize({
        startOnLoad: false,
        securityLevel: 'strict',
        theme: 'base',
        themeVariables: {
          background: theme('--surface', '#252528'),
          primaryColor: theme('--accent-900', '#35261b'),
          primaryTextColor: theme('--text', '#f7f3ed'),
          primaryBorderColor: theme('--accent-500', '#b98a5f'),
          lineColor: theme('--text-muted', '#c4bbb1'),
          secondaryColor: theme('--bg', '#1e2022'),
          tertiaryColor: theme('--accent', '#2d2c2d'),
          fontFamily: theme('--font', 'Inter, sans-serif'),
          // Mermaid wants px; the note's own text size already is.
          fontSize: getComputedStyle(root.value).fontSize,
        },
      })
      mermaidReady = true
    }
    await mermaid.run({nodes})
  } catch (error) {
    // A broken diagram must not take the rest of the note down with it.
    nodes.forEach((node) => node.classList.add('mermaid-error'))
    console.error('mermaid rendering failed', error)
  }
}

onMounted(drawDiagrams)
watch(() => props.source, drawDiagrams)
</script>

<template>
  <div ref="root" class="markdown-content" v-html="html"></div>
</template>
