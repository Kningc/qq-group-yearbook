<script setup lang="ts">
import type { SceneBundle } from "@qq-group-yearbook/recap-renderer";
import { computed, ref, watch } from "vue";
import { useRouter } from "vue-router";
import type {
  PinHighlightDto,
  PlanAiContentDto,
  RecapModuleDto,
  RecapPersonalConfigDto,
  RecapPlanDto,
  StudioMemberOptionDto,
} from "../../shared/api/client";
import ErrorNotice from "../../shared/components/ErrorNotice.vue";
import { useWorkbenchStore } from "../../stores/workbench";
import { withBlock, withPersonalPicks, withPersonalWords } from "./blockConfig";
import BlockPicker from "./BlockPicker.vue";
import ChapterList from "./ChapterList.vue";
import PersonalChapterList from "./PersonalChapterList.vue";
import PersonalAiPanel from "./PersonalAiPanel.vue";
import StudioAiPanel from "./StudioAiPanel.vue";
import { useBlockChoices } from "./useBlockChoices";
import type { DraftSaveResult } from "./usePlanEditor";

const props = defineProps<{
  plan: RecapPlanDto;
  bundle: SceneBundle;
  pins: PinHighlightDto[];
  pinnedIds: string[];
  frozen: boolean;
  /** The member whose page is being edited; null while editing the group report. */
  member: StudioMemberOptionDto | null;
  /** Everybody with a page of their own. */
  members: StudioMemberOptionDto[];
  ensureSaved: () => Promise<DraftSaveResult>;
}>();
const emit = defineEmits<{
  (e: "togglePin", id: string): void;
  (e: "sync"): void;
  /** Bring a chapter into view in the preview. */
  (e: "show", cardId: string): void;
}>();
const title = defineModel<string>("title", { required: true });
const subtitle = defineModel<string>("subtitle", { required: true });
const epilogue = defineModel<string>("epilogue", { required: true });
const modules = defineModel<RecapModuleDto[]>("modules", { required: true });
const showContents = defineModel<boolean>("showContents", { required: true });
const aiContent = defineModel<PlanAiContentDto>("aiContent", { required: true });
const personal = defineModel<RecapPersonalConfigDto>("personal", { required: true });

const router = useRouter();
const store = useWorkbenchStore();
const tab = ref<"chapters" | "cover" | "pins" | "ai">("chapters");
const open = ref<string | null>(null);
const picking = ref<{ card: string; block: string } | null>(null);

/** The last member looked at, so that their panel survives a look at the group report. */
const aiMember = ref(props.member);
watch(
  () => props.member,
  (next) => {
    if (next) aiMember.value = next;
  },
);
const memberKey = computed(() => props.member?.member_key ?? null);
const { cards, outdated, loading, error } = useBlockChoices(
  () => props.plan,
  () => memberKey.value,
  () => tab.value === "chapters",
);
watch(
  () => [props.plan.plan_id, memberKey.value === null],
  () => {
    open.value = null;
    picking.value = null;
  },
);

const pickedBlock = computed(() => {
  const at = picking.value;
  return cards.value.find((c) => c.card_id === at?.card)?.blocks.find((b) => b.id === at?.block) ?? null;
});
const picks = computed<string[] | null>({
  get() {
    const at = picking.value;
    if (!at) return null;
    if (memberKey.value) return personal.value.picks?.[memberKey.value]?.[`${at.card}/${at.block}`] ?? null;
    return modules.value.find((m) => m.id === at.card)?.blocks?.[at.block]?.picks ?? null;
  },
  set(value) {
    const at = picking.value;
    if (!at) return;
    if (memberKey.value) {
      personal.value = withPersonalPicks(personal.value, memberKey.value, `${at.card}/${at.block}`, value);
      return;
    }
    const mod = modules.value.find((m) => m.id === at.card);
    if (mod) mod.blocks = withBlock(mod.blocks ?? {}, at.block, { picks: value });
  },
});
function startPicking(card: string, block: string): void {
  picking.value = { card, block };
  emit("show", card);
}
</script>

