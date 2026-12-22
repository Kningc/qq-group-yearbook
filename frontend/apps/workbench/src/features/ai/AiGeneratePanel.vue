<script setup lang="ts">
import { reactive, ref } from "vue";
import MemberPicker from "./MemberPicker.vue";
import { api, type AiConfigResponse, type AiJobResponse } from "../../shared/api/client";
import { errorText, SCOPE_LABELS } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";

const props = defineProps<{ config: AiConfigResponse }>();
const emit = defineEmits<{ (e: "preview", job: AiJobResponse): void }>();

const MODULES = [
  { id: "group-overview", name: "核心总览" },
  { id: "time-rhythm", name: "时间节奏" },
  { id: "topics-words", name: "话题与热词" },
  { id: "memes-repeats", name: "群梗与复读" },
  { id: "emotes-stickers", name: "表情与贴纸" },
  { id: "social-network", name: "互动网络" },
  { id: "group-records", name: "群纪录" },
];

const store = useWorkbenchStore();
const story = reactive({
  awards: true,
  theatre: false,
  style: "campus" as "campus" | "fantasy" | "mecha" | "custom",
  world: "",
  captions: false,
  confirm: props.config.default_confirm_mode,
});
const modules = ref<string[]>(["group-overview"]);
const member = ref("");
const busy = ref<string | null>(null);
const error = ref<string | null>(null);

async function preview(kind: "story" | "cards" | "person"): Promise<void> {
  const dataset = store.activeDatasetId;
  if (!dataset) return;
  busy.value = kind;
  error.value = null;
  // Same timezone and interaction scope as the reports created next to it.
  const scope = {
    timezone: store.filters.timezone,
    interaction_scope: store.filters.interactionScope,
  };
  try {
    const job = await api.previewAi(
      dataset,
      kind === "story"
        ? {
            mode: "mapreduce",
            ...scope,
            confirm_mode: story.confirm,
            use_captions: story.captions,
            awards: story.awards,
            theatre: story.theatre,
            ...(story.style === "custom"
              ? { theatre_world: story.world }
              : { theatre_style: story.style }),
          }
        : {
            mode: "microcopy",
            ...scope,
            ...(kind === "cards" ? { modules: modules.value } : { member_key: member.value }),
          },
    );
    emit("preview", job);
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = null;
  }
}
</script>

<template>
  <div class="stack">
    <p v-if="error" class="banner-err" role="alert">{{ error }}</p>
    <p class="hint">
      范围：整个数据集，{{ SCOPE_LABELS[store.filters.interactionScope] ?? "全部互动" }}。要放进报告，互动范围须与报告相同。顶部的日期、成员和类型筛选不影响这里。
    </p>
    <section class="panel stack">
      <div>
        <h3>深度叙事</h3>
        <p class="hint">
          挑选完整的对话片段分期阅读，再合并成群史、大事记、梗史、人物志和名场面。预算放不下时减少片段，不会切断对话。
        </p>
      </div>
      <div class="row">
        <label class="check"><input v-model="story.awards" type="checkbox">颁奖典礼</label>
        <label class="check"><input v-model="story.theatre" type="checkbox">虚构小剧场</label>
        <label class="check"><input v-model="story.captions" type="checkbox">附上已有的图片说明</label>
      </div>
      <div v-if="story.theatre" class="row">
        <label class="field">
          小剧场风格
          <select v-model="story.style">
            <option value="campus">校园社团</option>
            <option value="fantasy">异世界酒馆</option>
            <option value="mecha">近未来机库</option>
            <option value="custom">自定义世界观</option>
          </select>
        </label>
        <label v-if="story.style === 'custom'" class="field world">
          世界观
          <input v-model="story.world" maxlength="300" placeholder="例如：海边灯塔里的值夜人">
        </label>
      </div>
      <div class="row">
        <label class="field">
          确认方式
          <select v-model="story.confirm">
            <option value="strict">逐批确认，汇总前再确认一次</option>
            <option value="preauthorized">一次授权，在预算内自动完成</option>
          </select>
        </label>
        <button
          type="button"
          class="btn-primary"
          :disabled="busy !== null || (story.theatre && story.style === 'custom' && !story.world.trim())"
          @click="preview('story')"
        >
          {{ busy === "story" ? "正在挑选片段…" : "预览要发送的内容" }}
        </button>
      </div>
    </section>

    <section class="panel stack">
      <div>
        <h3>卡片短评</h3>
        <p class="hint">每张卡写一两句短评，第一张卡附一句海报结语。只发送统计摘要，不发送聊天原文。</p>
      </div>
      <div class="row">
        <label v-for="m in MODULES" :key="m.id" class="check">
          <input v-model="modules" type="checkbox" :value="m.id">{{ m.name }}
        </label>
      </div>
      <div class="row">
        <button
          type="button"
          class="btn-primary"
          :disabled="busy !== null || !modules.length"
          @click="preview('cards')"
        >
          {{ busy === "cards" ? "正在准备…" : "预览要发送的内容" }}
        </button>
      </div>
    </section>

    <section class="panel stack">
      <div>
        <h3>个人短评</h3>
        <p class="hint">用于个人回顾和个人海报。该成员的有效发言要达到 30 条，写完必须人工复核。</p>
      </div>
      <div class="row">
        <MemberPicker v-model="member" :members="store.members" />
        <button
          type="button"
          class="btn-primary"
          :disabled="busy !== null || !member"
          @click="preview('person')"
        >
          {{ busy === "person" ? "正在准备…" : "预览要发送的内容" }}
        </button>
      </div>
    </section>
  </div>
</template>

<style scoped src="../../shared/ai/ai.css"></style>
<style scoped>
.row {
  align-items: end;
}
.world {
  flex: 1 1 260px;
}
</style>
