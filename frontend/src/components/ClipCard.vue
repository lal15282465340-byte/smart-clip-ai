<script setup>
import { ref } from 'vue'
import { Download, Star } from '@lucide/vue'

defineProps({ clip: Object, ratio: String, mock: Boolean })
const failed = ref(false)
function time(seconds) {
  const tenths = Math.round(seconds * 10)
  const pad = value => String(value).padStart(2, '0')
  return pad(Math.floor(tenths / 600)) + ':' + pad(Math.floor(tenths / 10) % 60) +
    (tenths % 10 ? '.' + tenths % 10 : '')
}
</script>

<template>
  <article class="clip" :class="{ portrait: ratio === '9:16' }">
    <p v-if="failed" class="error" role="alert">视频加载失败，请尝试下载 MP4。</p>
    <video v-else :src="clip.video_url" :aria-label="clip.title" controls playsinline preload="metadata"
      @error="failed = true"></video>
    <div class="details">
      <h3>{{ clip.title }} <span v-if="mock" class="mock">Mock</span></h3>
      <small>原片 {{ time(clip.start) }} – {{ time(clip.end) }} · 成品 {{ clip.duration }} 秒</small>
      <p>{{ clip.reason }}</p>
      <span class="score"><Star :size="15" />AI 参考评分 {{ clip.score }}</span>
      <div class="downloads">
        <a v-if="clip.subtitle_url" :href="clip.subtitle_url" :download="clip.title + '.srt'">字幕 SRT</a>
        <a class="mp4" :href="clip.video_url" :download="clip.title + '.mp4'"><Download :size="15" />下载 MP4</a>
      </div>
    </div>
  </article>
</template>
