<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { api, type AiConfigResponse, type AiJobResponse } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { errorText } from "../../shared/labels";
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
const people = computed(() => store.members.filter((m) => !m.is_bot_confirmed));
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
  <div class="page-stack">
    <div class="stack">
      <ErrorNotice :message="error" />
      <p class="note">使用整个数据集。文案要放进报告时，上面的互动范围要和报告相同。</p>
    </div>
    <PageSection
      title="深度叙事"
      note="挑出完整的对话片段分期阅读，再合并成群史、大事记、梗史、人物志和名场面。预算不够时会少读几段，不会把一段对话切断。"
    >
      <div class="cluster">
        <el-checkbox v-model="story.awards">颁奖典礼</el-checkbox>
        <el-checkbox v-model="story.theatre">虚构小剧场</el-checkbox>
        <el-checkbox v-model="story.captions">附上已有的图片说明</el-checkbox>
      </div>
      <div v-if="story.theatre" class="cluster cluster--end">
        <label class="labelled">
          小剧场风格
          <el-select v-model="story.style" aria-label="小剧场风格" class="pick">
            <el-option value="campus" label="校园社团" />
            <el-option value="fantasy" label="异世界酒馆" />
            <el-option value="mecha" label="近未来机库" />
            <el-option value="custom" label="自己写一个世界观" />
          </el-select>
        </label>
        <label v-if="story.style === 'custom'" class="labelled world">
          世界观
          <el-input v-model="story.world" maxlength="300" placeholder="例如：海边灯塔里的值夜人" />
        </label>
      </div>
      <el-radio-group v-model="story.confirm" aria-label="确认方式" class="confirm">
        <el-radio value="strict">每一批都给我看过再发，汇总前再确认一次</el-radio>
        <el-radio value="preauthorized">一次授权，在预算内自动完成</el-radio>
      </el-radio-group>
      <div>
        <el-button
          type="primary"
          :loading="busy === 'story'"
          :disabled="busy !== null || (story.theatre && story.style === 'custom' && !story.world.trim())"
          @click="preview('story')"
        >
          预览要发送的内容
        </el-button>
      </div>
    </PageSection>

    <div class="columns">
      <PageSection title="卡片短评" note="每张卡写一两句，第一张卡附一句海报结语。只发送统计数字，不发送聊天原文。">
        <el-checkbox-group v-model="modules" class="cluster">
          <el-checkbox v-for="m in MODULES" :key="m.id" :value="m.id">{{ m.name }}</el-checkbox>
        </el-checkbox-group>
        <div>
          <el-button type="primary" :loading="busy === 'cards'" :disabled="busy !== null || !modules.length" @click="preview('cards')">
            预览要发送的内容
          </el-button>
        </div>
      </PageSection>

      <PageSection title="个人短评" note="用在个人回顾和个人海报里。本人至少要有 30 条发言，写完必须由你复核。">
        <div class="cluster">
          <el-select v-model="member" filterable placeholder="选择成员" aria-label="成员" class="pick">
            <el-option v-for="m in people" :key="m.member_key" :value="m.member_key" :label="m.display_name" />
          </el-select>
          <el-button type="primary" :loading="busy === 'person'" :disabled="busy !== null || !member" @click="preview('person')">
            预览要发送的内容
          </el-button>
        </div>
      </PageSection>
    </div>
  </div>
</template>

<style scoped>
.pick {
  width: 200px;
}
.world {
  flex: 1 1 260px;
}
.confirm {
  flex-direction: column;
  align-items: flex-start;
}
</style>
