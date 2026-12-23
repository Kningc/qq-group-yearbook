<script setup lang="ts">
import { useQueryClient } from "@tanstack/vue-query";
import { ElMessage, ElMessageBox } from "element-plus";
import { computed, ref, watch } from "vue";
import AiNoteCard from "../../shared/ai/AiNoteCard.vue";
import { api, type EventReplayResponse } from "../../shared/api/client";
import AvailabilityState from "../../shared/components/AvailabilityState.vue";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import MemberName from "../../shared/components/MemberName.vue";
import ModalDialog from "../../shared/components/ModalDialog.vue";
import PageSection from "../../shared/components/PageSection.vue";
import PickList from "../../shared/components/PickList.vue";
import StatRow from "../../shared/components/StatRow.vue";
import StatTile from "../../shared/components/StatTile.vue";
import { useDatasetQuery } from "../../shared/composables/useDatasetQuery";
import { useGroupFilters } from "../../shared/composables/useGroupFilters";
import { useMembers } from "../../shared/composables/useMembers";
import { usePins } from "../../shared/composables/usePins";
import { errorText, formatNumber } from "../../shared/labels";
import { formatHours, formatMinute } from "../../shared/time";
import { useWorkbenchStore } from "../../stores/workbench";

import { momentTarget, useMoments } from "./useMoments";

type EventItem = NonNullable<EventReplayResponse["events"]>[number];
type Override = Parameters<typeof api.applyEventOverride>[1];
interface Thread {
  thread_id: string;
  root_msg_id: string;
  msg_count: number;
  participants: string[];
  top_terms: string[] | null;
}
interface Relay {
  edge_id: string;
  edge_kind: string;
  matched_terms: string[] | null;
}

const store = useWorkbenchStore();
const cache = useQueryClient();
const filters = useGroupFilters();
const { data, busy, error, reload, queryKey } = useDatasetQuery("events", filters, api.getEvents);
const member = useMembers(() => data.value?.members);
const { add } = usePins();

const chosen = ref<string | null>(null);
const saving = ref(false);
const merging = ref(false);
const mergeWith = ref("");

const moments = useMoments(
  computed(() =>
    (data.value?.events ?? []).map((e) => ({ id: e.event_id, title: e.title, messages: e.message_count, raw: e })),
  ),
);
const events = computed(() => moments.sorted.value.map((m) => m.raw));
/** A name typed by the user always wins over the AI's. */
const isNamed = (e: EventItem) => e.is_user_edited && !/^(热议事件|高峰讨论)/.test(e.title);
const titleOf = (e: EventItem) => (isNamed(e) ? e.title : moments.titleOf(e.event_id, e.title));
const event = computed(() => events.value.find((e) => e.event_id === chosen.value) ?? events.value[0] ?? null);
// A new order of the list must not swap what the user is looking at.
watch(event, (e) => (chosen.value ??= e?.event_id ?? null));
const chosenId = computed({
  get: () => event.value?.event_id ?? null,
  set: (id) => (chosen.value = id),
});
const threads = computed(() =>
  [...((event.value?.threads ?? []) as unknown as Thread[])].sort((a, b) => b.msg_count - a.msg_count),
);
/** Links the program guessed from shared words; people can reject the wrong ones. */
const guesses = computed(() =>
  ((event.value?.relay_edges ?? []) as unknown as Relay[]).filter((r) => r.edge_kind === "soft_relay"),
);
const when = (ms: number) => formatMinute(ms, store.filters.timezone);
const length = (e: EventItem) => formatHours((e.end_ts_ms - e.start_ts_ms) / 3_600_000);

/** The server answers an edit with the full new list, which replaces the cached one. */
async function change(override: Override, done: string): Promise<void> {
  const key = queryKey.value;
  const datasetId = store.activeDatasetId;
  if (!datasetId) return;
  saving.value = true;
  try {
    cache.setQueryData([...key], await api.applyEventOverride(datasetId, override, filters()));
    void cache.invalidateQueries({ queryKey: ["highlights", datasetId] });
    ElMessage.success(done);
  } catch (err) {
    ElMessage.error(errorText(err));
  } finally {
    saving.value = false;
  }
}

async function rename(e: EventItem): Promise<void> {
  const answer = await ElMessageBox.prompt("给这个时刻起个名字", "重命名", {
    inputValue: titleOf(e),
    inputValidator: (v) => Boolean(v?.trim()) || "名字不能为空",
    confirmButtonText: "保存",
    cancelButtonText: "取消",
  }).catch(() => null);
  const title = answer?.value.trim();
  if (title) await change({ action: "rename", target_key: e.event_id, payload: { title } }, `已改名为“${title}”`);
}
function split(e: EventItem): void {
  const middle = Math.floor((e.start_ts_ms + e.end_ts_ms) / 2);
  void change({ action: "split", target_key: e.event_id, payload: { split_ts_ms: middle } }, "已从中间拆成两段");
}
async function merge(e: EventItem): Promise<void> {
  merging.value = false;
  await change(
    { action: "merge", target_key: e.event_id, payload: { other_event_id: mergeWith.value } },
    "已合并成一个",
  );
}
function onMore(command: string, e: EventItem): void {
  if (command === "rename") void rename(e);
  else if (command === "split") split(e);
  else {
    mergeWith.value = "";
    merging.value = true;
  }
}
function openAll(e: EventItem): void {
  void store.openWindowDrilldown(titleOf(e), {
    start_ts_ms: e.start_ts_ms,
    end_ts_ms: e.end_ts_ms,
    everything: true,
  });
}
function pin(e: EventItem): void {
  void add({
    source_type: "event",
    title: e.title,
    summary: `${e.message_count} 条发言，${e.unique_speakers} 人参与`,
    start_ts_ms: e.start_ts_ms,
    end_ts_ms: e.end_ts_ms,
    anchor_msg_id: e.core_msg_ids?.[0] ?? null,
    msg_ids: e.core_msg_ids ?? [],
    metadata_json: { event_id: e.event_id },
  });
}
</script>

