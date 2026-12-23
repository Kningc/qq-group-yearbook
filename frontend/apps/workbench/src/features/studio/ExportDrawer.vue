<script setup lang="ts">
import {
  PosterPreviewCard,
  type PersonalSceneBundle,
  type SceneBundle,
} from "@qq-group-yearbook/recap-renderer";
import { computed, ref, watch } from "vue";
import {
  api,
  type RecapPlanDto,
  type RecapPrivacyOptionsDto,
  type StudioMemberOptionDto,
  type ThemeManifestDto,
} from "../../shared/api/client";
import PageSection from "../../shared/components/PageSection.vue";
import { errorText } from "../../shared/labels";
import { drawSharedNetwork, type SharedNetworkLayer } from "./sharedNetwork";
import type { DraftSaveResult } from "./usePlanEditor";

const props = defineProps<{
  plan: RecapPlanDto;
  bundle: SceneBundle;
  themes: ThemeManifestDto[];
  memberOptions: StudioMemberOptionDto[];
  activeThemeId: string;
  draftPrivacy: RecapPrivacyOptionsDto;
  busy: boolean;
  ensureSaved?: () => Promise<DraftSaveResult>;
}>();

const emit = defineEmits<{
  (e: "update:draftPrivacy", val: RecapPrivacyOptionsDto): void;
  (e: "savePrivacy"): void;
  (e: "close"): void;
}>();

const posterScope = ref<"group" | "personal">("group");
const posterPresetId = ref<string>("group-card");
const posterPersonId = ref<string>("");
const networkLayer = ref<SharedNetworkLayer>("merged");
const exporting = ref<string | null>(null);
const exportMsg = ref<string | null>(null);
const exportErr = ref<string | null>(null);
const exportNotice = ref<string | null>(null);

const activeTheme = computed(
  () => props.themes.find((t) => t.id === props.activeThemeId) ?? props.themes[0] ?? null,
);

const filteredPresets = computed(() => {
  const all = activeTheme.value?.poster_presets ?? [];
  return all.filter((p) => p.scope === posterScope.value || p.scope === "both");
});

watch(
  [posterScope, activeTheme],
  () => {
    const first = filteredPresets.value[0];
    if (first) posterPresetId.value = first.id;
  },
  { immediate: true },
);

watch(
  () => props.memberOptions,
  (opts) => {
    if (!opts.length) {
      posterPersonId.value = "";
      if (posterScope.value === "personal") posterScope.value = "group";
    } else if (!posterPersonId.value || !opts.some((o) => o.person_id === posterPersonId.value)) {
      posterPersonId.value = opts[0].person_id;
    }
  },
  { immediate: true },
);

const previewPerson = computed<PersonalSceneBundle | null>(() => {
  const list = props.bundle.personalBundles ?? [];
  if (!list.length) return null;
  return list.find((p) => p.personId === posterPersonId.value) ?? list[0];
});

const embedSizeKb = computed(() => {
  const bytes = props.bundle.embeddedAssetBytes ?? 0;
  return (bytes / 1024).toFixed(1);
});


function patchPrivacy<K extends keyof RecapPrivacyOptionsDto>(
  key: K,
  val: RecapPrivacyOptionsDto[K],
): void {
  emit("update:draftPrivacy", { ...props.draftPrivacy, [key]: val });
}

function resetStatus(): void {
  exportErr.value = null;
  exportMsg.value = null;
  exportNotice.value = null;
}

watch(() => props.plan.plan_id, resetStatus);

function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Saves pending edits first; exports only what the user has already seen in the preview. */
async function readyToExport(): Promise<boolean> {
  const result = (await props.ensureSaved?.()) ?? "saved";
  if (result === "failed") {
    exportErr.value = "改动没有保存成功，所以没有导出";
  } else if (result === "needs-review") {
    exportNotice.value = "改动已保存，但草稿重新统计过，这次先没有导出。请核对预览后再点一次导出。";
  }
  return result === "saved";
}

type Format = "html" | "zip" | "poster" | "network";

