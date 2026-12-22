<script setup lang="ts">
import { computed, ref } from "vue";
import {
  api,
  type ExportTimePatchRequest,
  type ExportTimePatchResponse,
  type ImportRecordDto,
} from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import ExportTimeBadge from "../../shared/components/ExportTimeBadge.vue";
import ModalDialog from "../../shared/components/ModalDialog.vue";
import { errorText } from "../../shared/labels";
import { msToZonedInput, zonedDateTimeToMs } from "../../shared/time";

const props = defineProps<{ record: ImportRecordDto; timezone: string }>();
const emit = defineEmits<{
  (e: "close"): void;
  (e: "saved", result: ExportTimePatchResponse): void;
}>();

const initialMs = props.record.export_time_ms ?? null;
const initialText = initialMs === null ? "" : msToZonedInput(initialMs, props.timezone);
const value = ref(initialText);
const overrideDeclared = ref(false);
const busy = ref(false);
const error = ref<string | null>(null);

const isDeclared = computed(() => props.record.export_time_source === "declared_in_file");
const canRevert = computed(() => Boolean(props.record.export_time_confirmed_at_ms));
const canSave = computed(
  () => Boolean(value.value) && !busy.value && (!isDeclared.value || overrideDeclared.value),
);

async function submit(payload: Partial<ExportTimePatchRequest>): Promise<void> {
  busy.value = true;
  error.value = null;
  try {
    emit("saved", await api.patchExportTime(props.record.import_id, payload));
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

function save(): void {
  // Keep the original sub-second precision when the user only confirms the shown time.
  const ms =
    value.value === initialText ? initialMs : zonedDateTimeToMs(value.value, props.timezone);
  if (ms === null) {
    error.value = "请填写完整的日期和时间";
    return;
  }
  void submit({ export_time_ms: ms, override_declared: overrideDeclared.value });
}
</script>

<template>
  <ModalDialog title="确认导出时间" @close="emit('close')">
    <div class="breakable">
      <strong>{{ record.source_label }}</strong><br>
      <ExportTimeBadge :record="record" :timezone="timezone" />
    </div>
    <label class="labelled">
      实际导出时间（{{ timezone }}）
      <el-date-picker v-model="value" type="datetime" value-format="YYYY-MM-DDTHH:mm:ss" aria-label="实际导出时间" />
    </label>
    <p class="note">
      同一条消息在几份导入里不一样时，会按这个时间选较新的版本，名片和头衔的变化也按它排先后。已冻结的报告不受影响。
    </p>
    <el-checkbox v-if="isDeclared" v-model="overrideDeclared" class="override">
      这个时间写在导出文件里，我确定要改成上面的时间
    </el-checkbox>
    <ErrorNotice :message="error" />
    <template #actions>
      <el-button v-if="canRevert" :disabled="busy" @click="submit({ revert: true })">恢复原始时间</el-button>
      <el-button @click="emit('close')">取消</el-button>
      <el-button type="primary" :disabled="!canSave" @click="save">确认导出时间</el-button>
    </template>
  </ModalDialog>
</template>

<style scoped>
.override {
  height: auto;
  white-space: normal;
}
</style>
