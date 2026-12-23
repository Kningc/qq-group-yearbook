<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef } from "vue";
import { useRouter } from "vue-router";
import {
  api,
  type DatasetDto,
  type ExportTimePatchResponse,
  type GroupDto,
  type ImportProbeResponse,
  type ImportRecordDto,
} from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import ExportTimeBadge from "../../shared/components/ExportTimeBadge.vue";
import PageSection from "../../shared/components/PageSection.vue";
import {
  CONFIDENCE_LABELS,
  errorText,
  EXPORT_SOURCE_LABELS,
  JOB_STATUS_LABELS,
  JOB_TYPE_LABELS,
} from "../../shared/labels";
import { formatMinute, zonedDay } from "../../shared/time";
import { useWorkbenchStore } from "../../stores/workbench";
import ConflictAuditDrawer from "./ConflictAuditDrawer.vue";
import DeleteGroupDialog from "./DeleteGroupDialog.vue";
import DeleteImportDialog from "./DeleteImportDialog.vue";
import ExportTimeDialog from "./ExportTimeDialog.vue";
import MergeDatasetBuilder from "./MergeDatasetBuilder.vue";
import SourcePicker from "./SourcePicker.vue";

const JOB_TONES: Record<string, "success" | "danger" | "primary" | "warning"> = {
  SUCCEEDED: "success",
  FAILED: "danger",
  RUNNING: "primary",
  PAUSED: "warning",
};

const store = useWorkbenchStore();
const router = useRouter();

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
const builder = useTemplateRef("builder");
const editingDataset = ref<DatasetDto | null>(null);
/** The dataset a new one takes a part of. */
const clippedDataset = ref<DatasetDto | null>(null);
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
    message.value = `导入成功：${res.counts.unique_message_count.toLocaleString()} 条消息，其中发言 ${res.counts.valid_message_count.toLocaleString()} 条`;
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

/** The form is further down the page, so bring it into view. */
async function openForm(ds: DatasetDto, how: "edit" | "clip"): Promise<void> {
  editingDataset.value = how === "edit" ? ds : null;
  clippedDataset.value = how === "clip" ? ds : null;
  await nextTick();
  builder.value?.$el.scrollIntoView?.({ behavior: "smooth", block: "start" });
}
function closeForm(): void {
  editingDataset.value = null;
  clippedDataset.value = null;
}
/** Which part of the time a dataset covers. */
function periodOf(ds: DatasetDto): string {
  const zone = activeGroup.value?.timezone ?? store.filters.timezone;
  const day = (ms: number | null | undefined) => (ms == null ? null : zonedDay(ms, zone));
  const [start, end] = [day(ds.start_ts_ms), day(ds.end_ts_ms)];
  if (!start && !end) return "全部时间";
  return start === end ? `只看 ${start}` : `只看 ${start ?? "最早"} 到 ${end ?? "最后"}`;
}
async function analyse(datasetId: string): Promise<void> {
  void router.push({ name: "overview" });
  await store.selectDataset(datasetId);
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
  closeForm();
  await leaveGroup();
}

async function onDeleted(deletedFrozenPlans: boolean): Promise<void> {
  const label = deleteTarget.value?.source_label ?? "";
  deleteTarget.value = null;
  closeForm();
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
      ? `；${res.removed_pin_count.toLocaleString()} 条收藏引用的原文已不是当前版本，已移除`
      : "");
  await reloadGroup();
}

