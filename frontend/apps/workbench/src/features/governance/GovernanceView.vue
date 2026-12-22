<script setup lang="ts">
import { reactive, ref } from "vue";
import { api, type MemberDto } from "../../shared/api/client";
import MemberName from "../../shared/components/MemberName.vue";
import { useWorkbenchStore } from "../../stores/workbench";

const store = useWorkbenchStore();

const draftNames = reactive<Record<string, string>>({});
const statusNote = ref<string | null>(null);
const errNote = ref<string | null>(null);
const savingKey = ref<string | null>(null);

function draftFor(m: MemberDto): string {
  if (!(m.member_key in draftNames)) {
    draftNames[m.member_key] = m.custom_display_name ?? "";
  }
  return draftNames[m.member_key];
}

async function saveCustomName(m: MemberDto): Promise<void> {
  if (!store.activeGroupId) return;
  savingKey.value = m.member_key;
  errNote.value = null;
  statusNote.value = null;
  try {
    const val = (draftNames[m.member_key] ?? "").trim();
    await api.patchMember(store.activeGroupId, m.member_key, {
      custom_display_name: val || null,
      clear_custom_display_name: !val,
    });
    await store.refreshMetrics();
    statusNote.value = "已更新显示名覆盖（仅递增 identity_version，L1 统计零重算）";
  } catch (err) {
    errNote.value = err instanceof Error ? err.message : String(err);
  } finally {
    savingKey.value = null;
  }
}

async function toggleHideInShare(m: MemberDto): Promise<void> {
  if (!store.activeGroupId) return;
  savingKey.value = m.member_key;
  errNote.value = null;
  try {
    await api.patchMember(store.activeGroupId, m.member_key, {
      hide_in_share: !m.hide_in_share,
    });
    await store.refreshMetrics();
    statusNote.value = "已更新分享隐藏设置（离线上报与导出立即按最新策略遮蔽）";
  } catch (err) {
    errNote.value = err instanceof Error ? err.message : String(err);
  } finally {
    savingKey.value = null;
  }
}

async function toggleBotConfirm(m: MemberDto): Promise<void> {
  if (!store.activeGroupId) return;
  savingKey.value = m.member_key;
  errNote.value = null;
  try {
    const resp = await api.confirmBots(store.activeGroupId, [
      { member_key: m.member_key, is_bot_confirmed: !m.is_bot_confirmed },
    ]);
    await store.refreshMetrics();
    statusNote.value = `已更新机器人确认名单（bot_roster_version++，精确失效 ${resp.invalidated_cache_entries} 条依赖缓存）`;
  } catch (err) {
    errNote.value = err instanceof Error ? err.message : String(err);
  } finally {
    savingKey.value = null;
  }
}
</script>

<template>
  <div v-if="!store.activeGroupId" class="empty">请先导入并选择群聊。</div>
  <div v-else class="panel">
    <h2>成员显示名治理与机器人候选确认台</h2>
    <p class="hint">
      全链路默认不存储 <code>sender.remark</code>，展示优先级固定为
      <strong>自定义覆盖 &gt; 群名片 &gt; 昵称 &gt; 匿名代号</strong>。自动检测的候选机器人在人工确认前不会影响默认统计。
    </p>

    <p v-if="statusNote" class="ok">{{ statusNote }}</p>
    <p v-if="errNote" class="err">{{ errNote }}</p>

    <table class="data-table">
      <thead>
        <tr>
          <th>当前安全展示名</th>
          <th>群名片 / 昵称</th>
          <th>自定义显示名覆盖</th>
          <th>分享遮蔽</th>
          <th>机器人状态与识别依据</th>
          <th>机器人操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="m in store.members" :key="m.member_key">
          <td><MemberName :member="m" /></td>
          <td class="sub">
            {{ m.latest_group_card || "-" }} / {{ m.latest_nickname || "-" }}
          </td>
          <td>
            <div class="inline-edit">
              <input
                :value="draftFor(m)"
                type="text"
                placeholder="输入覆盖名（留空清除）"
                @input="draftNames[m.member_key] = ($event.target as HTMLInputElement).value"
              >
              <button
                type="button"
                :disabled="savingKey === m.member_key"
                @click="saveCustomName(m)"
              >
                保存
              </button>
            </div>
          </td>
          <td>
            <button
              type="button"
              :class="{ 'btn-warn': m.hide_in_share }"
              :disabled="savingKey === m.member_key"
              @click="toggleHideInShare(m)"
            >
              {{ m.hide_in_share ? "已隐藏（点击恢复）" : "公开展示" }}
            </button>
          </td>
          <td>
            <span v-if="m.is_bot_confirmed" class="pill pill--confirmed">已确认机器人</span>
            <span v-else-if="m.is_bot_candidate" class="pill pill--candidate">候选机器人</span>
            <span v-else class="pill">普通成员</span>
            <ul v-if="m.bot_reasons && m.bot_reasons.length" class="reason-list">
              <li v-for="(r, idx) in m.bot_reasons" :key="idx">{{ r }}</li>
            </ul>
          </td>
          <td>
            <button
              type="button"
              :class="{ 'btn-primary': m.is_bot_candidate && !m.is_bot_confirmed }"
              :disabled="savingKey === m.member_key"
              @click="toggleBotConfirm(m)"
            >
              {{ m.is_bot_confirmed ? "取消机器人" : "确认为机器人" }}
            </button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.panel {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 18px;
}
h2 {
  margin: 0 0 8px;
  font-size: 16px;
}
.hint {
  margin: 0 0 12px;
  font-size: 12px;
  color: #64748b;
}
.ok {
  color: #166534;
  font-size: 13px;
  margin-bottom: 10px;
}
.err {
  color: #b91c1c;
  font-size: 13px;
  margin-bottom: 10px;
}
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.data-table th,
.data-table td {
  text-align: left;
  padding: 9px 8px;
  border-bottom: 1px solid #e2e8f0;
  vertical-align: top;
}
.sub {
  color: #64748b;
  font-size: 12px;
}
.inline-edit {
  display: flex;
  gap: 6px;
}
.inline-edit input {
  width: 140px;
  height: 30px;
  padding: 0 8px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 12px;
}
button {
  height: 30px;
  padding: 0 10px;
  border: 1px solid #cbd5e1;
  background: #fff;
  border-radius: 6px;
  font-size: 12px;
  cursor: pointer;
}
.btn-primary {
  background: #0f766e;
  border-color: #0f766e;
  color: #fff;
}
.btn-warn {
  background: #fef3c7;
  border-color: #f59e0b;
  color: #92400e;
}
.pill {
  display: inline-block;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #475569;
}
.pill--candidate {
  background: #ffedd5;
  color: #9a3412;
}
.pill--confirmed {
  background: #dbeafe;
  color: #1d4ed8;
}
.reason-list {
  margin: 4px 0 0;
  padding-left: 16px;
  font-size: 11px;
  color: #64748b;
}
.empty {
  padding: 36px;
  text-align: center;
  color: #64748b;
}
</style>
