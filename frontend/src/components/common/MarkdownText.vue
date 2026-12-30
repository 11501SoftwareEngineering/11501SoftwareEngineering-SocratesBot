<script setup lang="ts">
import VueMarkdown from 'vue-markdown-render'
import { markdownProseClass } from '@/lib/ui'

defineProps<{ text: string }>()

const options = Object.freeze({ html: false, linkify: false, breaks: true })
</script>

<template>
  <VueMarkdown :class="markdownProseClass" :source="text" :options="options" />
</template>