<template>
  <ErrorNotice :message="error" :retry="reload" />
  <template v-if="!data && busy">
    <p class="note">正在找出聊得最密集的时刻，消息多时第一次要等几秒。</p>
    <el-skeleton animated :rows="10" />
  </template>
  <template v-else-if="data">
    <AvailabilityState :status="data.availability" :reason="data.diagnostic_reason" />
    <div v-if="moments.unread.value.length" class="cluster">
      <el-button type="primary" plain :loading="moments.busy.value" @click="moments.write">{{ moments.ask.value }}</el-button>
      <span class="note">AI 会读原文，给每个时刻起名字、讲清经过、挑出金句，再把有意思的排到前面。</span>
    </div>
    <div v-if="event" class="list-detail">
      <PickList :id="(e) => e.event_id" v-model="chosenId" :items="events" label="热闹时刻">
        <template #default="{ item }">
          <strong>{{ titleOf(item) }}</strong>
          <span class="note figure">{{ when(item.start_ts_ms) }}</span>
          <span class="note">{{ item.message_count }} 条，{{ item.unique_speakers }} 人</span>
        </template>
      </PickList>

      <PageSection v-loading="saving" :title="titleOf(event)" data-testid="event">
        <template #note>
          {{ when(event.start_ts_ms) }} 开始，持续 {{ length(event) }}<template v-if="event.is_user_edited">，你修改过</template>
        </template>
        <template #actions>
          <el-button type="primary" @click="openAll(event)">看原文</el-button>
          <el-button @click="pin(event)">收藏到回顾</el-button>
          <el-dropdown trigger="click" @command="onMore($event, event)">
            <el-button>调整</el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="rename">重命名</el-dropdown-item>
                <el-dropdown-item command="split">从中间拆成两段</el-dropdown-item>
                <el-dropdown-item command="merge" :disabled="events.length < 2">和另一个合并…</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </template>

        <AiNoteCard kind="moment" :target="momentTarget(event.event_id)" ask="让 AI 整理这个时刻" untitled />
        <StatRow>
          <StatTile label="消息" :value="`${formatNumber(event.message_count)} 条`" />
          <StatTile label="参与" :value="`${event.unique_speakers} 人`" />
          <StatTile label="同时在聊" :value="`${event.parallel_thread_count} 个话题`" />
        </StatRow>
        <div v-if="event.top_terms?.length" class="cluster">
          <el-tag v-for="t in event.top_terms" :key="t" size="large" type="info" effect="plain" disable-transitions>{{ t }}</el-tag>
        </div>

        <div v-if="threads.length" class="stack">
          <h3 class="subhead">分别在聊什么</h3>
          <el-table :data="threads" row-key="thread_id">
            <el-table-column label="关键词" min-width="180">
              <template #default="{ row }">{{ row.top_terms?.join("、") || "没有明显的关键词" }}</template>
            </el-table-column>
            <el-table-column prop="msg_count" label="条数" width="76" align="right" />
            <el-table-column label="参与的人" min-width="200">
              <template #default="{ row }">
                <template v-for="(key, i) in row.participants" :key="key">
                  {{ i ? "、" : "" }}<MemberName :member="member(key)" plain />
                </template>
              </template>
            </el-table-column>
            <el-table-column width="84" align="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="store.openMessageContext(row.root_msg_id, '这个话题的开头')">
                  看开头
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <el-collapse v-if="guesses.length">
          <el-collapse-item :title="`程序猜测的接话（${guesses.length} 处）`">
            <p class="note guesses">没有引用、但用了相同的词，程序认为是在接话。发现不对就点叉排除。</p>
            <div class="cluster">
              <el-tag
                v-for="g in guesses"
                :key="g.edge_id"
                closable
                type="info"
                effect="plain"
                disable-transitions
                @close="change({ action: 'exclude_relay', target_key: g.edge_id, payload: {} }, '已排除')"
              >
                {{ g.matched_terms?.join("、") || "相邻发言" }}
              </el-tag>
            </div>
          </el-collapse-item>
        </el-collapse>
      </PageSection>

      <ModalDialog v-if="merging" title="和另一个时刻合并" @close="merging = false">
        <el-select v-model="mergeWith" placeholder="选择要合并的时刻" aria-label="要合并的时刻">
          <el-option
            v-for="e in events.filter((x) => x.event_id !== event?.event_id)"
            :key="e.event_id"
            :value="e.event_id"
            :label="`${when(e.start_ts_ms)} ${titleOf(e)}`"
          />
        </el-select>
        <template #actions>
          <el-button @click="merging = false">取消</el-button>
          <el-button type="primary" :disabled="!mergeWith" @click="merge(event)">合并</el-button>
        </template>
      </ModalDialog>
    </div>
    <el-empty v-else-if="data.availability === 'OK'" description="这个范围内没有特别热闹的时刻" />
  </template>
</template>

<style scoped>
.guesses {
  margin-bottom: 10px;
}
</style>
