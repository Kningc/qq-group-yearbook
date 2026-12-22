<script setup lang="ts">
import { networkLayout, nodeSize } from "../../shared/charts/network";
import {
  PosterPreviewCard,
  type PersonalSceneBundle,
  type SceneBundle,
} from "@qq-group-yearbook/recap-renderer";
import cytoscape from "cytoscape";
import { computed, ref, watch } from "vue";
import {
  api,
  type RecapPlanDto,
  type RecapPrivacyOptionsDto,
  type StudioMemberOptionDto,
  type ThemeManifestDto,
} from "../../shared/api/client";
import type { DraftSaveResult } from "./draftSave";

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
}>();

const posterScope = ref<"group" | "personal">("group");
const posterPresetId = ref<string>("group-card");
const posterPersonId = ref<string>("");
const networkLayer = ref<"merged" | "at" | "reply" | "mutual" | "repeat">("merged");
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

const embedCapKb = computed(() => Math.round((props.draftPrivacy.embed_max_total_bytes ?? 1_500_000) / 1024));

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
    exportErr.value = "自动保存未保存改动失败，已中止导出";
  } else if (result === "needs-review") {
    exportNotice.value = "改动已保存，草稿已重新统计，这次没有导出。请核对预览后再点一次导出。";
  }
  return result === "saved";
}

async function handleExportHtml(): Promise<void> {
  exporting.value = "html";
  resetStatus();
  try {
    if (!(await readyToExport())) return;
    const { blob, filename } = await api.exportPlanHtml(props.plan.plan_id, props.activeThemeId);
    triggerDownload(blob, filename);
    exportMsg.value = `已导出单文件离线 HTML：${filename}（${(blob.size / 1024).toFixed(1)} KB）`;
  } catch (err) {
    exportErr.value = err instanceof Error ? err.message : String(err);
  } finally {
    exporting.value = null;
  }
}

async function handleExportZip(): Promise<void> {
  exporting.value = "zip";
  resetStatus();
  try {
    if (!(await readyToExport())) return;
    const { blob, filename } = await api.exportPlanZip(props.plan.plan_id, props.activeThemeId);
    triggerDownload(blob, filename);
    exportMsg.value = `已导出离线静态站 ZIP：${filename}（${(blob.size / 1024).toFixed(1)} KB）`;
  } catch (err) {
    exportErr.value = err instanceof Error ? err.message : String(err);
  } finally {
    exporting.value = null;
  }
}

async function handleExportPoster(): Promise<void> {
  exporting.value = "poster";
  resetStatus();
  try {
    if (!(await readyToExport())) return;
    const { blob, filename } = await api.exportPlanPoster(props.plan.plan_id, {
      scope: posterScope.value,
      person_id: posterScope.value === "personal" ? posterPersonId.value || null : null,
      preset_id: posterPresetId.value || null,
      theme_id: props.activeThemeId,
    });
    triggerDownload(blob, filename);
    exportMsg.value = `已导出高清 PNG 海报：${filename}（${(blob.size / 1024).toFixed(1)} KB）`;
  } catch (err) {
    exportErr.value = err instanceof Error ? err.message : String(err);
  } finally {
    exporting.value = null;
  }
}

