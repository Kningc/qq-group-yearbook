<script setup lang="ts">
import type { SceneBundle } from "@qq-group-yearbook/recap-renderer";
import { computed, ref, watch } from "vue";
import { api, type RecapPlanDto, type RecapPrivacyOptionsDto } from "../../shared/api/client";
import PageSection from "../../shared/components/PageSection.vue";
import { errorText } from "../../shared/labels";
import { drawReport, imageWidth, type ImageLayout } from "./reportImage";
import { drawSharedNetwork, type SharedNetworkLayer } from "./sharedNetwork";
import type { DraftSaveResult } from "./usePlanEditor";

const props = defineProps<{
  plan: RecapPlanDto;
  bundle: SceneBundle;
  activeThemeId: string;
  /** Whose page the preview shows; the picture starts out as the same one. */
  personId?: string | null;
  draftPrivacy: RecapPrivacyOptionsDto;
  ensureSaved: () => Promise<DraftSaveResult>;
}>();

const emit = defineEmits<{
  (e: "update:draftPrivacy", val: RecapPrivacyOptionsDto): void;
  (e: "close"): void;
}>();

type Format = "png" | "html" | "zip" | "network";
const WHOLE_GROUP = "";

const exporting = ref<Format | null>(null);
const done = ref<string | null>(null);
const failed = ref<string | null>(null);
const notice = ref<string | null>(null);
const layout = ref<ImageLayout>("wide");
const networkLayer = ref<SharedNetworkLayer>("merged");

const people = computed(() => props.bundle.personalBundles ?? []);
const who = ref(props.personId ?? WHOLE_GROUP);
watch(people, (list) => {
  if (!list.some((p) => p.personId === who.value)) who.value = WHOLE_GROUP;
});
const person = computed(() => people.value.find((p) => p.personId === who.value) ?? null);

const frozen = computed(() => props.plan.status === "frozen");
const warnings = computed(() => [
  ...(props.bundle.manualCopyWarnings ?? []),
  ...(props.bundle.aiReviewFlags ?? []),
]);