async function onDatasetSaved(ds: DatasetDto, created: boolean): Promise<void> {
  closeForm();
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
    message.value = "已重新开始这个任务";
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
  <div class="page-stack">
    <div v-if="message || errMsg" class="stack">
      <el-alert v-if="message" type="success" show-icon :title="message" @close="message = null" />
      <ErrorNotice :message="errMsg" />
    </div>

    <PageSection
      title="导入聊天记录"
      note="支持 qq-chat-exporter 导出的群聊：选整个导出目录，或单个 .json 文件。原文件不会被改动。"
    >
      <form class="stack form" @submit.prevent="handleImport">
        <div class="path">
          <el-input
            v-model="sourcePath"
            size="large"
            clearable
            aria-label="导出位置"
            placeholder="点“浏览”选择，或粘贴路径"
            @update:model-value="probeResult = null"
          />
          <el-button size="large" :disabled="busy" @click="picking = true">浏览…</el-button>
        </div>
        <dl v-if="probeResult" class="probe" data-testid="probe">
          <div><dt>群名</dt><dd>{{ probeResult.group_name }}</dd></div>
          <div>
            <dt>消息</dt>
            <dd>{{ probeResult.declared_total_messages?.toLocaleString() ?? "数量未知" }}</dd>
          </div>
          <div>
            <dt>导出时间</dt>
            <dd>
              {{ EXPORT_SOURCE_LABELS[probeResult.export_time.source] }}，{{
                CONFIDENCE_LABELS[probeResult.export_time.confidence]
              }}
            </dd>
          </div>
        </dl>
        <el-collapse>
          <el-collapse-item title="更多选项">
            <div class="stack">
              <label class="labelled">
                数据集名称
                <el-input v-model="datasetName" placeholder="留空就用群名和起止日期" />
              </label>
              <el-checkbox v-model="allowDuplicate">这份文件导入过，也再导入一次</el-checkbox>
            </div>
          </el-collapse-item>
        </el-collapse>
        <div class="cluster">
          <el-button native-type="submit" type="primary" size="large" :disabled="!sourcePath.trim()" :loading="busy">
            开始导入
          </el-button>
          <el-button size="large" :disabled="busy || !sourcePath.trim()" @click="handleProbe">先检查一下</el-button>
        </div>
      </form>
    </PageSection>

    <PageSection v-if="store.groups.length" title="数据集" note="数据集是分析的范围：哪几份导入，哪一段时间。左上角可以切换。">
      <template v-if="activeGroup" #actions>
        <el-button type="danger" plain @click="groupTarget = activeGroup">删除整个群</el-button>
      </template>
      <el-segmented
        v-if="store.groups.length > 1"
        :model-value="store.activeGroupId ?? undefined"
        :options="store.groups.map((g) => ({ value: g.group_id, label: g.group_name }))"
        aria-label="群"
        @update:model-value="store.selectGroup(String($event))"
      />
      <ul class="plain-list plain-list--ruled" data-testid="datasets">
        <li v-for="ds in store.datasets" :key="ds.dataset_id" class="entry">
          <span class="breakable">
            <strong>{{ ds.name }}</strong>
            <el-tag v-if="ds.dataset_id === store.activeDatasetId" size="small" disable-transitions class="current">正在使用</el-tag>
            <br><span class="note">{{ ds.import_ids.length }} 份导入，{{ periodOf(ds) }}</span>
          </span>
          <span class="cluster">
            <el-button v-if="ds.import_ids.length > 1" @click="auditTarget = ds">查看差异</el-button>
            <el-button @click="openForm(ds, 'clip')">截取一段时间</el-button>
            <el-button @click="openForm(ds, 'edit')">编辑</el-button>
            <el-button type="primary" plain @click="analyse(ds.dataset_id)">开始分析</el-button>
          </span>
        </li>
      </ul>
    </PageSection>

    <PageSection
      v-if="store.imports.length"
      title="导入过的文件"
      note="导出时间用来判断哪份更新。来源不可靠的，确认一下会更准。"
    >
      <ul class="plain-list plain-list--ruled" data-testid="imports">
        <li v-for="imp in store.imports" :key="imp.import_id" class="entry">
          <span class="breakable">
            <strong>{{ imp.source_label }}</strong><br>
            <span class="note">
              {{ imp.parsed_record_count.toLocaleString() }} 条记录，导入于
              {{ formatMinute(imp.imported_at_ms, store.filters.timezone) }}
            </span><br>
            <span class="note">导出时间 </span><ExportTimeBadge :record="imp" :timezone="store.filters.timezone" />
          </span>
          <span class="cluster">
            <el-button @click="timeTarget = imp">
              {{ imp.export_time_confidence === "high" ? "修正时间" : "确认时间" }}
            </el-button>
            <el-button type="danger" plain @click="deleteTarget = imp">删除</el-button>
          </span>
        </li>
      </ul>
    </PageSection>

    <MergeDatasetBuilder
      v-if="store.imports.length"
      ref="builder"
      :editing="editingDataset"
      :source="clippedDataset"
      @saved="onDatasetSaved"
      @cancel-edit="closeForm"
    />

    <PageSection v-if="store.jobs.length" title="任务记录">
      <template #actions><el-button @click="store.refreshJobs()">刷新</el-button></template>
      <el-table :data="store.jobs" row-key="job_id" max-height="420">
        <el-table-column label="任务" min-width="90">
          <template #default="{ row }">{{ JOB_TYPE_LABELS[row.job_type] ?? row.job_type }}</template>
        </el-table-column>
        <el-table-column label="状态" min-width="100">
          <template #default="{ row }">
            <el-tag :type="JOB_TONES[row.status] ?? 'info'" disable-transitions>{{ JOB_STATUS_LABELS[row.status] ?? row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="进度" min-width="80" align="right">
          <template #default="{ row }">{{ Math.round(row.progress * 100) }}%</template>
        </el-table-column>
        <el-table-column label="说明" min-width="240">
          <template #default="{ row }">{{ row.error_detail ?? "" }}</template>
        </el-table-column>
        <el-table-column width="90" align="right">
          <template #default="{ row }">
            <el-button
              v-if="row.status === 'FAILED' || row.status === 'CANCELLED'"
              link
              type="primary"
              :disabled="busy"
              @click="handleRetryJob(row.job_id)"
            >
              重试
            </el-button>
            <el-button
              v-if="row.status === 'PENDING' || row.status === 'RUNNING'"
              link
              :disabled="busy"
              @click="handleCancelJob(row.job_id)"
            >
              取消
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </PageSection>

    <SourcePicker v-if="picking" :initial-path="sourcePath.trim()" @close="picking = false" @pick="onPicked" />
    <ExportTimeDialog
      v-if="timeTarget"
      :key="timeTarget.import_id"
      :record="timeTarget"
      :timezone="store.filters.timezone"
      @close="timeTarget = null"
      @saved="onTimeSaved"
    />
    <DeleteImportDialog v-if="deleteTarget" :record="deleteTarget" @close="deleteTarget = null" @deleted="onDeleted" />
    <DeleteGroupDialog v-if="groupTarget" :group="groupTarget" @close="groupTarget = null" @deleted="onGroupDeleted" />
    <ConflictAuditDrawer v-if="auditTarget" :dataset="auditTarget" @close="auditTarget = null" />
  </div>
</template>

<style scoped>
.form {
  max-width: 760px;
}
.path {
  display: flex;
  gap: 8px;
}
.probe {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 32px;
  margin: 0;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--fill);
}
.probe dt {
  color: var(--ink-3);
  font-size: 13px;
}
.probe dd {
  margin: 0;
  font-weight: 600;
}
.entry {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 24px;
}
.entry > :first-child {
  flex: 1 1 320px;
}
.current {
  margin-left: 8px;
}
</style>