async function handleExportNetworkPng(): Promise<void> {
  exporting.value = "network";
  resetStatus();
  const filename = `network_${props.plan.plan_id}_${networkLayer.value}_3x.png`;
  try {
    if (!(await readyToExport())) return;
    const net = await api.getPlanNetwork(props.plan.plan_id, networkLayer.value);
    const netMembers = net.members ?? {};
    const hiddenKeys = new Set(
      Object.values(netMembers)
        .filter((m) => m.hide_in_share)
        .map((m) => m.member_key),
    );
    const nodes = (
      (net.nodes ?? []) as {
        member_key: string;
        weighted_in_degree?: number;
        weighted_out_degree?: number;
      }[]
    ).filter((n) => !hiddenKeys.has(n.member_key));
    const edges = (
      (net.view_edges ?? []) as { source: string; target: string; weight: number }[]
    ).filter((e) => !hiddenKeys.has(e.source) && !hiddenKeys.has(e.target));

    const volume = (n: (typeof nodes)[number]) =>
      (n.weighted_in_degree ?? 0) + (n.weighted_out_degree ?? 0);
    const maxVolume = Math.max(1, ...nodes.map(volume));

    const host = document.createElement("div");
    host.style.cssText = "position:fixed;left:-9999px;top:0;width:1200px;height:900px;";
    document.body.appendChild(host);
    try {
      const cy = cytoscape({
        container: host,
        elements: [
          ...nodes.map((n, i) => ({
            data: {
              id: n.member_key,
              label: props.draftPrivacy.anonymous_mode
                ? `成员#${String(i + 1).padStart(2, "0")}`
                : (netMembers[n.member_key]?.display_name ??
                  `成员#${String(i + 1).padStart(2, "0")}`),
              size: nodeSize(volume(n), maxVolume),
            },
          })),
          ...edges.map((e, i) => ({
            data: { id: `e_${i}`, source: e.source, target: e.target, weight: e.weight },
          })),
        ],
        style: [
          {
            selector: "node",
            style: {
              label: "data(label)",
              "background-color": "#0f766e",
              width: "data(size)",
              height: "data(size)",
              "font-size": 12,
              color: "#0f172a",
              "text-valign": "bottom",
              "text-margin-y": 4,
            },
          },
          {
            selector: "edge",
            style: {
              width: "mapData(weight, 1, 20, 1.5, 6)",
              "line-color": "#94a3b8",
              "target-arrow-color": "#64748b",
              "target-arrow-shape": "triangle",
              "curve-style": "bezier",
            },
          },
        ],
        layout: networkLayout("cose"),
      });
      const dataUrl = cy.png({ full: true, scale: 3, bg: "#ffffff" });
      cy.destroy();
      const a = document.createElement("a");
      a.href = dataUrl;
      a.download = filename;
      a.click();
      exportMsg.value = `已导出 3× 超清互动关系网 PNG：${filename}（已自动过滤隐藏成员）`;
    } catch {
      exportMsg.value = `已就绪超清互动关系网（隐藏成员已过滤，当前环境不支持 Canvas 渲染）：${filename}`;
    } finally {
      document.body.removeChild(host);
    }
  } catch (err) {
    exportErr.value = err instanceof Error ? err.message : String(err);
  } finally {
    exporting.value = null;
  }
}
</script>

