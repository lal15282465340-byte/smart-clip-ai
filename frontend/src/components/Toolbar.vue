<script setup>
import { ElDropdown, ElDropdownItem, ElDropdownMenu, ElSwitch } from 'element-plus'
import { Clock3, Layers, RectangleVertical, RectangleHorizontal, ChevronDown, Check } from '@lucide/vue'

const options = defineModel({ required: true })
const fields = [
  { key: 'target_duration', label: '单条目标时长', values: [30, 60, 90], unit: ' 秒', icon: Clock3 },
  { key: 'max_clips', label: '生成数量', values: [1, 2, 3], unit: ' 条', icon: Layers },
  { key: 'aspect_ratio', label: '视频比例', values: ['9:16', '16:9'], unit: '' },
]
</script>

<template>
  <div class="tools">
    <ElDropdown v-for="field in fields" :key="field.key" trigger="click" placement="bottom-start"
      popper-class="choices" :show-arrow="false" @command="options[field.key] = $event">
      <button type="button" class="tool" :title="field.label"
        :aria-label="field.label + ' ' + options[field.key] + field.unit">
        <component :is="field.icon || (options.aspect_ratio === '9:16' ? RectangleVertical : RectangleHorizontal)" />
        {{ options[field.key] }}{{ field.unit }}<ChevronDown :size="13" />
      </button>
      <template #dropdown>
        <ElDropdownMenu>
          <ElDropdownItem v-for="value in field.values" :key="value" :command="value"
            :class="{ chosen: options[field.key] === value }">
            {{ value }}{{ field.unit }}<Check v-if="options[field.key] === value" :size="14" />
          </ElDropdownItem>
        </ElDropdownMenu>
      </template>
    </ElDropdown>
    <label class="captions">中文字幕<ElSwitch v-model="options.subtitles" size="small" aria-label="中文字幕" /></label>
  </div>
</template>
