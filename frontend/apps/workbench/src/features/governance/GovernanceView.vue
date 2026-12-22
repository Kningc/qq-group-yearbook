<script setup lang="ts">
import { ElMessage, ElMessageBox } from "element-plus";
import { computed, ref } from "vue";
import { api, type MemberDto } from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import MemberName from "../../shared/components/MemberName.vue";
import PageSection from "../../shared/components/PageSection.vue";
import { errorText } from "../../shared/labels";
import { useWorkbenchStore } from "../../stores/workbench";

const store = useWorkbenchStore();
const search = ref("");
const savingKey = ref<string | null>(null);
const error = ref<string | null>(null);

const suspects = computed(() => store.members.filter((m) => m.is_bot_candidate && !m.is_bot_confirmed));
const shown = computed(() => {
  const words = search.value.trim().toLowerCase();
  if (!words) return store.members;
  return store.members.filter((m) =>
    [m.display_name, m.latest_group_card, m.latest_nickname].some((n) => n?.toLowerCase().includes(words)),
  );
});

async function change(m: MemberDto, call: (groupId: string) => Promise<unknown>, done: string): Promise<void> {
  const groupId = store.activeGroupId;
  if (!groupId) return;
  savingKey.value = m.member_key;
  error.value = null;
  try {
    await call(groupId);
    await store.reload();
    ElMessage.success(done);
  } catch (err) {
    error.value = errorText(err);
  } finally {
    savingKey.value = null;
  }
}

async function rename(m: MemberDto): Promise<void> {
  const answer = await ElMessageBox.prompt("在分析和报告里都会用这个名字。留空就恢复原来的名字。", `给“${m.display_name}”改名`, {
    inputValue: m.custom_display_name ?? "",
    confirmButtonText: "保存",
    cancelButtonText: "取消",
  }).catch(() => null);
  if (!answer) return;
  const name = (answer.value ?? "").trim();
  await change(
    m,
    (id) =>
      api.patchMember(id, m.member_key, {
        custom_display_name: name || null,
        clear_custom_display_name: !name,
      }),
    name ? `已改名为“${name}”` : "已恢复原来的名字",
  );
}
const setHidden = (m: MemberDto, hidden: boolean) =>
  change(
    m,
    (id) => api.patchMember(id, m.member_key, { hide_in_share: hidden }),
    hidden ? "已隐藏，之后导出的文件里不会出现这个名字" : "已恢复显示",
  );
const setBot = (m: MemberDto, bot: boolean) =>
  change(
    m,
    (id) => api.confirmBots(id, [{ member_key: m.member_key, is_bot_confirmed: bot }]),
    bot ? "已确认为机器人，统计已更新" : "已改为普通成员，统计已更新",
  );
</script>

<template>
  <div class="page-stack">
    <ErrorNotice :message="error" />
    <PageSection
      v-if="suspects.length"
      :title="`可能是机器人（${suspects.length}）`"
      note="程序根据按钮、Markdown 和名称猜的。你确认之前不会影响任何统计。"
    >
      <ul class="plain-list plain-list--ruled">
        <li v-for="m in suspects" :key="m.member_key" class="cluster cluster--between">
          <span>
            <strong><MemberName :member="m" /></strong><br>
            <span class="note">{{ m.bot_reasons?.join("；") }}</span>
          </span>
          <el-button type="primary" plain :loading="savingKey === m.member_key" @click="setBot(m, true)">确认是机器人</el-button>
        </li>
      </ul>
    </PageSection>

    <PageSection
      :title="`全部成员（${store.members.length}）`"
      note="名字依次取：你改的名字、群名片、昵称、匿名代号。好友备注从不读取。"
    >
      <template #actions>
        <el-input v-model="search" clearable placeholder="按名字查找" aria-label="按名字查找" class="search" />
      </template>
      <el-table :data="shown" row-key="member_key">
        <el-table-column label="显示的名字" min-width="190">
          <template #default="{ row }">
            <MemberName :member="row as MemberDto" />
            <span v-if="row.custom_display_name" class="note renamed">你改过</span>
          </template>
        </el-table-column>
        <el-table-column label="群名片" min-width="150">
          <template #default="{ row }">{{ row.latest_group_card || "—" }}</template>
        </el-table-column>
        <el-table-column label="昵称" min-width="150">
          <template #default="{ row }">{{ row.latest_nickname || "—" }}</template>
        </el-table-column>
        <el-table-column label="分享时隐藏" width="112">
          <template #default="{ row }">
            <el-switch
              :model-value="row.hide_in_share"
              :disabled="savingKey !== null"
              :aria-label="`分享时隐藏${row.display_name}`"
              @change="setHidden(row as MemberDto, Boolean($event))"
            />
          </template>
        </el-table-column>
        <el-table-column label="是机器人" width="100">
          <template #default="{ row }">
            <el-switch
              :model-value="row.is_bot_confirmed"
              :disabled="savingKey !== null"
              :aria-label="`${row.display_name}是机器人`"
              @change="setBot(row as MemberDto, Boolean($event))"
            />
          </template>
        </el-table-column>
        <el-table-column width="80" align="right">
          <template #default="{ row }">
            <el-button link type="primary" :disabled="savingKey !== null" @click="rename(row as MemberDto)">改名</el-button>
          </template>
        </el-table-column>
      </el-table>
    </PageSection>
  </div>
</template>

<style scoped>
.search {
  width: 220px;
}
.renamed {
  margin-left: 6px;
}
</style>
