<script setup>
import { nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { X } from '@lucide/vue'
import Composer from './components/Composer.vue'
import Message from './components/Message.vue'
import { getResults, getStatus, submitVideo } from './api'

const tasks = ref([])
const source = ref(null)
const busy = ref(false)
const history = ref()
const composer = ref()
const dock = ref()
const dialog = ref()
const preview = ref()
const previewError = ref(false)
const controller = new AbortController()
const { signal } = controller
let timer
let following = true

watch(source, (_, previous) => {
  if (previous && !tasks.value.some(task => task.source.url === previous.url)) {
    URL.revokeObjectURL(previous.url)
  }
})

onBeforeUnmount(() => {
  controller.abort()
  clearTimeout(timer)
  for (const task of tasks.value) URL.revokeObjectURL(task.source.url)
  if (source.value) URL.revokeObjectURL(source.value.url)
})

function openPreview(video) {
  previewError.value = false
  preview.value = video
  dialog.value.showModal()
}

function trackScroll() {
  const el = history.value
  following = el.scrollHeight - el.scrollTop - el.clientHeight < 48
}

async function scrollToReply(delivered = false) {
  await nextTick()
  const el = history.value
  if (!following || !el) return
  // Keep the first clip and the mode label in view for a multi-clip delivery.
  const reply = el.lastElementChild?.querySelector('.reply')
  if (delivered && reply && reply.offsetHeight > el.clientHeight) {
    el.scrollTop += reply.getBoundingClientRect().top - el.getBoundingClientRect().top - 8
  } else {
    el.scrollTop = el.scrollHeight
  }
}

async function execute(task) {
  if (busy.value) return
  busy.value = true
  task.error = ''
  task.retry = false
  try {
    if (!task.id) {
      const job = await submitVideo(task.source.file, task.options, signal)
      task.id = job.job_id
      task.status = job.status
    }
    while (!signal.aborted && task.status !== 'completed') {
      const state = await getStatus(task.id, signal)
      task.mock = state.is_mock
      task.status = state.status
      task.progress = state.progress
      task.message = state.message
      if (state.status === 'failed') {
        task.error = state.error_message || state.message || '剪辑失败，请重新提交。'
        return
      }
      if (state.status === 'completed') break
      scrollToReply()
      await new Promise(resolve => { timer = setTimeout(resolve, 1000) })
    }
    if (signal.aborted) return
    const results = await getResults(task.id, signal)
    task.mock = task.mock || results.is_mock
    task.message = results.message
    task.clips = results.clips
  } catch (error) {
    if (!signal.aborted) {
      task.error = error.message
      task.retry = Boolean(task.id)
    }
  } finally {
    busy.value = false
    scrollToReply(Boolean(task.clips?.length))
  }
}

function freezeWelcome(el) {
  el.style.setProperty('--welcome-top', el.offsetTop + 'px')
}

async function send(options) {
  if (busy.value || !source.value) return
  const first = !tasks.value.length
  const start = dock.value.getBoundingClientRect().top
  const task = reactive({ source: source.value, options, status: 'uploading' })
  tasks.value.push(task)
  source.value = null
  following = true
  execute(task)
  await nextTick()
  if (first && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    const delta = start - dock.value.getBoundingClientRect().top
    dock.value.animate([{ transform: 'translateY(' + delta + 'px)' }, { transform: 'translateY(0)' }],
      { duration: 560, easing: 'cubic-bezier(.22,.72,.23,1)' })
  }
  scrollToReply()
}
</script>

<template>
  <header><img src="/mark.svg" alt="" />智剪 AI</header>
  <main :class="{ chat: tasks.length }">
    <div v-if="tasks.length" ref="history" class="history" @scroll="trackScroll">
      <Message v-for="(task, index) in tasks" :key="index" :task="task" :busy="busy"
        @preview="openPreview" @reuse="composer.reuse" @resume="execute" />
    </div>
    <Transition name="fade" @before-leave="freezeWelcome">
      <div v-if="!tasks.length" class="welcome">
        <h1>今天，想剪些什么？</h1>
        <p>上传视频，让 AI 帮你找到想要的片段。</p>
      </div>
    </Transition>
    <div ref="dock" class="dock">
      <Composer ref="composer" v-model:source="source" :busy="busy" @preview="openPreview" @send="send" />
    </div>
  </main>
  <dialog ref="dialog" aria-label="原视频预览" @close="preview = null" @click.self="dialog.close()">
    <div v-if="preview">
      <div class="dialog-title"><strong>{{ preview.file.name }}</strong>
        <button aria-label="关闭预览" @click="dialog.close()"><X /></button>
      </div>
      <p v-if="previewError" class="error">浏览器无法播放此文件，请检查视频编码或更换文件。</p>
      <video v-else controls playsinline autoplay :src="preview.url" @error="previewError = true"></video>
    </div>
  </dialog>
</template>
