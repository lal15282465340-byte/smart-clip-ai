<script setup>
import { CheckCircle2, LoaderCircle, Play, RotateCcw } from '@lucide/vue'
import ClipCard from './ClipCard.vue'

defineProps({ task: Object, busy: Boolean })
defineEmits(['reuse', 'preview', 'resume'])
const stages = {
  uploading: '正在上传视频',
  queued: '等待处理',
  transcribing: '正在识别视频语音',
  analyzing: '正在分析视频内容与剪辑需求',
  editing: '正在筛选并剪辑视频片段',
  completed: '正在获取剪辑结果',
}
</script>

<template>
  <section class="turn">
    <div class="bubble">
      <button class="original" @click="$emit('preview', task.source)">
        <span class="thumbnail">
          <video :src="task.source.url + '#t=0.1'" muted playsinline preload="metadata"></video><Play :size="16" fill="currentColor" />
        </span>
        <span>{{ task.source.file.name }}<small>{{ task.source.size }}</small></span>
      </button>
      <p>{{ task.options.instruction || '自动寻找精彩内容' }}</p>
      <button class="reuse" @click="$emit('reuse', task.source)"><RotateCcw :size="13" />复用原视频</button>
    </div>
    <div class="reply">
      <img src="/mark.svg" alt="智剪 AI" width="28" height="28" />
      <div class="response">
        <div class="status" aria-live="polite">
          <strong v-if="task.mock" class="mock">模拟模式 · Mock</strong>
          <template v-if="task.error">
            <span class="error">{{ task.error }}</span>
            <button v-if="task.retry" :disabled="busy" @click="$emit('resume', task)">重新查询</button>
          </template>
          <template v-else-if="task.clips">
            <CheckCircle2 :size="17" /><span>{{ task.clips.length ? '剪辑完成' : task.message || '未找到匹配的片段。' }}</span>
          </template>
          <template v-else>
            <LoaderCircle class="spin" :size="17" />{{ stages[task.status] || task.message }}
            <small v-if="task.status === 'editing' && task.options.subtitles">含中文字幕烧录</small>
          </template>
        </div>
        <div v-if="!task.error && !task.clips && task.progress != null" class="progress">
          <progress :value="task.progress" max="100" aria-label="阶段进度" />阶段进度（估算）{{ task.progress }}%
        </div>
        <ClipCard v-for="clip in task.clips" :key="clip.clip_id" :clip="clip" :mock="task.mock" :ratio="task.options.aspect_ratio" />
      </div>
    </div>
  </section>
</template>
