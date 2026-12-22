<script setup lang="ts">
import { computed, ref } from "vue";
import {
  api,
  type ExportTimePatchRequest,
  type ExportTimePatchResponse,
  type ImportRecordDto,
} from "../../shared/api/client";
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
    <div>
      <strong>{{ record.source_label }}</strong><br>
      <ExportTimeBadge :record="record" :timezone="timezone" />
    </div>
    <label class="field">
      实际导出时间（{{ timezone }}）
      <input v-model="value" type="datetime-local" step="1">
    </label>
    <p class="note">
      确认后，这个时间会用来裁决同一条消息在多份导入中的不同版本，并给名片和头衔的观测排先后。已冻结的报告不受影响。
    </p>
    <label v-if="isDeclared" class="check">
      <input v-model="overrideDeclared" type="checkbox">
      <span>这个时间由导出文件声明，我确定要用上面的时间覆盖它</span>
    </label>
    <p v-if="error" class="banner-err" role="alert">{{ error }}</p>
    <template #actions>
      <button v-if="canRevert" type="button" :disabled="busy" @click="submit({ revert: true })">
        恢复原始时间
      </button>
      <button type="button" class="btn-primary" :disabled="!canSave" @click="save">
        确认导出时间
      </button>
    </template>
  </ModalDialog>
</template>

<style scoped>
.field {
  display: grid;
  gap: 4px;
  font-weight: 600;
}
.field input {
  height: 36px;
  padding: 0 10px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font: inherit;
  font-weight: 400;
}
.note {
  margin: 0;
  color: #64748b;
}
.check {
  display: flex;
  gap: 8px;
  align-items: flex-start;
}
</style>
