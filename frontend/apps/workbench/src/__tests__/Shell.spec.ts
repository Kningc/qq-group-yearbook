import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App.vue";
import { api, type PresentedMessageDto } from "../shared/api/client";
import MessageItem from "../shared/components/MessageItem.vue";
import { useTabQuery } from "../shared/composables/useTabQuery";
import { formatHours, periodRange } from "../shared/time";
import { useWorkbenchStore } from "../stores/workbench";
import { router } from "./setup";

describe("app shell", () => {
  beforeEach(() => setActivePinia(createPinia()));

  it("sends a first-time user to the import page", async () => {
    vi.spyOn(api, "listGroups").mockResolvedValue([]);
    vi.spyOn(api, "listJobs").mockResolvedValue([]);
    const w = mount(App);
    await flushPromises();
    expect(router.currentRoute.value.name).toBe("imports");
    expect(w.get("h1").text()).toBe("导入与数据集");
    const link = (label: string) => w.get(`a[aria-label="${label}"]`).attributes();
    expect(link("GitHub 仓库").href).toBe("https://github.com/Kningc/qq-group-yearbook");
    expect(link("项目介绍").href).toBe("https://kningc.com/projects/qq-group-yearbook");
    expect(link("项目介绍").target).toBe("_blank");
  });

  it("offers a retry instead of an import when the server cannot be reached", async () => {
    const groups = vi.spyOn(api, "listGroups").mockRejectedValue(new Error("HTTP 502"));
    vi.spyOn(api, "listJobs").mockResolvedValue([]);
    const w = mount(App);
    await flushPromises();
    expect(router.currentRoute.value.name).toBe("overview");
    expect(w.get('[role="alert"]').text()).toContain("HTTP 502");
    await w.get('[role="alert"] button').trigger("click");
    await flushPromises();
    expect(groups).toHaveBeenCalledTimes(2);
  });

  it("keeps the open tab in the address and ignores unknown ones", async () => {
    await router.push("/events?tab=spread");
    let tab!: ReturnType<typeof useTabQuery<"events" | "spread">>;
    mount({ setup: () => ((tab = useTabQuery(["events", "spread"] as const)), () => null) });
    expect(tab.value).toBe("spread");
    tab.value = "events";
    await flushPromises();
    expect(router.currentRoute.value.query.tab).toBe("events");
    await router.push("/events?tab=nonsense");
    await flushPromises();
    expect(tab.value).toBe("events");
  });
});

describe("message text", () => {
  it("marks every searched word literally, whatever punctuation it contains", () => {
    setActivePinia(createPinia());
    const message = {
      msg_id: "m",
      ts_ms: 0,
      member_key: "a",
      sender_display_name: "甲",
      rendered_text: "c++ 真的很难 (C++)",
    } as PresentedMessageDto;
    const w = mount(MessageItem, { props: { message, highlight: ["c++", "难"] } });
    expect(w.findAll("mark").map((m) => m.text())).toEqual(["c++", "难", "C++"]);
    expect(w.get("p").text()).toBe("c++ 真的很难 (C++)");
  });

  it("writes durations the way people say them", () => {
    expect([0.2, 13.12, 47.6, 72, 100].map(formatHours)).toEqual([
      "12 分钟",
      "13 小时 7 分钟",
      "47 小时 36 分钟",
      "3 天",
      "4 天 4 小时",
    ]);
  });
});

describe("statistics periods", () => {
  const span = (period: string) => {
    const range = periodRange(period, "Asia/Shanghai")!;
    return [range.start_ts_ms, range.end_ts_ms + 1].map((ms) => new Date(ms + 8 * 3_600_000).toISOString().slice(0, 16));
  };

  it("covers whole months, ISO weeks, and days in the chosen zone", () => {
    expect(span("2026-12")).toEqual(["2026-12-01T00:00", "2027-01-01T00:00"]);
    expect(span("2024-02")).toEqual(["2024-02-01T00:00", "2024-03-01T00:00"]);
    expect(span("2026-W01")).toEqual(["2025-12-29T00:00", "2026-01-05T00:00"]);
    expect(span("2026-W53")).toEqual(["2026-12-28T00:00", "2027-01-04T00:00"]);
    expect(span("2026-12-23")).toEqual(["2026-12-23T00:00", "2026-12-24T00:00"]);
    expect(periodRange("latest", "Asia/Shanghai")).toBeNull();
  });
});

describe("original messages", () => {
  const message = (id: string) =>
    ({ msg_id: id, ts_ms: 0, member_key: "a", sender_display_name: "甲", rendered_text: id }) as PresentedMessageDto;

  it("lists what a number counted, loads more, and returns to the list from one message", async () => {
    setActivePinia(createPinia());
    const store = useWorkbenchStore();
    store.activeDatasetId = "ds";
    store.filters.startDate = "2026-12-10";
    store.filters.memberKey = "uid:u1";
    const list = vi
      .spyOn(api, "listCompareEvidence")
      .mockImplementation(async (body) => ({
        dataset_id: "ds",
        total: 2,
        items: [message(body.offset ? "m2" : "m1")],
      }));
    vi.spyOn(api, "getMessageContext").mockResolvedValue({ items: [message("m0"), message("m1")] } as never);

    const month = periodRange("2026-12", "Asia/Shanghai")!;
    await store.openCounted("提到“火锅”的消息", { term: "火锅" }, month);
    expect(list.mock.calls[0][0]).toMatchObject({
      term: "火锅",
      member_key: "uid:u1",
      // The date filter narrows the month, exactly as it did for the count.
      start_ts_ms: periodRange("2026-12-10", "Asia/Shanghai")!.start_ts_ms,
      end_ts_ms: month.end_ts_ms,
    });
    expect(store.drawer).toMatchObject({ total: 2, targetId: null, highlight: ["火锅"] });
    await store.loadMoreMessages();
    expect(store.drawer.messages.map((m) => m.msg_id)).toEqual(["m1", "m2"]);

    await store.openMessageContext("m1");
    expect(store.drawer.targetId).toBe("m1");
    await store.openMessageContext("m0");
    store.backToList();
    expect(store.drawer.title).toBe("提到“火锅”的消息");
    expect(store.drawer.messages.map((m) => m.msg_id)).toEqual(["m1", "m2"]);
    expect(store.listBehind).toBeNull();

    // Closing forgets the list, so the next message opens without a way back to it.
    await store.openMessageContext("m1");
    store.closeDrawer();
    await store.openMessageContext("m0");
    expect(store.listBehind).toBeNull();
  });
});