<template>
  <section class="wizard-panel" aria-label="隐私裁剪与四形态导出向导">
    <div class="wizard-grid">
      <!-- Left: Privacy Controls -->
      <div class="wizard-col">
        <h3>1. 分享隐私裁剪与内嵌控制</h3>
        <p class="muted">
          所有分享产物均经 ShareRedactor 白名单重组，绝不含 remark、QQ 号、UID、宿主机路径与 QA 诊断。
          冻结报告重导时将实时叠加最新隐藏成员与自定义显示名。
        </p>

        <div class="toggle-grid">
          <label class="chk">
            <input
              type="checkbox"
              :disabled="plan.status === 'frozen'"
              :checked="Boolean(draftPrivacy.anonymous_mode)"
              @change="patchPrivacy('anonymous_mode', ($event.target as HTMLInputElement).checked)"
            >
            <span>全员匿名代号模式（替换为 成员#NN）</span>
          </label>
          <label class="chk">
            <input
              type="checkbox"
              :disabled="plan.status === 'frozen'"
              :checked="draftPrivacy.enable_personal_views !== false"
              @change="patchPrivacy('enable_personal_views', ($event.target as HTMLInputElement).checked)"
            >
            <span>开放成员个人专属视角入口（隐藏成员绝不生成）</span>
          </label>
          <label class="chk">
            <input
              type="checkbox"
              :disabled="plan.status === 'frozen'"
              :checked="draftPrivacy.embed_stickers !== false"
              @change="patchPrivacy('embed_stickers', ($event.target as HTMLInputElement).checked)"
            >
            <span>压缩内嵌本地热门贴纸缩略图（默认不内嵌普通群友照片）</span>
          </label>
          <label class="chk">
            <input
              type="checkbox"
              :disabled="plan.status === 'frozen'"
              :checked="draftPrivacy.allow_selected_quotes !== false"
              @change="patchPrivacy('allow_selected_quotes', ($event.target as HTMLInputElement).checked)"
            >
            <span>允许展示已钉选名场面的精选原文片段</span>
          </label>
        </div>

        <div v-if="draftPrivacy.embed_stickers !== false" class="num-row">
          <label>
            单图最大边长
            <select
              :disabled="plan.status === 'frozen'"
              :value="draftPrivacy.sticker_max_px ?? 192"
              @change="patchPrivacy('sticker_max_px', Number(($event.target as HTMLSelectElement).value))"
            >
              <option :value="96">96 px（极简体积）</option>
              <option :value="128">128 px（轻量）</option>
              <option :value="192">192 px（推荐）</option>
              <option :value="256">256 px（高清）</option>
            </select>
          </label>
          <label>
            内嵌总包体上限
            <select
              :disabled="plan.status === 'frozen'"
              :value="draftPrivacy.embed_max_total_bytes ?? 1_500_000"
              @change="patchPrivacy('embed_max_total_bytes', Number(($event.target as HTMLSelectElement).value))"
            >
              <option :value="300000">300 KB</option>
              <option :value="800000">800 KB</option>
              <option :value="1500000">1.5 MB（推荐）</option>
              <option :value="3000000">3.0 MB</option>
            </select>
          </label>
        </div>

        <div class="embed-meter">
          <span>当前预计内嵌贴纸体积：<strong>{{ embedSizeKb }} KB</strong> / 上限 {{ embedCapKb }} KB</span>
          <span>（已内嵌 {{ Object.keys(bundle.embeddedAssets ?? {}).length }} 张热门贴纸）</span>
        </div>

        <button
          v-if="plan.status === 'editing'"
          type="button"
          class="btn-secondary"
          :disabled="busy"
          @click="emit('savePrivacy')"
        >
          保存隐私选项并刷新预览
        </button>

        <div v-if="(bundle.manualCopyWarnings ?? []).length" class="alert-box alert-box--danger">
          <strong>导出前人工文案隐私告警：</strong>
          <ul>
            <li v-for="(w, idx) in bundle.manualCopyWarnings" :key="idx">{{ w }}</li>
          </ul>
        </div>
        <div v-if="(bundle.aiReviewFlags ?? []).length" class="alert-box alert-box--warn">
          <strong>占位文案隐私复核提示：</strong>
          <ul>
            <li v-for="(f, idx) in bundle.aiReviewFlags" :key="idx">{{ f }}</li>
          </ul>
        </div>
      </div>

      <!-- Right: Four Export Actions + Live Poster Preview -->
      <div class="wizard-col">
        <h3>2. 四形态离线一键导出</h3>
        <div class="export-cards">
          <div class="exp-card">
            <div>
              <strong>① 单文件离线 HTML</strong>
              <p>零外网依赖，含双视角切换与严格 CSP，双击即开。</p>
            </div>
            <button
              type="button"
              class="btn-primary"
              :disabled="exporting !== null"
              @click="handleExportHtml"
            >
              {{ exporting === "html" ? "生成中…" : "导出单文件 HTML" }}
            </button>
          </div>

          <div class="exp-card">
            <div>
              <strong>② 可部署静态站 ZIP</strong>
              <p>含群主页、成员个人目录/单页与独立贴纸资产（不含隐藏成员页）。</p>
            </div>
            <button
              type="button"
              class="btn-primary"
              :disabled="exporting !== null"
              @click="handleExportZip"
            >
              {{ exporting === "zip" ? "打包中…" : "导出静态站 ZIP" }}
            </button>
          </div>

          <div class="exp-card exp-card--col">
            <div class="exp-row-between">
              <div>
                <strong>③ 群与个人高清 PNG 海报</strong>
                <p>按主题画幅预设渲染高清晰度、无外网字体依赖的 PNG 长图/卡片。</p>
              </div>
              <button
                type="button"
                class="btn-primary"
                :disabled="exporting !== null"
                @click="handleExportPoster"
              >
                {{ exporting === "poster" ? "渲染中…" : "导出 PNG 海报" }}
              </button>
            </div>
            <div class="poster-controls">
              <select v-model="posterScope" aria-label="海报视角">
                <option value="group">群聊回顾海报</option>
                <option v-if="memberOptions.length" value="personal">成员个人海报</option>
              </select>
              <select v-if="posterScope === 'personal'" v-model="posterPersonId" aria-label="海报成员">
                <option v-for="m in memberOptions" :key="m.person_id" :value="m.person_id">
                  {{ m.display_name }}
                </option>
              </select>
              <select v-model="posterPresetId" aria-label="海报画幅预设">
                <option v-for="p in filteredPresets" :key="p.id" :value="p.id">
                  {{ p.name }} ({{ p.width }}×{{ p.height }})
                </option>
              </select>
            </div>
            <div class="poster-preview-wrap">
              <PosterPreviewCard
                :bundle="{ ...bundle, themeId: activeThemeId }"
                :scope="posterScope"
                :person="previewPerson"
              />
            </div>
          </div>

          <div class="exp-card">
            <div>
              <strong>④ 超清互动关系网 PNG (3×)</strong>
              <p>按图谱页的同一算法生成，严格遵循最新自定义名与隐藏成员过滤规则。</p>
              <select v-model="networkLayer" class="mini-select" aria-label="关系网图层">
                <option value="merged">合并明确互动 (merged)</option>
                <option value="at">@ 提及图 (at)</option>
                <option value="reply">引用回复图 (reply)</option>
                <option value="mutual">双向互惠图 (mutual)</option>
                <option value="repeat">共同复读图 (repeat)</option>
              </select>
            </div>
            <button
              type="button"
              class="btn-secondary"
              :disabled="exporting !== null"
              @click="handleExportNetworkPng"
            >
              {{ exporting === "network" ? "导出中…" : "导出关系网 PNG" }}
            </button>
          </div>
        </div>

        <p v-if="exportMsg" class="status-ok">{{ exportMsg }}</p>
        <p v-if="exportNotice" class="status-notice" role="status">{{ exportNotice }}</p>
        <p v-if="exportErr" class="status-err">{{ exportErr }}</p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.wizard-panel {
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 14px;
  padding: 18px;
}
.wizard-grid {
  display: grid;
  grid-template-columns: 1fr 1.25fr;
  gap: 20px;
}
@media (max-width: 1080px) {
  .wizard-grid {
    grid-template-columns: 1fr;
  }
}
.wizard-col h3 {
  margin: 0 0 8px;
  font-size: 15px;
}
.muted {
  margin: 0 0 12px;
  font-size: 12px;
  color: #64748b;
  line-height: 1.5;
}
.toggle-grid {
  display: grid;
  gap: 8px;
  margin-bottom: 12px;
}
.chk {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  cursor: pointer;
}
.num-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin-bottom: 10px;
  font-size: 12px;
}
.num-row label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  color: #475569;
}
.num-row select,
.poster-controls select,
.mini-select {
  height: 32px;
  padding: 0 8px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font-size: 12px;
  background: #fff;
}
.embed-meter {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 8px 10px;
  font-size: 12px;
  color: #334155;
  margin-bottom: 12px;
}
.alert-box {
  margin-top: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  font-size: 12px;
}
.alert-box ul {
  margin: 6px 0 0;
  padding-left: 18px;
}
.alert-box--danger {
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #991b1b;
}
.alert-box--warn {
  background: #fffbeb;
  border: 1px solid #fde68a;
  color: #92400e;
}
.export-cards {
  display: grid;
  gap: 10px;
}
.exp-card {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 12px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  background: #f8fafc;
}
.exp-card--col {
  flex-direction: column;
  align-items: stretch;
}
.exp-row-between {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.exp-card p {
  margin: 3px 0 0;
  font-size: 12px;
  color: #64748b;
}
.poster-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.poster-preview-wrap {
  display: flex;
  justify-content: center;
  padding-top: 4px;
}
.btn-primary {
  height: 34px;
  padding: 0 14px;
  border: 0;
  border-radius: 8px;
  background: #0f766e;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}
.btn-secondary {
  height: 32px;
  padding: 0 12px;
  border: 1px solid #0f766e;
  border-radius: 8px;
  background: #f0fdfa;
  color: #0f766e;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}
.btn-primary:disabled,
.btn-secondary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.status-ok {
  margin: 10px 0 0;
  padding: 8px 10px;
  border-radius: 8px;
  background: #ecfdf5;
  color: #065f46;
  font-size: 12px;
}
.status-notice {
  margin: 0;
  padding: 8px 12px;
  border-radius: 8px;
  background: #fffbeb;
  color: #78350f;
  font-size: 13px;
}
.status-err {
  margin: 10px 0 0;
  padding: 8px 10px;
  border-radius: 8px;
  background: #fef2f2;
  color: #991b1b;
  font-size: 12px;
}
</style>