/** One export at a time: save, ask the server or draw, then hand the file to the browser. */
async function run(format: Format, make: () => Promise<{ blob: Blob; filename: string }>): Promise<void> {
  exporting.value = format;
  resetStatus();
  try {
    if (!(await readyToExport())) return;
    const { blob, filename } = await make();
    triggerDownload(blob, filename);
    exportMsg.value = `已导出 ${filename}（${formatSize(blob.size)}）`;
  } catch (err) {
    exportErr.value = errorText(err);
  } finally {
    exporting.value = null;
  }
}
function formatSize(bytes: number): string {
  return bytes < 1_048_576 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1_048_576).toFixed(1)} MB`;
}
const exportHtml = () => run("html", () => api.exportPlanHtml(props.plan.plan_id, props.activeThemeId));
const exportZip = () => run("zip", () => api.exportPlanZip(props.plan.plan_id, props.activeThemeId));
const exportPoster = () =>
  run("poster", () =>
    api.exportPlanPoster(props.plan.plan_id, {
      scope: posterScope.value,
      person_id: posterScope.value === "personal" ? posterPersonId.value || null : null,
      preset_id: posterPresetId.value || null,
      theme_id: props.activeThemeId,
    }),
  );
const exportNetwork = () =>
  run("network", async () => ({
    blob: await drawSharedNetwork(
      await api.getPlanNetwork(props.plan.plan_id, networkLayer.value),
      Boolean(props.draftPrivacy.anonymous_mode),
    ),
    filename: `network_${props.plan.plan_id}_${networkLayer.value}_3x.png`,
  }));

const frozen = computed(() => props.plan.status === "frozen");
/** Stickers are embedded unless switched off, so an unset option counts as on. */
const option = (key: "anonymous_mode" | "enable_personal_views" | "embed_stickers" | "allow_selected_quotes") =>
  key === "anonymous_mode" ? Boolean(props.draftPrivacy[key]) : props.draftPrivacy[key] !== false;
const OPTIONS = [
  { key: "anonymous_mode", name: "全员匿名", hint: "所有名字换成“成员#01”这样的代号。" },
  { key: "enable_personal_views", name: "允许看每个人的个人回顾", hint: "设为隐藏的成员不会生成。" },
  { key: "embed_stickers", name: "放入热门贴纸的缩略图", hint: "普通照片不会放进去。" },
  { key: "allow_selected_quotes", name: "放入收藏片段里的原话", hint: "关掉后只显示标题和摘要，复读接龙也不放。" },
] as const;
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
    size="min(680px, 96vw)"
    append-to-body
    class="export-drawer"
    @close="emit('close')"
  >
    <div class="page-stack">
      <PageSection title="分享时露出什么" note="账号、内部编号和你给好友的备注永远不会写进导出文件。">
        <el-alert v-if="frozen" type="info" :closable="false" show-icon title="报告已冻结，这些选项不能再改。成员改名和隐藏仍会在每次导出时生效。" />
        <ul class="plain-list plain-list--ruled options">
          <li v-for="o in OPTIONS" :key="o.key">
            <span>{{ o.name }}<br><span class="note">{{ o.hint }}</span></span>
            <el-switch
              :model-value="option(o.key)"
              :disabled="frozen"
              :aria-label="o.name"
              @update:model-value="patchPrivacy(o.key, Boolean($event))"
            />
          </li>
        </ul>
        <div v-if="option('embed_stickers')" class="cluster cluster--end">
          <label class="labelled">
            贴纸最大边长
            <el-select
              :model-value="draftPrivacy.sticker_max_px ?? 192"
              :disabled="frozen"
              aria-label="贴纸最大边长"
              class="pick"
              @update:model-value="patchPrivacy('sticker_max_px', $event)"
            >
              <el-option :value="96" label="96 像素，最小" />
              <el-option :value="128" label="128 像素" />
              <el-option :value="192" label="192 像素，推荐" />
              <el-option :value="256" label="256 像素，更清楚" />
            </el-select>
          </label>
          <label class="labelled">
            贴纸总大小不超过
            <el-select
              :model-value="draftPrivacy.embed_max_total_bytes ?? 1_500_000"
              :disabled="frozen"
              aria-label="贴纸总大小"
              class="pick"
              @update:model-value="patchPrivacy('embed_max_total_bytes', $event)"
            >
              <el-option :value="300000" label="300 KB" />
              <el-option :value="800000" label="800 KB" />
              <el-option :value="1500000" label="1.5 MB，推荐" />
              <el-option :value="3000000" label="3 MB" />
            </el-select>
          </label>
          <p class="note">现在放入 {{ Object.keys(bundle.embeddedAssets ?? {}).length }} 张，共 {{ embedSizeKb }} KB</p>
        </div>
        <el-alert v-if="(bundle.manualCopyWarnings ?? []).length" type="error" :closable="false" show-icon title="你写的文字里可能有不该分享的内容">
          <div v-for="(w, i) in bundle.manualCopyWarnings" :key="i">{{ w }}</div>
        </el-alert>
        <el-alert v-if="(bundle.aiReviewFlags ?? []).length" type="warning" :closable="false" show-icon title="导出前请再看一眼">
          <div v-for="(f, i) in bundle.aiReviewFlags" :key="i">{{ f }}</div>
        </el-alert>
        <div v-if="!frozen">
          <el-button :disabled="busy" @click="emit('savePrivacy')">保存并更新预览</el-button>
        </div>
      </PageSection>

      <PageSection title="导出成什么" note="没有保存的改动会在导出前自动保存。">
        <el-alert v-if="exportErr" type="error" :closable="false" show-icon :title="exportErr" data-testid="export-error" />
        <el-alert v-if="exportNotice" type="warning" :closable="false" show-icon :title="exportNotice" data-testid="export-notice" />
        <el-alert v-if="exportMsg" type="success" :closable="false" show-icon :title="exportMsg" />
        <ul class="plain-list plain-list--ruled formats">
          <li>
            <div><strong>网页文件</strong><p class="note">一个 HTML 文件，断网双击就能看，适合直接发到群里。</p></div>
            <el-button type="primary" :loading="exporting === 'html'" :disabled="exporting !== null" @click="exportHtml">导出 HTML</el-button>
          </li>
          <li>
            <div><strong>海报</strong><p class="note">一张 PNG 图片，可以是群的，也可以是某个人的。</p></div>
            <el-button type="primary" :loading="exporting === 'poster'" :disabled="exporting !== null" @click="exportPoster">导出海报</el-button>
            <div class="cluster wide">
              <el-select v-model="posterScope" aria-label="海报内容" class="pick">
                <el-option value="group" label="整个群" />
                <el-option v-if="memberOptions.length" value="personal" label="某个成员" />
              </el-select>
              <el-select v-if="posterScope === 'personal'" v-model="posterPersonId" filterable aria-label="海报成员" class="pick">
                <el-option v-for="m in memberOptions" :key="m.person_id" :value="m.person_id" :label="m.display_name" />
              </el-select>
              <el-select v-model="posterPresetId" aria-label="海报尺寸" class="pick pick--wide">
                <el-option v-for="p in filteredPresets" :key="p.id" :value="p.id" :label="`${p.name} ${p.width}×${p.height}`" />
              </el-select>
            </div>
            <el-collapse class="wide">
              <el-collapse-item title="预览海报">
                <div class="poster">
                  <PosterPreviewCard :bundle="{ ...bundle, themeId: activeThemeId }" :scope="posterScope" :person="previewPerson" />
                </div>
              </el-collapse-item>
            </el-collapse>
          </li>
          <li>
            <div><strong>关系网图片</strong><p class="note">高清 PNG，隐藏的成员不会出现。</p></div>
            <el-button type="primary" :loading="exporting === 'network'" :disabled="exporting !== null" @click="exportNetwork">导出关系网</el-button>
            <el-select v-model="networkLayer" aria-label="互动方式" class="pick wide">
              <el-option v-for="l in LAYERS" :key="l.value" v-bind="l" />
            </el-select>
          </li>
          <li>
            <div><strong>网站压缩包</strong><p class="note">ZIP 文件，每个人一个页面，可以放到自己的网站上。</p></div>
            <el-button type="primary" :loading="exporting === 'zip'" :disabled="exporting !== null" @click="exportZip">导出 ZIP</el-button>
          </li>
        </ul>
      </PageSection>
    </div>
  </el-drawer>
</template>

<style scoped>
.options li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 8px 0;
}
.formats li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px 16px;
  padding: 16px 0;
}
.wide {
  grid-column: 1 / -1;
}
.pick {
  width: 170px;
}
.pick--wide {
  width: 250px;
}
.poster {
  display: flex;
  justify-content: center;
}
</style>
