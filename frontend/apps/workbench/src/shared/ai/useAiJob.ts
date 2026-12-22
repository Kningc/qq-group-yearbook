import { onScopeDispose, ref, shallowRef } from "vue";
import { api, type AiBatchDto, type AiJobResponse } from "../api/client";
import { errorText } from "../labels";

const POLL_MS = 1200;

export interface BatchChoice {
  batch: AiBatchDto;
  /** Images are confirmed on their own; undefined when the batch has none. */
  images?: boolean;
}

/** Follows one AI job: confirm, watch, retry. It never confirms anything by itself. */
export function useAiJob(onChange?: (job: AiJobResponse) => void) {
  const job = shallowRef<AiJobResponse | null>(null);
  const busy = ref(false);
  const error = ref<string | null>(null);
  let timer: ReturnType<typeof setTimeout> | undefined;
  let alive = true;

  function stop(): void {
    clearTimeout(timer);
    timer = undefined;
  }

  function track(next: AiJobResponse): void {
    if (!alive) return;
    job.value = next;
    onChange?.(next);
    stop();
    if (next.status === "RUNNING") timer = setTimeout(() => void refresh(), POLL_MS);
  }

  async function act(call: () => Promise<AiJobResponse>): Promise<boolean> {
    busy.value = true;
    error.value = null;
    try {
      track(await call());
      return true;
    } catch (err) {
      error.value = errorText(err);
      return false;
    } finally {
      busy.value = false;
    }
  }

  async function refresh(): Promise<void> {
    const id = job.value?.job_id;
    if (!id) return;
    try {
      const next = await api.getAiJob(id);
      if (job.value?.job_id === id) track(next);
    } catch (err) {
      error.value = errorText(err);
    }
  }

  function confirm(groupId: string, choices: BatchChoice[]): Promise<boolean> {
    const current = job.value;
    if (!current) return Promise.resolve(false);
    const body = {
      job_id: current.job_id,
      confirmations: choices.map(({ batch, images }) => ({
        batch_id: batch.batch_id,
        preview_hash: batch.preview_hash,
        image_hash: images ? batch.image_hash : null,
      })),
      preauth_hash: current.confirm_mode === "preauthorized" ? current.preauth_hash : null,
    };
    return act(() =>
      current.mode === "vlm" ? api.runVlm(groupId, body) : api.runAi(current.dataset_id, body),
    );
  }

  async function cancel(): Promise<void> {
    const id = job.value?.job_id;
    if (!id) return;
    await act(async () => {
      await api.cancelJob(id);
      return api.getAiJob(id);
    });
  }

  onScopeDispose(() => {
    alive = false;
    stop();
  });

  return {
    job,
    busy,
    error,
    track,
    refresh,
    confirm,
    cancel,
    retry: (batchIds?: string[]) => act(() => api.retryAiJob(job.value!.job_id, batchIds)),
    proceed: () => act(() => api.continueAiJob(job.value!.job_id)),
  };
}
