<script setup lang="ts">
import { SceneRenderer, type SceneBundle } from "@qq-group-yearbook/recap-renderer";
import { computed, ref, watch } from "vue";
import { api } from "../../shared/api/client";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import { useWorkbenchStore } from "../../stores/workbench";

const store = useWorkbenchStore();

const themeId = ref<"yearbook" | "editorial">("yearbook");
const previewBundle = ref<SceneBundle | null>(null);
const previewLoading = ref(false);
const previewError = ref<string | null>(null);

const qaDiag = computed(
  () => (store.metrics["qa.diagnostics"]?.data ?? null) as Record<string, unknown> | null,
);
const qaLocal = computed(
  () => (store.metrics["qa.local_assets"]?.data ?? null) as Record<string, unknown> | null,
);
const overview = computed(
  () => (store.metrics["group.overview"]?.data ?? null) as Record<string, unknown> | null,
);
const funnel = computed(() => (overview.value?.funnel ?? {}) as Record<string, number>);

const downloadUrl = computed(() => {
  if (!store.activeDatasetId) return "#";
  return api.previewHtmlUrl(
    store.activeDatasetId,
    store.filters.interactionScope,
    store.filters.timezone,
    themeId.value,
  );
});

let previewSeq = 0;

async function loadPreview(): Promise<void> {
  if (!store.activeDatasetId) {
    previewSeq += 1;
    previewBundle.value = null;
    previewLoading.value = false;
    return;
  }
  const seq = ++previewSeq;
  const targetDs = store.activeDatasetId;
  previewLoading.value = true;
  previewError.value = null;
  try {
    const raw = await api.getPreviewBundle(
      targetDs,
      store.filters.interactionScope,
      store.filters.timezone,
      themeId.value,
    );
    if (seq !== previewSeq || store.activeDatasetId !== targetDs) return;
    previewBundle.value = raw as unknown as SceneBundle;
  } catch (err) {
    if (seq !== previewSeq || store.activeDatasetId !== targetDs) return;
    previewError.value = err instanceof Error ? err.message : String(err);
  } finally {
    if (seq === previewSeq) {
      previewLoading.value = false;
    }
  }
}

watch(
  () => store.activeDatasetId,
  () => {
    previewBundle.value = null;
  },
);

watch(
  [() => store.activeDatasetId, () => store.filters.interactionScope, () => store.filters.timezone, themeId],
  () => {
    void loadPreview();
  },
  { immediate: true },
);
</script>

