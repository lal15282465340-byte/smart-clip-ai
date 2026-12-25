<script setup>
import { computed, nextTick, ref } from 'vue'
import { ArrowUp, Scissors, Sparkles, Video, Plus, Play, X, RefreshCw, LoaderCircle } from '@lucide/vue'
import Toolbar from './Toolbar.vue'

const props = defineProps({ busy: Boolean })
const emit = defineEmits(['send', 'preview'])
const source = defineModel('source')
const mode = ref('custom')
const instruction = ref('')
const options = ref({ target_duration: 60, max_clips: 3, aspect_ratio: '9:16', subtitles: true })
const picker = ref()
const prompt = ref()
const error = ref('')
const dragging = ref(false)
const unreadable = ref(false)
const custom = computed(() => mode.value === 'custom')
const ready = computed(() => Boolean(source.value && !props.busy && (!custom.value || instruction.value.trim())))

function choose(files) {
  dragging.value = false
  if (!files.length) return
  const file = files[0]
  if (files.length > 1) error.value = '请一次选择一个视频。'
  else if (!/\.(mp4|mov)$/i.test(file.name)) error.value = '请选择 MP4 或 MOV 格式的视频。'
  else if (!file.size) error.value = '视频文件为空，请重新选择。'
  else if (file.size > 300 * 1024 ** 2) error.value = '视频大小不能超过 300 MiB。'
  else {
    error.value = ''
    unreadable.value = false
    source.value = {
      file, url: URL.createObjectURL(file),
      size: file.size < 1024 ** 2 ? Math.ceil(file.size / 1024) + ' KB' : (file.size / 1024 ** 2).toFixed(1) + ' MB',
    }
  }
}

function reuse(video) {
  error.value = ''
  unreadable.value = false
  source.value = video
  nextTick(() => prompt.value.focus())
}
defineExpose({ reuse })

function send() {
  if (!ready.value) return
  emit('send', { ...options.value, mode: mode.value, instruction: instruction.value.trim() })
  error.value = ''
  instruction.value = ''
}

function enter(event) {
  if (event.isComposing || event.shiftKey) return
  event.preventDefault()
  if (custom.value && !instruction.value.trim()) error.value = '请输入剪辑指令，或选择自动寻找精彩内容。'
  else if (!source.value) error.value = '请先上传视频。'
  else send()
}
</script>

<template>
  <form class="composer" @submit.prevent="send" @dragover.prevent="dragging = true"
    @dragleave="!$event.currentTarget.contains($event.relatedTarget) && (dragging = false)" @drop.prevent="choose($event.dataTransfer.files)">
    <div class="modes" role="group" aria-label="剪辑模式">
      <button type="button" :aria-pressed="custom" @click="mode = 'custom'; error = ''">
        <Scissors />按指令剪辑
      </button>
      <button type="button" :aria-pressed="!custom" @click="mode = 'auto'; error = ''">
        <Sparkles />自动寻找精彩内容
      </button>
    </div>
    <div class="panel" :class="{ dragging }">
      <input ref="picker" type="file" accept=".mp4,.mov" hidden
        @change="choose($event.target.files); $event.target.value = ''" />
      <div class="entry">
        <button v-if="!source" type="button" class="upload" title="点击或拖入 MP4、MOV，最大 300 MiB" @click="picker.click()">
          <span class="camera"><Video :size="25" /><Plus :size="13" /></span>上传视频
        </button>
        <div v-else class="attachment">
          <button type="button" class="thumbnail" aria-label="预览视频" @click="emit('preview', source)">
            <video :key="source.url" :src="source.url + '#t=0.1'" preload="auto" muted playsinline @error="unreadable = true" />
            <span v-if="unreadable">无法预览</span><Play v-else fill="currentColor" />
          </button>
          <button type="button" class="remove" aria-label="移除视频" @click="source = null; error = ''"><X :size="14" /></button>
        </div>
        <div class="writing">
          <div v-if="source" class="filename">
            <strong :title="source.file.name">{{ source.file.name }}</strong>{{ source.size }}
            <button type="button" @click="picker.click()"><RefreshCw :size="13" />更换</button>
          </div>
          <textarea ref="prompt" v-model="instruction" aria-label="剪辑指令" :required="custom"
            :placeholder="custom ? '描述你想剪辑的内容……' : 'AI 将自动寻找精彩内容，也可补充偏好……'"
            @input="error = ''" @keydown.enter="enter"></textarea>
        </div>
      </div>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <div class="actions">
        <Toolbar v-model="options" />
        <button class="send" type="submit" :disabled="!ready" aria-label="发送剪辑任务"
          :title="busy ? '任务处理中' : !source ? '请先上传视频' : !ready ? '请填写剪辑指令' : '发送剪辑任务'">
          <LoaderCircle v-if="busy" class="spin" /><ArrowUp v-else :size="23" :stroke-width="2.2" />
        </button>
      </div>
    </div>
  </form>
</template>