<template>
  <aside class="editor" aria-label="编排">
    <BlockPicker
      v-if="picking && pickedBlock"
      :key="`${picking.card}/${picking.block}/${memberKey}`"
      v-model="picks"
      :block="pickedBlock"
      :owner="member?.display_name ?? ''"
      :frozen="frozen"
      :readable="plan.dataset_id === store.activeDatasetId"
      @back="picking = null"
    />
    <template v-else>
      <el-tabs v-model="tab" stretch>
        <el-tab-pane name="chapters" label="章节" />
        <el-tab-pane name="cover" label="封面" />
        <el-tab-pane name="pins" label="片段" />
        <el-tab-pane name="ai" label="AI" />
      </el-tabs>

      <el-alert
        v-if="(bundle.manualCopyWarnings ?? []).length"
        type="error"
        show-icon
        :closable="false"
        title="你写的文字里可能有不该分享的内容"
      >
        <div v-for="(w, i) in bundle.manualCopyWarnings" :key="i">{{ w }}</div>
      </el-alert>

      <template v-if="tab === 'chapters'">
        <ErrorNotice :message="error" />
        <el-alert v-if="outdated" type="info" show-icon :closable="false" title="统计方法有更新">
          换成最新的统计后，热词更准，可以挑的内容也可能更多。你改过的内容会保留。
          <div><el-button size="small" class="sync" @click="$emit('sync')">换成最新的统计</el-button></div>
        </el-alert>
        <el-button v-if="!frozen" class="helper" @click="tab = 'ai'">
          {{ member ? `让 AI 编${member.display_name}的个人页` : "让 AI 先挑一遍、写好短评" }}
        </el-button>
        <el-skeleton v-if="loading && member" animated :rows="6" />
        <PersonalChapterList
          v-else-if="member"
          v-model="personal"
          v-model:open="open"
          :cards="cards"
          :member-key="member.member_key"
          :member-name="member.display_name"
          :frozen="frozen"
          @pick="startPicking"
          @open="$emit('show', $event)"
        />
        <ChapterList
          v-else
          v-model="modules"
          v-model:open="open"
          v-model:show-contents="showContents"
          :cards="cards"
          :frozen="frozen"
          @pick="startPicking"
          @open="$emit('show', $event)"
        />
      </template>

      <el-form v-else-if="tab === 'cover' && member" label-position="top" :disabled="frozen" @submit.prevent>
        <p class="note">封面用{{ member.display_name }}的名字，报告的标题在“整个群”里改。</p>
        <el-form-item label="写给 TA 的结语">
          <el-input
            :model-value="personal.words?.[member.member_key]?.epilogue ?? ''"
            type="textarea"
            maxlength="2000"
            :autosize="{ minRows: 3, maxRows: 10 }"
            :placeholder="`谢谢${member.display_name}这段时间在群里说过的每一句话。`"
            @update:model-value="personal = withPersonalWords(personal, member.member_key, { epilogue: $event })"
          />
        </el-form-item>
      </el-form>
      <el-form v-else-if="tab === 'cover'" label-position="top" :disabled="frozen">
        <el-form-item label="主标题"><el-input v-model="title" /></el-form-item>
        <el-form-item label="副标题"><el-input v-model="subtitle" /></el-form-item>
        <el-form-item label="结语">
          <el-input v-model="epilogue" type="textarea" :autosize="{ minRows: 3, maxRows: 10 }" />
        </el-form-item>
      </el-form>

      <template v-else-if="tab === 'pins'">
        <div v-if="!pins.length" class="stack">
          <p class="note">还没有收藏片段。在“事件与名场面”里看到喜欢的，点“收藏到回顾”。</p>
          <div><el-button @click="router.push({ name: 'events', query: { tab: 'highlights' } })">去挑片段</el-button></div>
        </div>
        <ul v-else class="plain-list plain-list--ruled">
          <li v-for="p in pins" :key="p.pin_id">
            <el-checkbox :model-value="pinnedIds.includes(p.pin_id)" :disabled="frozen" class="pin" @change="$emit('togglePin', p.pin_id)">
              <strong>{{ p.title }}</strong><br><span class="note">{{ p.summary }}</span>
            </el-checkbox>
          </li>
        </ul>
      </template>
    </template>
    <!-- Kept while other tabs are open: what the AI is writing goes into the draft when it is done. -->
    <div v-show="tab === 'ai' && !picking">
      <PersonalAiPanel
        v-if="aiMember"
        v-show="member"
        v-model:personal="personal"
        v-model:content="aiContent"
        :plan="plan"
        :member="aiMember"
        :members="members"
        :frozen="frozen"
        :ensure-saved="ensureSaved"
      />
      <StudioAiPanel
        v-show="!member"
        v-model:modules="modules"
        v-model:epilogue="epilogue"
        v-model:content="aiContent"
        :plan="plan"
        :frozen="frozen"
        :ensure-saved="ensureSaved"
      />
    </div>
  </aside>
</template>

<style scoped>
.editor {
  position: sticky;
  top: 16px;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  align-content: start;
  max-height: calc(100vh - 32px);
  padding-right: 4px;
  overflow-y: auto;
}
.helper {
  justify-self: start;
}
.sync {
  margin-top: 8px;
}
.pin {
  height: auto;
  align-items: flex-start;
  white-space: normal;
}
@media (max-width: 1180px) {
  .editor {
    position: static;
    max-height: none;
  }
}
</style>
