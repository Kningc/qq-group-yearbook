import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import SourcePicker from "../features/imports/SourcePicker.vue";
import { api, type SourceBrowseResponse } from "../shared/api/client";

const HOME: SourceBrowseResponse = {
  path: "/home/me",
  parent: "/home",
  is_export: false,
  truncated: false,
  shortcuts: [{ label: "下载", path: "/home/me/Downloads" }],
  entries: [{ name: "Downloads", path: "/home/me/Downloads", kind: "folder" }],
};
const DOWNLOADS: SourceBrowseResponse = {
  ...HOME,
  path: "/home/me/Downloads",
  parent: "/home/me",
  entries: [
    { name: "group_export", path: "/home/me/Downloads/group_export", kind: "export" },
    { name: "chat.json", path: "/home/me/Downloads/chat.json", kind: "json" },
  ],
};

afterEach(() => vi.restoreAllMocks());

describe("SourcePicker", () => {
  it("walks into a folder and picks an export", async () => {
    vi.spyOn(api, "browseSources").mockImplementation(async (path) => (path ? DOWNLOADS : HOME));
    const wrapper = mount(SourcePicker, { props: { initialPath: "" } });
    await flushPromises();
    await wrapper.get(".entries button").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("/home/me/Downloads");
    await wrapper.get(".entry--pick").trigger("click");
    expect(wrapper.emitted("pick")).toEqual([["/home/me/Downloads/group_export"]]);
  });

  it("falls back to the start folder when the typed path cannot be opened", async () => {
    vi.spyOn(api, "browseSources").mockImplementation(async (path) => {
      if (path) throw new Error("找不到这个文件夹");
      return HOME;
    });
    const wrapper = mount(SourcePicker, { props: { initialPath: "/nope" } });
    await flushPromises();
    expect(wrapper.text()).toContain("/home/me");
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
  });

  it("keeps the current folder and says why when another one cannot be read", async () => {
    vi.spyOn(api, "browseSources").mockImplementation(async (path) => {
      if (path) throw new Error("没有权限读取这个文件夹");
      return HOME;
    });
    const wrapper = mount(SourcePicker, { props: { initialPath: "" } });
    await flushPromises();
    await wrapper.get(".entries button").trigger("click");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("没有权限");
    expect(wrapper.text()).toContain("/home/me");
  });
});
