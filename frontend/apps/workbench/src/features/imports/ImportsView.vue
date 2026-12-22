<script setup lang="ts">
import { computed, ref } from "vue";
import {
  api,
  type DatasetDto,
  type ExportTimePatchResponse,
  type GroupDto,
  type ImportProbeResponse,
  type ImportRecordDto,
} from "../../shared/api/client";
import ExportTimeBadge from "../../shared/components/ExportTimeBadge.vue";
import {
  CONFIDENCE_LABELS,
  errorText,
  EXPORT_SOURCE_LABELS,
  JOB_STATUS_LABELS,
  JOB_TYPE_LABELS,
} from "../../shared/labels";
import { formatTs } from "../../shared/time";
import { useWorkbenchStore } from "../../stores/workbench";
import ConflictAuditDrawer from "./ConflictAuditDrawer.vue";
import DeleteGroupDialog from "./DeleteGroupDialog.vue";
import DeleteImportDialog from "./DeleteImportDialog.vue";
import ExportTimeDialog from "./ExportTimeDialog.vue";
import MergeDatasetBuilder from "./MergeDatasetBuilder.vue";
import SourcePicker from "./SourcePicker.vue";

const store = useWorkbenchStore();

const sourcePath = ref("");
const picking = ref(false);
const datasetName = ref("");
const allowDuplicate = ref(false);
const probeResult = ref<ImportProbeResponse | null>(null);
const busy = ref(false);
const message = ref<string | null>(null);
const errMsg = ref<string | null>(null);

const timeTarget = ref<ImportRecordDto | null>(null);
const deleteTarget = ref<ImportRecordDto | null>(null);
const auditTarget = ref<DatasetDto | null>(null);
const editingDataset = ref<DatasetDto | null>(null);
const groupTarget = ref<GroupDto | null>(null);
const activeGroup = computed(() =>
  store.groups.find((g) => g.group_id === store.activeGroupId),
);

async function onPicked(path: string): Promise<void> {
  picking.value = false;
  sourcePath.value = path;
  await handleProbe();
}