/** Named after the report, without characters a file name cannot have. */
const fileName = (...parts: string[]) =>
  [props.bundle.groupTitle, ...parts].join(" ").replace(/[\\/:*?"<>|\s]+/g, " ").trim();

function download(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const sizeText = (bytes: number) =>
  bytes < 1_048_576 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1_048_576).toFixed(1)} MB`;

/** One at a time. Pending edits are saved first, and only what the preview showed is given out. */
async function run(format: Format, name: string, make: () => Promise<Blob>): Promise<void> {
  exporting.value = format;
  done.value = failed.value = notice.value = null;
  try {
    const saved = await props.ensureSaved();
    if (saved === "failed") {
      failed.value = "改动没有保存成功，所以没有导出";
    } else if (saved === "needs-review") {
      notice.value = "改动已保存，但草稿重新统计过，这次先没有导出。请核对预览后再点一次导出。";
    } else {
      const blob = await make();
      download(blob, name);
      done.value = `已导出“${name}”（${sizeText(blob.size)}）`;
    }
  } catch (err) {
    failed.value = errorText(err);
  } finally {
    exporting.value = null;
  }
}
const exportPng = () =>
  run("png", `${fileName(person.value?.displayName ?? "")}.png`, async () => {
    const page = await api.exportPlanHtml(props.plan.plan_id, props.activeThemeId, person.value?.personId);
    return drawReport(await page.blob.text(), imageWidth(layout.value, props.activeThemeId));
  });
const exportHtml = () =>
  run("html", `${fileName()}.html`, async () => (await api.exportPlanHtml(props.plan.plan_id, props.activeThemeId)).blob);
const exportZip = () =>
  run("zip", `${fileName("网站")}.zip`, async () => (await api.exportPlanZip(props.plan.plan_id, props.activeThemeId)).blob);
const exportNetwork = () =>
  run("network", `${fileName("关系网")}.png`, async () =>
    drawSharedNetwork(
      await api.getPlanNetwork(props.plan.plan_id, networkLayer.value),
      Boolean(props.draftPrivacy.anonymous_mode),
    ),
  );

function patch<K extends keyof RecapPrivacyOptionsDto>(key: K, val: RecapPrivacyOptionsDto[K]): void {
  emit("update:draftPrivacy", { ...props.draftPrivacy, [key]: val });
}
/** All but anonymity are on unless switched off. */
const isOn = (key: (typeof OPTIONS)[number]["key"]) =>
  key === "anonymous_mode" ? Boolean(props.draftPrivacy[key]) : props.draftPrivacy[key] !== false;
const OPTIONS = [
  { key: "anonymous_mode", name: "全员匿名", hint: "所有名字换成“成员#01”这样的代号" },
  { key: "enable_personal_views", name: "每个人的个人回顾", hint: "设为隐藏的成员不会有" },
  { key: "embed_stickers", name: "表情包图片", hint: "普通照片不会放进去" },
  { key: "allow_selected_quotes", name: "聊天原话", hint: "关掉后名场面只留标题和经过，接龙也不放" },
] as const;
const LAYOUTS = [
  { value: "wide", label: "电脑版式" },
  { value: "phone", label: "手机版式" },
];
const LAYERS: { value: SharedNetworkLayer; label: string }[] = [
  { value: "merged", label: "@ 和引用合计" },
  { value: "at", label: "只看 @" },
  { value: "reply", label: "只看引用回复" },
  { value: "mutual", label: "双方都有回应" },
  { value: "repeat", label: "一起复读" },
];
</script>

<template>
  <el-drawer
    :model-value="true"
    title="导出"
    size="min(460px, 96vw)"
    append-to-body
    class="export-drawer"
    @close="emit('close')"
  >
    <div class="page-stack">
      <div class="stack">
        <el-alert v-if="failed" type="error" :closable="false" show-icon :title="failed" data-testid="export-error" />
        <el-alert v-if="notice" type="warning" :closable="false" show-icon :title="notice" data-testid="export-notice" />
        <el-alert v-if="done" type="success" :closable="false" show-icon :title="done" data-testid="export-done" />
        <el-alert v-if="warnings.length" type="warning" :closable="false" show-icon title="导出前请再看一眼">
          <div v-for="w in warnings" :key="w">{{ w }}</div>
        </el-alert>

        <section class="format">
          <h3>图片</h3>
          <p class="note">整份报告原样变成一张 PNG 长图，从封面到最后一行都在。</p>
          <div class="cluster">
            <el-select v-model="who" filterable aria-label="图片里是谁的回顾" class="who">
              <el-option :value="WHOLE_GROUP" label="整个群" />
              <el-option v-for="p in people" :key="p.personId" :value="p.personId" :label="`${p.displayName}的个人回顾`" />
            </el-select>
            <el-segmented v-model="layout" :options="LAYOUTS" aria-label="图片版式" />
          </div>
          <el-button type="primary" size="large" :loading="exporting === 'png'" :disabled="exporting !== null" @click="exportPng">
            导出图片
          </el-button>
        </section>

        <section class="format">
          <h3>网页</h3>
          <p class="note">一个 HTML 文件，断网双击就能看。可以换样式，也能翻看每个人的个人回顾。</p>
          <el-button size="large" :loading="exporting === 'html'" :disabled="exporting !== null" @click="exportHtml">导出网页</el-button>
        </section>
      </div>

      <PageSection title="放进去哪些内容" note="改了马上能在预览里看到。账号和好友备注永远不会导出。">
        <p v-if="frozen" class="note">报告已冻结，这里不能再改。成员改名和隐藏仍会生效。</p>
        <ul class="plain-list plain-list--ruled options">
          <li v-for="o in OPTIONS" :key="o.key">
            <span>{{ o.name }}<br><span class="note">{{ o.hint }}</span></span>
            <el-switch
              :model-value="isOn(o.key)"
              :disabled="frozen"
              :aria-label="o.name"
              @update:model-value="patch(o.key, Boolean($event))"
            />
          </li>
        </ul>
      </PageSection>

      <el-collapse>
        <el-collapse-item title="其他格式">
          <section class="format">
            <h3>网站压缩包</h3>
            <p class="note">ZIP 文件，每个人一个页面，用来放到自己的网站上。</p>
            <el-button :loading="exporting === 'zip'" :disabled="exporting !== null" @click="exportZip">导出压缩包</el-button>
          </section>
          <section class="format">
            <h3>关系网图片</h3>
            <p class="note">单独一张互动关系图，隐藏的成员不会出现。</p>
            <div class="cluster">
              <el-select v-model="networkLayer" aria-label="互动方式" class="who">
                <el-option v-for="l in LAYERS" :key="l.value" v-bind="l" />
              </el-select>
              <el-button :loading="exporting === 'network'" :disabled="exporting !== null" @click="exportNetwork">导出关系网</el-button>
            </div>
          </section>
        </el-collapse-item>
        <el-collapse-item v-if="isOn('embed_stickers')" title="表情包图片的清晰度">
          <div class="cluster cluster--end">
            <label class="labelled">
              最大边长
              <el-select
                :model-value="draftPrivacy.sticker_max_px ?? 192"
                :disabled="frozen"
                aria-label="表情包最大边长"
                class="pick"
                @update:model-value="patch('sticker_max_px', $event)"
              >
                <el-option :value="96" label="96 像素，最小" />
                <el-option :value="128" label="128 像素" />
                <el-option :value="192" label="192 像素，推荐" />
                <el-option :value="256" label="256 像素，更清楚" />
              </el-select>
            </label>
            <label class="labelled">
              总大小不超过
              <el-select
                :model-value="draftPrivacy.embed_max_total_bytes ?? 1_500_000"
                :disabled="frozen"
                aria-label="表情包总大小"
                class="pick"
                @update:model-value="patch('embed_max_total_bytes', $event)"
              >
                <el-option :value="300000" label="300 KB" />
                <el-option :value="800000" label="800 KB" />
                <el-option :value="1500000" label="1.5 MB，推荐" />
                <el-option :value="3000000" label="3 MB" />
              </el-select>
            </label>
          </div>
          <p class="note">
            现在放入 {{ Object.keys(bundle.embeddedAssets ?? {}).length }} 张，共 {{ sizeText(bundle.embeddedAssetBytes ?? 0) }}。
          </p>
        </el-collapse-item>
      </el-collapse>
    </div>
  </el-drawer>
</template>

<style scoped>
.format {
  display: grid;
  justify-items: start;
  gap: 10px;
  padding-bottom: 20px;
}
.format + .format {
  padding-top: 20px;
  border-top: 1px solid var(--line);
}
.format h3 {
  margin: 0;
  font-size: 16px;
}
.format .note {
  margin: -6px 0 0;
}
.options li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 8px 0;
}
.who {
  width: 200px;
}
.pick {
  width: 170px;
}
</style>