<template>
  <div v-if="!store.activeDatasetId" class="empty">请先选择数据集。</div>
  <div v-else class="view-stack">
    <section class="panel-grid">
      <div class="panel">
        <h3>六层消息计数漏斗（A 类纯 JSON）</h3>
        <ul class="kv-list">
          <li><span>物理输入 (input)</span><strong>{{ funnel.input_record_count ?? 0 }}</strong></li>
          <li><span>成功解析 (parsed)</span><strong>{{ funnel.parsed_record_count ?? 0 }}</strong></li>
          <li><span>坏行跳过 (malformed)</span><strong>{{ funnel.malformed_record_count ?? 0 }}</strong></li>
          <li><span>去重合并 (duplicate)</span><strong>{{ funnel.duplicate_record_count ?? 0 }}</strong></li>
          <li><span>规范去重 (unique)</span><strong>{{ funnel.unique_message_count ?? 0 }}</strong></li>
          <li><span>有效发言 (valid)</span><strong>{{ funnel.valid_message_count ?? 0 }}</strong></li>
          <li><span>可分析文本 (analyzable_text)</span><strong>{{ funnel.analyzable_text_message_count ?? 0 }}</strong></li>
        </ul>
      </div>

      <div v-if="qaDiag" class="panel">
        <h3>字段完整性与引用诊断</h3>
        <ul class="kv-list">
          <li><span>序号缺口数</span><strong>{{ qaDiag.seq_gap_count }}</strong></li>
          <li><span>同秒序号倒序</span><strong>{{ qaDiag.out_of_order_same_second_count }}</strong></li>
          <li>
            <span>引用命中率</span>
            <strong>
              {{ qaDiag.resolved_reply_msgs }} / {{ qaDiag.total_reply_msgs }}
              (跨窗 {{ qaDiag.cross_window_reply_count }})
            </strong>
          </li>
          <li><span>未解析引用 / 自引</span><strong>{{ qaDiag.unresolved_reply_count }} / {{ qaDiag.self_reply_count }}</strong></li>
          <li>
            <span>视频时长字段</span>
            <AvailabilityState :status="String(qaDiag.video_duration_availability)" />
          </li>
          <li>
            <span>语音样本状态</span>
            <AvailabilityState :status="String(qaDiag.audio_availability)" />
          </li>
          <li><span>系统 / 撤回记录</span><strong>{{ qaDiag.system_count }} / {{ qaDiag.recalled_count }}</strong></li>
        </ul>
      </div>

      <div v-if="qaLocal" class="panel">
        <h3>B 类本地资源可用性（实时重算）</h3>
        <p class="hint">{{ qaLocal.note }}</p>
        <ul class="kv-list">
          <li>
            <span>贴纸发送覆盖</span>
            <strong>
              {{ (qaLocal.sticker as Record<string, number>).send_hit }} /
              {{ (qaLocal.sticker as Record<string, number>).send_total }}
            </strong>
          </li>
          <li>
            <span>贴纸唯一 MD5 / Top-10</span>
            <strong>
              {{ (qaLocal.sticker as Record<string, number>).unique_md5_hit }} /
              {{ (qaLocal.sticker as Record<string, number>).unique_md5_total }} · Top-10:
              {{ (qaLocal.sticker as Record<string, number>).top_n_hit }}/{{
                (qaLocal.sticker as Record<string, number>).top_n_total
              }}
            </strong>
          </li>
          <li>
            <span>普通图片发送覆盖</span>
            <strong>
              {{ (qaLocal.photo as Record<string, number>).send_hit }} /
              {{ (qaLocal.photo as Record<string, number>).send_total }}
            </strong>
          </li>
          <li>
            <span>普通图片唯一 MD5 / Top-10</span>
            <strong>
              {{ (qaLocal.photo as Record<string, number>).unique_md5_hit }} /
              {{ (qaLocal.photo as Record<string, number>).unique_md5_total }} · Top-10:
              {{ (qaLocal.photo as Record<string, number>).top_n_hit }}/{{
                (qaLocal.photo as Record<string, number>).top_n_total
              }}
            </strong>
          </li>
        </ul>
      </div>
    </section>

    <section class="panel">
      <div class="preview-head">
        <div>
          <h3>离线 HTML 报告预览（同源 recap-renderer + ShareRedactor 隐私脱敏）</h3>
          <p class="hint">
            自动屏蔽隐藏成员、零 remark、零账号、零未选原文，导出的单文件 HTML 断网双击即可打开。
          </p>
        </div>
        <div class="preview-actions">
          <select v-model="themeId">
            <option value="yearbook">纸质年鉴主题 (yearbook)</option>
            <option value="editorial">现代纪实主题 (editorial)</option>
          </select>
          <button type="button" @click="loadPreview">刷新预览</button>
          <a :href="downloadUrl" download="qq-group-yearbook-preview.html" class="btn-download">
            下载离线 HTML
          </a>
        </div>
      </div>

      <p v-if="previewLoading" class="hint">正在生成脱敏预览…</p>
      <p v-if="previewError" class="err">{{ previewError }}</p>
      <SceneRenderer v-if="previewBundle" :bundle="previewBundle" />
    </section>
  </div>
</template>

<style scoped>
.view-stack {
  display: grid;
  gap: 16px;
}
.panel-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 16px;
}
.panel {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 16px;
}
h3 {
  margin: 0 0 10px;
  font-size: 15px;
}
.hint {
  margin: 0 0 10px;
  font-size: 12px;
  color: #64748b;
}
.kv-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 8px;
  font-size: 13px;
}
.kv-list li {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding-bottom: 6px;
  border-bottom: 1px dashed #e2e8f0;
}
.preview-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 14px;
}
.preview-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.preview-actions select,
.preview-actions button {
  height: 32px;
  padding: 0 10px;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  background: #fff;
  font-size: 13px;
  cursor: pointer;
}
.btn-download {
  display: inline-flex;
  align-items: center;
  height: 32px;
  padding: 0 14px;
  background: #0f766e;
  color: #fff;
  border-radius: 7px;
  text-decoration: none;
  font-size: 13px;
}
.err {
  color: #b91c1c;
  font-size: 13px;
}
.empty {
  padding: 36px;
  text-align: center;
  color: #64748b;
}
</style>
