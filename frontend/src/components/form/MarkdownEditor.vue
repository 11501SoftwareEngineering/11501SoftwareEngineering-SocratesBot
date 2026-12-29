<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  Editor,
  defaultValueCtx,
  editorViewCtx,
  editorViewOptionsCtx,
  rootCtx,
  serializerCtx,
} from '@milkdown/kit/core'
import { Plugin } from '@milkdown/kit/prose/state'
import { Decoration, DecorationSet } from '@milkdown/kit/prose/view'
import type { Node as ProseNode } from '@milkdown/kit/prose/model'
import { history } from '@milkdown/kit/plugin/history'
import { listener, listenerConfigCtx, listenerCtx } from '@milkdown/kit/plugin/listener'
import { commonmark } from '@milkdown/kit/preset/commonmark'
import { gfm } from '@milkdown/kit/preset/gfm'
import { $prose, getMarkdown, replaceAll } from '@milkdown/kit/utils'
import '@milkdown/kit/prose/view/style/prosemirror.css'
import { markdownProseClass } from '@/lib/ui'
import { withinLimit } from './markdownLimit'
import { toStoredMarkdown } from './markdownSource'

const props = defineProps<{
  label: string
  id?: string
  describedBy?: string
  invalid?: boolean
  disabled?: boolean
  maxlength?: number
  placeholder?: string
}>()
const model = defineModel<string>({ default: '' })

const editable = computed(() => !props.disabled)
const attributes = computed(() => {
  if (!editable.value) return {}
  const attrs: Record<string, string> = {
    'aria-multiline': 'true',
    'aria-label': props.label,
  }
  if (props.id) attrs.id = props.id
  if (props.describedBy) attrs['aria-describedby'] = props.describedBy
  if (props.invalid) attrs['aria-invalid'] = 'true'
  return attrs
})
const root = ref<HTMLElement>()
let editor: Editor | undefined
let applying = false
let destroyed = false

const limit = $prose((ctx) => {
  const serialize = (doc: ProseNode) => ctx.get(serializerCtx)(doc)
  return new Plugin({
    filterTransaction: (tr, state) =>
      applying ||
      !tr.docChanged ||
      props.maxlength === undefined ||
      withinLimit(serialize(state.doc), serialize(tr.doc), props.maxlength),
  })
})

const placeholder = $prose(
  () =>
    new Plugin({
      props: {
        decorations: (state) => {
          const first = state.doc.firstChild
          if (!props.placeholder || !first || state.doc.textContent) return null
          return DecorationSet.create(state.doc, [
            Decoration.node(0, first.nodeSize, {
              class: 'is-empty',
              'data-placeholder': props.placeholder,
            }),
          ])
        },
      },
    }),
)

function applyViewState() {
  editor?.action((ctx) => {
    const view = ctx.get(editorViewCtx)
    view.setProps({
      editable: () => editable.value,
      attributes: () => attributes.value,
    })
    if (editable.value) view.dom.setAttribute('role', 'textbox')
    else view.dom.removeAttribute('role')
  })
}

function sync(value: string) {
  if (!editor || value === toStoredMarkdown(editor.action(getMarkdown()))) return
  applying = true
  try {
    editor.action(replaceAll(value))
  } finally {
    applying = false
  }
}

onMounted(async () => {
  const created = await Editor.make()
    .config((ctx) => {
      ctx.set(rootCtx, root.value!)
      ctx.set(defaultValueCtx, model.value)
      ctx.set(listenerConfigCtx, { debounce: 0 })
      ctx.set(editorViewOptionsCtx, {
        editable: () => editable.value,
        attributes: () => attributes.value,
      })
      ctx.get(listenerCtx).markdownUpdated((_ctx, markdown) => {
        if (!applying) model.value = toStoredMarkdown(markdown)
      })
    })
    .use(commonmark)
    .use(gfm)
    .use(listener)
    .use(history)
    .use(limit)
    .use(placeholder)
    .create()
  if (destroyed) {
    void created.destroy()
    return
  }
  editor = created
  applyViewState()
  sync(model.value)
})

watch([editable, attributes], applyViewState)

watch(model, sync)

onBeforeUnmount(() => {
  destroyed = true
  void editor?.destroy()
})
</script>

<template>
  <div
    ref="root"
    :class="[
      markdownProseClass,
      '[&_.ProseMirror]:outline-none [&_.is-empty]:before:float-left [&_.is-empty]:before:h-0 [&_.is-empty]:before:pointer-events-none [&_.is-empty]:before:text-muted-foreground [&_.is-empty]:before:content-[attr(data-placeholder)] [&_span[data-type=hardbreak]]:block [&_span[data-type=hardbreak]]:h-0',
      'max-h-[50dvh] min-h-[96px] overflow-y-auto rounded-lg border bg-background px-4 py-3 text-body-lg text-foreground',
      editable
        ? 'border-border shadow-input hover:border-muted-foreground focus-within:border-foreground focus-within:ring-[3px] focus-within:ring-ring/50'
        : 'border-secondary',
    ]"
  />
</template>