async function handleProbe(): Promise<void> {
  if (!sourcePath.value.trim()) return;
  busy.value = true;
  errMsg.value = null;
  message.value = null;
  try {
    probeResult.value = await api.probeImport(sourcePath.value.trim());
  } catch (err) {
    probeResult.value = null;
    errMsg.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

async function handleImport(): Promise<void> {
  if (!sourcePath.value.trim()) return;
  busy.value = true;
  errMsg.value = null;
  message.value = null;
  try {
    const res = await api.createImport({
      source_path: sourcePath.value.trim(),
      dataset_name: datasetName.value.trim() || null,
      allow_duplicate: allowDuplicate.value,
    });
    message.value = `导入成功：${res.counts.unique_message_count.toLocaleString()} 条规范消息（有效 ${res.counts.valid_message_count.toLocaleString()} 条）`;
    probeResult.value = null;
    await store.bootstrap();
    await store.selectGroup(res.group.group_id);
    await store.selectDataset(res.dataset.dataset_id);
  } catch (err) {
    errMsg.value = errorText(err);
    await store.refreshJobs();
  } finally {
    busy.value = false;
  }
}

async function reloadGroup(): Promise<void> {
  if (!store.activeGroupId) return;
  try {
    await store.selectGroup(store.activeGroupId);
  } catch (err) {
    errMsg.value = errorText(err);
  }
}

async function leaveGroup(): Promise<void> {
  store.activeGroupId = null;
  store.imports = [];
  store.datasets = [];
  store.activeDatasetId = null;
  await store.bootstrap();
}

async function onGroupDeleted(): Promise<void> {
  message.value = `已删除“${groupTarget.value?.group_name ?? ""}”的全部数据`;
  groupTarget.value = null;
  editingDataset.value = null;
  await leaveGroup();
}

async function onDeleted(deletedFrozenPlans: boolean): Promise<void> {
  const label = deleteTarget.value?.source_label ?? "";
  deleteTarget.value = null;
  editingDataset.value = null;
  message.value = deletedFrozenPlans
    ? `已删除导入“${label}”和引用它的冻结报告`
    : `已删除导入“${label}”`;
  // The group itself disappears with its last import, so reload the whole group list.
  const wasLast = store.imports.length <= 1;
  if (wasLast) {
    await leaveGroup();
  } else {
    await reloadGroup();
  }
}

async function onTimeSaved(res: ExportTimePatchResponse): Promise<void> {
  timeTarget.value = null;
  message.value =
    `导出时间已更新，${res.changed_active_variant_count.toLocaleString()} 条消息改用了另一份导入的版本` +
    (res.removed_pin_count
      ? `；${res.removed_pin_count.toLocaleString()} 条钉选引用的原文已不是当前版本，已移除`
      : "");
  await reloadGroup();
}

async function onDatasetSaved(ds: DatasetDto, created: boolean): Promise<void> {
  editingDataset.value = null;
  message.value = `${created ? "已创建" : "已更新"}数据集“${ds.name}”`;
  await reloadGroup();
  await store.selectDataset(ds.dataset_id);
}

async function handleRetryJob(jobId: string): Promise<void> {
  busy.value = true;
  errMsg.value = null;
  try {
    await api.retryJob(jobId);
    await store.bootstrap();
    message.value = `已触发任务 ${jobId} 重新调度`;
  } catch (err) {
    errMsg.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

async function handleCancelJob(jobId: string): Promise<void> {
  busy.value = true;
  try {
    await api.cancelJob(jobId);
    await store.refreshJobs();
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="view-stack">
    <section class="panel">
      <h2>导入 QCE 群聊记录（分片目录 / 单文件 JSON）</h2>
      <p class="hint">
        仅接受 qq-chat-exporter 导出的群聊 JSON；自动校验群类型门禁、路径安全并剥离
        <code>sender.remark</code>。
      </p>

      <div class="import-form">
        <div class="path-row">
          <input
            v-model="sourcePath"
            type="text"
            class="input-wide"
            aria-label="导出位置"
            placeholder="点“浏览”选择，或粘贴导出目录（含 manifest.json）或 .json 文件的路径"
          >
          <button type="button" :disabled="busy" @click="picking = true">浏览…</button>
        </div>
        <input
          v-model="datasetName"
          type="text"
          placeholder="数据集名称（可留空，默认用群名和起止日期）"
        >
        <label class="chk">
          <input v-model="allowDuplicate" type="checkbox"> 允许重复清单导入
        </label>
        <div class="btn-row">
          <button type="button" :disabled="busy" @click="handleProbe">探测源信息</button>
          <button type="button" class="btn-primary" :disabled="busy" @click="handleImport">
            开始导入
          </button>
        </div>
      </div>

      <p v-if="message" class="banner-ok">{{ message }}</p>
      <p v-if="errMsg" class="banner-err">{{ errMsg }}</p>

      <div v-if="probeResult" class="probe-box">
        <strong>探测通过：</strong>
        <span>群名：{{ probeResult.group_name }}</span> ·
        <span>容器：{{ probeResult.source_type }}（{{ probeResult.chunk_count }} 分片）</span> ·
        <span>声明消息数：{{ probeResult.declared_total_messages ?? "未知" }}</span> ·
        <span>
          导出时间：{{ EXPORT_SOURCE_LABELS[probeResult.export_time.source] }}（{{
            CONFIDENCE_LABELS[probeResult.export_time.confidence]
          }}）
        </span>
      </div>
    </section>

    <section class="panel-grid">
      <div class="panel">
        <h3>群与数据集切换</h3>
        <div v-if="store.groups.length === 0" class="empty">尚未导入任何群聊记录。</div>
        <template v-else>
          <div class="chip-row">
            <button
              v-for="g in store.groups"
              :key="g.group_id"
              type="button"
              class="chip"
              :class="{ 'chip--active': g.group_id === store.activeGroupId }"
              @click="store.selectGroup(g.group_id)"
            >
              {{ g.group_name }}
            </button>
          </div>
          <div v-if="activeGroup" class="btn-row">
            <button type="button" class="btn-danger" @click="groupTarget = activeGroup">
              删除整个群
            </button>
          </div>
          <h4>已创建数据集</h4>
          <ul class="simple-list">
            <li
              v-for="ds in store.datasets"
              :key="ds.dataset_id"
              :class="{ active: ds.dataset_id === store.activeDatasetId }"
            >
              <span>{{ ds.name }}（{{ ds.import_ids.length }} 份导入）</span>
              <span class="btn-row">
                <button
                  type="button"
                  @click="
                    store.selectDataset(ds.dataset_id);
                    store.activeTab = 'overview';
                  "
                >
                  进入分析
                </button>
                <button type="button" @click="editingDataset = ds">编辑</button>
                <button
                  v-if="ds.import_ids.length > 1"
                  type="button"
                  @click="auditTarget = ds"
                >
                  差异审计
                </button>
              </span>
            </li>
          </ul>
        </template>
      </div>

      <div class="panel">
        <h3>历史导入</h3>
        <div v-if="store.imports.length === 0" class="empty">当前群还没有导入记录。</div>
        <ul v-else class="simple-list">
          <li v-for="imp in store.imports" :key="imp.import_id">
            <div>
              <strong>{{ imp.source_label }}</strong>
              <p class="hint row-hint">
                {{ imp.parsed_record_count.toLocaleString() }} 条记录 · 导入于
                {{ formatTs(imp.imported_at_ms, store.filters.timezone) }}
              </p>
              <span class="hint">导出时间 </span>
              <ExportTimeBadge :record="imp" :timezone="store.filters.timezone" />
            </div>
            <span class="btn-row">
              <button type="button" @click="timeTarget = imp">
                {{ imp.export_time_confidence === "high" ? "修正时间" : "确认时间" }}
              </button>
              <button type="button" class="btn-danger" @click="deleteTarget = imp">删除</button>
            </span>
          </li>
        </ul>
      </div>
    </section>

    <MergeDatasetBuilder
      v-if="store.imports.length > 0"
      :editing="editingDataset"
      @saved="onDatasetSaved"
      @cancel-edit="editingDataset = null"
    />

    <section class="panel">
      <div class="head-row">
        <h3>长任务队列（Jobs）</h3>
        <button type="button" @click="store.refreshJobs()">刷新任务</button>
      </div>
      <table v-if="store.jobs.length > 0" class="data-table">
        <thead>
          <tr>
            <th>任务 ID</th>
            <th>类型</th>
            <th>状态</th>
            <th>进度</th>
            <th>错误详情</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="job in store.jobs" :key="job.job_id">
            <td><code>{{ job.job_id }}</code></td>
            <td>{{ JOB_TYPE_LABELS[job.job_type] ?? job.job_type }}</td>
            <td><span class="status-tag" :data-status="job.status">{{ JOB_STATUS_LABELS[job.status] ?? job.status }}</span></td>
            <td>{{ Math.round(job.progress * 100) }}%</td>
            <td>{{ job.error_detail ?? "-" }}</td>
            <td>
              <button
                v-if="job.status === 'FAILED' || job.status === 'CANCELLED'"
                type="button"
                @click="handleRetryJob(job.job_id)"
              >
                重试
              </button>
              <button
                v-if="job.status === 'PENDING' || job.status === 'RUNNING'"
                type="button"
                @click="handleCancelJob(job.job_id)"
              >
                取消
              </button>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="empty">暂无任务记录。</p>
    </section>

    <SourcePicker
      v-if="picking"
      :initial-path="sourcePath.trim()"
      @close="picking = false"
      @pick="onPicked"
    />
    <ExportTimeDialog
      v-if="timeTarget"
      :key="timeTarget.import_id"
      :record="timeTarget"
      :timezone="store.filters.timezone"
      @close="timeTarget = null"
      @saved="onTimeSaved"
    />
    <DeleteImportDialog
      v-if="deleteTarget"
      :record="deleteTarget"
      @close="deleteTarget = null"
      @deleted="onDeleted"
    />
    <DeleteGroupDialog
      v-if="groupTarget"
      :group="groupTarget"
      @close="groupTarget = null"
      @deleted="onGroupDeleted"
    />
    <ConflictAuditDrawer
      v-if="auditTarget"
      :dataset="auditTarget"
      @close="auditTarget = null"
    />
  </div>
</template>

<style scoped src="./imports.css"></style>
<style scoped>
.path-row {
  display: flex;
  gap: 8px;
}
.path-row .input-wide {
  flex: 1;
  min-width: 0;
}
.path-row button {
  height: 36px;
  white-space: nowrap;
}
.view-stack {
  display: grid;
  gap: 18px;
}
.panel-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(420px, 100%), 1fr));
  gap: 16px;
}
.import-form {
  display: grid;
  gap: 10px;
}
.btn-row,
.chip-row,
.head-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.head-row {
  justify-content: space-between;
  margin-bottom: 10px;
}
.chip-row {
  margin-bottom: 12px;
}
.chip--active {
  background: #0f766e;
  border-color: #0f766e;
  color: #fff;
}
.chk {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}
.probe-box {
  margin-top: 12px;
  padding: 10px 12px;
  background: #f0fdfa;
  border: 1px solid #99f6e4;
  border-radius: 8px;
  font-size: 13px;
}
.simple-list {
  list-style: none;
  padding: 0;
  margin: 8px 0 0;
  display: grid;
  gap: 8px;
}
.simple-list li {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  background: #f8fafc;
  border-radius: 8px;
  font-size: 13px;
}
.simple-list li.active {
  box-shadow: inset 0 0 0 1px #0f766e;
  background: #f0fdfa;
}
.row-hint {
  margin: 2px 0;
}
.status-tag {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  background: #e2e8f0;
}
.status-tag[data-status="SUCCEEDED"] {
  background: #dcfce7;
  color: #166534;
}
.status-tag[data-status="FAILED"] {
  background: #fee2e2;
  color: #991b1b;
}
.empty {
  color: #64748b;
  font-size: 13px;
}
</style>
