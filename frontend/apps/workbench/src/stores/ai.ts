import { ElMessage } from "element-plus";
import { defineStore } from "pinia";
import { computed, ref, watch } from "vue";
import {
  api,
  type AiConfigResponse,
  type AiGenerateRequest,
  type AiGrantDto,
  type AiJobResponse,
  type AiKind,
} from "../shared/api/client";
import { refreshAiWords } from "../shared/ai/refresh";
import { errorText } from "../shared/labels";
import { useWorkbenchStore } from "./workbench";

const POLL_MS = 1_200;
const isOver = (j: AiJobResponse) => j.status === "SUCCEEDED" || j.status === "CANCELLED";
const doneCount = (j: AiJobResponse) => j.batches.filter((b) => b.status === "succeeded").length;

/**
 * Everything the AI is writing at the moment, wherever it was started. It lives outside the pages,
 * so leaving a page or closing a dialog loses nothing.
 */
export const useAiStore = defineStore("ai", () => {
  const workbench = useWorkbenchStore();
  const config = ref<AiConfigResponse | null>(null);
  const grant = ref<AiGrantDto | null>(null);
  const jobs = ref<AiJobResponse[]>([]);
  /** Asked for, but not allowed yet: sent as soon as the user agrees. */
  const pending = ref<AiGenerateRequest | null>(null);
  const starting = ref(false);
  const watchers = new Map<string, (job: AiJobResponse) => void>();
  let timer: ReturnType<typeof setTimeout> | undefined;

  const running = computed(() => jobs.value.filter((j) => j.status === "RUNNING"));

  async function loadConfig(): Promise<void> {
    const group = workbench.activeGroupId;
    const [nextConfig, nextGrant] = await Promise.all([
      api.getAiConfig(),
      group ? api.getAiGrant(group) : Promise.resolve(null),
    ]);
    config.value = nextConfig;
    if (workbench.activeGroupId === group) grant.value = nextGrant;
  }

  const isReady = (kind: AiKind) =>
    Boolean(config.value?.enabled && grant.value?.granted) &&
    !(kind === "image" ? grant.value?.image_problem : grant.value?.problem);

  function track(job: AiJobResponse): void {
    const before = jobs.value.find((j) => j.job_id === job.job_id);
    jobs.value = before
      ? jobs.value.map((j) => (j.job_id === job.job_id ? job : j))
      : [...jobs.value, job];
    // Finished parts show up on the page while the rest is still being written.
    if (doneCount(job) !== (before ? doneCount(before) : 0)) refreshAiWords();
    // A run that broke off has finished parts worth using; retrying the rest reports again.
    if (job.status === "FAILED" && doneCount(job)) watchers.get(job.job_id)?.(job);
    if (isOver(job)) {
      if (job.status === "SUCCEEDED") watchers.get(job.job_id)?.(job);
      watchers.delete(job.job_id);
      dismiss(job.job_id);
    }
    clearTimeout(timer);
    if (running.value.length) timer = setTimeout(() => void poll(), POLL_MS);
  }

  async function poll(): Promise<void> {
    for (const j of [...running.value]) {
      try {
        track(await api.getAiJob(j.job_id));
      } catch {
        dismiss(j.job_id); // the group was deleted, or the program restarted without it
      }
    }
  }

  const dismiss = (jobId: string) => {
    jobs.value = jobs.value.filter((j) => j.job_id !== jobId);
  };

  /**
   * Write something. Without permission it opens the dialog that asks for it. `onDone` hears about
   * a run that finished, and about the finished part of one that did not.
   */
  async function generate(
    request: AiGenerateRequest,
    onDone?: (job: AiJobResponse) => void,
  ): Promise<void> {
    const dataset = workbench.activeDatasetId;
    if (!dataset || starting.value) return;
    starting.value = true;
    let job: AiJobResponse;
    try {
      await loadConfig();
      if (!isReady(request.kind)) {
        pending.value = request;
        waiting = onDone;
        return;
      }
      job = await api.generateAi(dataset, request);
    } catch (err) {
      ElMessage.error({ message: errorText(err), duration: 6_000, showClose: true });
      return;
    } finally {
      starting.value = false;
    }
    // Only now, because what follows a finished run may ask for the next one.
    if (onDone) watchers.set(job.job_id, onDone);
    track(job);
  }
  let waiting: ((job: AiJobResponse) => void) | undefined;

  async function allow(images: boolean): Promise<void> {
    const group = workbench.activeGroupId;
    const settings = config.value;
    if (!group || !settings) return;
    grant.value = await api.giveAiGrant(group, {
      endpoints: settings.slots
        .filter((s) => s.configured && (images || s.slot !== "vlm"))
        .map(({ slot, base_url, model }) => ({ slot, base_url, model })),
      max_tokens: settings.max_budget_tokens,
    });
    const request = pending.value;
    const onDone = waiting;
    pending.value = null;
    if (request) await generate(request, onDone);
  }

  async function resume(job: AiJobResponse, accept = false): Promise<void> {
    const accepted = accept
      ? job.batches
          .filter((b) => b.status === "awaiting")
          .map(({ batch_id, preview_hash }) => ({ batch_id, preview_hash }))
      : [];
    try {
      track(await api.resumeAiJob(job.job_id, accepted));
    } catch (err) {
      await loadConfig();
      ElMessage.error({ message: errorText(err), duration: 6_000, showClose: true });
    }
  }

  async function cancel(job: AiJobResponse): Promise<void> {
    try {
      await api.cancelJob(job.job_id);
    } catch {
      // It has just finished on its own.
    }
    dismiss(job.job_id);
    refreshAiWords();
  }

  /** Is this one thing being written right now? */
  const isWriting = (kind: AiKind, target = "") =>
    running.value.some(
      (j) =>
        j.kind === kind &&
        j.batches.some((b) => b.status === "running" && (!target || b.target === target)),
    );

  watch(
    () => workbench.activeGroupId,
    async (group) => {
      clearTimeout(timer);
      jobs.value = [];
      grant.value = null;
      pending.value = null;
      if (!group) return;
      try {
        await loadConfig();
        if (!config.value?.enabled) return;
        // Runs started before a reload go on; the ones waiting for an answer still wait.
        for (const job of await api.listOpenAiJobs(group)) track(job);
      } catch {
        // The page itself reports when the program cannot be reached.
      }
    },
    { immediate: true },
  );

  return {
    config,
    grant,
    jobs,
    pending,
    starting,
    running,
    loadConfig,
    isReady,
    generate,
    allow,
    resume,
    cancel,
    dismiss,
    isWriting,
  };
});
