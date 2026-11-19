<script setup>
import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {renderMarkdown} from '../markdown'
import {token, tokenRgb} from '../colour'

// Renders markdown-it HTML and upgrades mermaid fences to diagrams. The
// dynamic import keeps mermaid out of the initial bundle: most notes never
// contain a diagram.
const props = defineProps({source: {type: String, default: ''}})
const root = ref(null)
const html = computed(() => renderMarkdown(props.source))

let mermaidReady = false

// The app's colours are CSS variables; mermaid needs plain rgb values (it
// cannot parse oklch). So they are resolved here.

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
          background: tokenRgb('--ui-panel'),
          primaryColor: tokenRgb('--ui-chip'),
          primaryTextColor: tokenRgb('--ui-text'),
          primaryBorderColor: tokenRgb('--ui-accent'),
          lineColor: tokenRgb('--ui-muted'),
          secondaryColor: tokenRgb('--ui-raise'),
          tertiaryColor: tokenRgb('--ui-bar-fill'),
          fontFamily: token('--ui-font'),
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
