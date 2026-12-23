<script setup lang="ts">
/** Chapters of the personal pages. Switches count for everyone; chosen content for one member. */
import type { CardChoicesDto, RecapBlockConfigDto, RecapPersonalConfigDto } from "../../shared/api/client";
import { allOff, withBlock, withPersonalCard, withPersonalWords, type BlockConfigs } from "./blockConfig";
import BlockList from "./BlockList.vue";
import ContentsRow from "./ContentsRow.vue";
import ExpandHint from "./ExpandHint.vue";

const props = defineProps<{
  cards: CardChoicesDto[];
  memberKey: string;
  memberName: string;
  frozen: boolean;
}>();
const emit = defineEmits<{ (e: "pick", cardId: string, blockId: string): void; (e: "open", cardId: string): void }>();
const config = defineModel<RecapPersonalConfigDto>({ required: true });
const open = defineModel<string | null>("open", { required: true });

const shared = (cardId: string): BlockConfigs => config.value.cards?.[cardId]?.blocks ?? {};
const isOn = (cardId: string) => config.value.cards?.[cardId]?.enabled !== false;

const quips = () => config.value.words?.[props.memberKey]?.quips ?? {};
/** The shared switches together with this member's own choices. */
function configsOf(card: CardChoicesDto): BlockConfigs {
  const mine = config.value.picks?.[props.memberKey] ?? {};
  return Object.fromEntries(
    card.blocks.map((b) => [b.id, { ...shared(card.card_id)[b.id], picks: mine[`${card.card_id}/${b.id}`] ?? null }]),
  );
}
function toggle(id: string): void {
  const opening = open.value !== id;
  open.value = opening ? id : null;
  if (opening) emit("open", id);
}
function change(cardId: string, blockId: string, value: RecapBlockConfigDto): void {
  config.value = withPersonalCard(config.value, cardId, { blocks: withBlock(shared(cardId), blockId, value) });
}
</script>

<template>
  <div class="stack chapters">
    <p class="note">
      {{ frozen ? "报告已冻结，不能再改。" : `开关对所有人的个人页都生效；挑选的内容和短评只影响${memberName}。` }}
    </p>
    <div>
      <ContentsRow
        :model-value="config.show_contents !== false"
        :frozen="frozen"
        @update:model-value="config = { ...config, show_contents: $event }"
      />
      <div v-for="card in cards" :key="card.card_id" class="chapter" :class="{ 'chapter--off': !isOn(card.card_id) }">
        <div class="chapter__row">
          <button type="button" class="chapter__title" :aria-expanded="open === card.card_id" @click="toggle(card.card_id)">
            <span>
              {{ card.title }}
              <span v-if="isOn(card.card_id) && allOff(card.blocks, shared(card.card_id)) && !quips()[card.card_id]" class="note">
                里面的内容都关掉了，这一章不会出现
              </span>
            </span>
            <ExpandHint :open="open === card.card_id" />
          </button>
          <el-switch
            :model-value="isOn(card.card_id)"
            size="small"
            :disabled="frozen"
            :aria-label="`显示“${card.title}”`"
            @update:model-value="config = withPersonalCard(config, card.card_id, { enabled: Boolean($event) })"
          />
        </div>
        <div v-if="open === card.card_id" class="chapter__body">
          <BlockList
            :blocks="card.blocks"
            :configs="configsOf(card)"
            :frozen="frozen"
            @change="(id, value) => change(card.card_id, id, value)"
            @pick="emit('pick', card.card_id, $event)"
          />
          <label class="labelled">
            短评
            <el-input
              :model-value="quips()[card.card_id] ?? ''"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 6 }"
              :disabled="frozen"
              maxlength="1000"
              :aria-label="`“${card.title}”的短评`"
              :placeholder="`你想对${memberName}的这一章说的话`"
              @update:model-value="config = withPersonalWords(config, memberKey, { quips: { ...quips(), [card.card_id]: $event } })"
            />
          </label>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped src="./chapters.css"></style>
