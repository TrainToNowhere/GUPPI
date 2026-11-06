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
          background: '#252528',
          primaryColor: '#35261b',
          primaryTextColor: '#f7f3ed',
          primaryBorderColor: '#b98a5f',
          lineColor: '#c4bbb1',
          secondaryColor: '#1e2022',
          tertiaryColor: '#2d2c2d',
          fontFamily: 'Inter, sans-serif',
          fontSize: '14px',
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
